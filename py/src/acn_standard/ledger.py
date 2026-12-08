"""Reference submission path: validate, deduplicate, apply, commit.

`lifecycle` answers whether a document is legal in a transaction. A node also
has to answer what happens when the same document arrives twice, or when one
sender reuses an idempotency key for a different document. `TransactionLedger`
is that path, written once so every implementation built on this package
handles retries identically:

    ledger = TransactionLedger(InMemoryTransactionStore())
    ledger.submit(rfq)            # SubmissionResult(status="rfq_open", duplicate=False)
    ledger.submit(rfq)            # same result, duplicate=True — nothing re-applied

Persistence is behind `TransactionStore`. The in-memory store here is enough
for tests, conformance runs and a single-process reference node; a production
node supplies its own store with the same four methods.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from datetime import UTC, datetime
import hashlib
import json
from typing import Any, Protocol

from .lifecycle import CommerceTransaction, TransactionError, apply_envelope
from .models import CommerceEnvelope
from .validation import validate_envelope


class StoreConflict(RuntimeError):
    """A concurrent commit won a unique persistence constraint."""


class TransactionStore(Protocol):
    def get(self, transaction_id: str) -> CommerceTransaction | None: ...

    def idempotency_hash(self, sender: str, key: str) -> str | None: ...

    def commit(
        self,
        transaction: CommerceTransaction,
        *,
        sender: str,
        idempotency_key: str,
        payload_hash: str,
        event: dict,
        envelope: dict,
    ) -> None: ...


class Governance(Protocol):
    """Optional policy hook run after deduplication and before the engine.

    Raise to refuse the document. Return a mapping with a `decision` key to
    have it recorded on the accepted event, or None to record nothing.
    """

    def check(self, envelope: CommerceEnvelope) -> dict[str, Any] | None: ...


class InMemoryTransactionStore:
    def __init__(self):
        self._transactions: dict[str, CommerceTransaction] = {}
        self._idempotency: dict[tuple[str, str], str] = {}
        # The domain object carries no timestamp, so the store keeps the one it
        # orders by — a persistent store writes the same field on every commit,
        # and a listing has to come back in the same order from either.
        self._updated: dict[str, datetime] = {}
        self.events: list[dict] = []
        self.envelopes: list[dict] = []

    def get(self, transaction_id: str) -> CommerceTransaction | None:
        value = self._transactions.get(transaction_id)
        return deepcopy(value) if value else None

    def _sort_key(self, transaction: CommerceTransaction):
        return (
            self._updated.get(
                transaction.transaction_id, datetime.min.replace(tzinfo=UTC)
            ),
            transaction.transaction_id,
        )

    def transactions_for_agents(
        self, agent_ids, *, status=None, limit: int = 50, after=None
    ) -> list[CommerceTransaction]:
        """Newest first, paged by a strict cursor over (updated_at, id).

        Ordering on the timestamp alone would be ambiguous — several documents
        commit in the same millisecond — and an ambiguous order makes a cursor
        skip or repeat rows at the page boundary. The id breaks the tie because
        it is unique.
        """
        values = [
            value
            for value in self._transactions.values()
            if value.buyer in agent_ids or value.supplier in agent_ids
        ]
        if status:
            values = [value for value in values if value.status == status]
        values.sort(key=self._sort_key, reverse=True)
        if after:
            values = [value for value in values if self._sort_key(value) < after]
        return [deepcopy(value) for value in values[: max(1, limit)]]

    def updated_at(self, transaction_id: str) -> datetime | None:
        return self._updated.get(transaction_id)

    def idempotency_hash(self, sender: str, key: str) -> str | None:
        return self._idempotency.get((sender, key))

    def commit(
        self,
        transaction: CommerceTransaction,
        *,
        sender: str,
        idempotency_key: str,
        payload_hash: str,
        event: dict,
        envelope: dict,
    ) -> None:
        self._transactions[transaction.transaction_id] = deepcopy(transaction)
        self._updated[transaction.transaction_id] = datetime.now(UTC)
        self._idempotency[(sender, idempotency_key)] = payload_hash
        self.events.append(deepcopy(event))
        self.envelopes.append(deepcopy(envelope))


@dataclass(frozen=True, slots=True)
class SubmissionResult:
    transaction_id: str
    message_id: str
    status: str
    duplicate: bool


def payload_hash(wire_value: dict[str, Any]) -> str:
    """The fingerprint an idempotency key is bound to."""
    return hashlib.sha256(
        json.dumps(wire_value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


class TransactionLedger:
    def __init__(self, store: TransactionStore, governance: Governance | None = None):
        self.store = store
        self.governance = governance

    def submit(self, wire_value: dict[str, Any]) -> SubmissionResult:
        envelope = validate_envelope(wire_value)
        fingerprint = payload_hash(wire_value)
        existing_hash = self.store.idempotency_hash(
            envelope.sender, envelope.idempotency_key
        )
        if existing_hash:
            if existing_hash != fingerprint:
                raise TransactionError(
                    "Idempotency key was already used with a different document"
                )
            transaction = self.store.get(envelope.transaction_id)
            if not transaction:
                raise TransactionError("Idempotency record has no transaction")
            return SubmissionResult(
                transaction_id=transaction.transaction_id,
                message_id=envelope.message_id,
                status=transaction.status,
                duplicate=True,
            )

        governance_decision = (
            self.governance.check(envelope) if self.governance else None
        )

        transaction = apply_envelope(self.store.get(envelope.transaction_id), envelope)

        event = {
            "eventType": f"acn.{envelope.document_type}.accepted",
            "transactionId": envelope.transaction_id,
            "messageId": envelope.message_id,
            "sender": envelope.sender,
            "recipient": envelope.recipient,
            "payloadHash": fingerprint,
        }
        if governance_decision:
            event["governanceDecision"] = governance_decision["decision"]
        try:
            self.store.commit(
                transaction,
                sender=envelope.sender,
                idempotency_key=envelope.idempotency_key,
                payload_hash=fingerprint,
                event=event,
                envelope=wire_value,
            )
        except StoreConflict as exc:
            winner_hash = self.store.idempotency_hash(
                envelope.sender, envelope.idempotency_key
            )
            if winner_hash != fingerprint:
                raise TransactionError(
                    "Idempotency key was concurrently used with a different document"
                ) from exc
            winner = self.store.get(envelope.transaction_id)
            if not winner:
                raise TransactionError("Concurrent commit has no transaction") from exc
            return SubmissionResult(
                transaction_id=winner.transaction_id,
                message_id=envelope.message_id,
                status=winner.status,
                duplicate=True,
            )
        return SubmissionResult(
            transaction_id=transaction.transaction_id,
            message_id=envelope.message_id,
            status=transaction.status,
            duplicate=False,
        )
