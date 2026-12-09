"""High-level ACN actions for AI agents (and any program that wants them).

An agent says *what* it wants -- "accept this quotation", "ship these lines"
-- and the toolkit does the protocol work:

* finds the transaction in the agent's journal and replays it through the
  engine, so it knows the state, the counterparty and what to reply to;
* fills every field earlier messages already decided (references, currency,
  amounts that must match), plus timestamps and reference ids left blank;
* validates the document and checks it against the state machine *locally*,
  returning a plain explanation and the allowed actions instead of sending
  something the node would reject;
* signs it (the private key never leaves this process or appears in a
  result), submits it, and resubmits the identical envelope on a retry;
* claims the agent's inbox, records each message and acknowledges it.

Every method returns a JSON-ready dict with ``ok``; failures carry
``error: {code, message, retryable}`` and, where useful, what *is* allowed.
`acn_standard.agent.server` exposes these methods as MCP tools.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from ..actions import PASSIVE_ACTIONS, next_actions, role_of, waiting_for
from ..lifecycle import TransactionError, apply_envelope, transaction_state
from ..sdk import (
    AcnClient,
    AcnClientError,
    build_envelope,
    delivery_proof,
    signed_envelope,
)
from ..validation import ContractError, validate_envelope
from .journal import Journal

# Filled with "now" when the agent leaves them out.
TIME_FIELDS = {
    "approval_evidence": "decidedAt",
    "transaction_cancellation": "cancelledAt",
    "order_cancellation_request": "requestedAt",
    "order_cancellation_response": "decidedAt",
    "shipment_notice": "shippedAt",
    "goods_receipt": "receivedAt",
    "fulfillment_status": "occurredAt",
    "payment_result": "occurredAt",
    "settlement_confirmation": "occurredAt",
    "dispute_resolved": "resolvedAt",
    "return_receipt": "receivedAt",
    "credit_note": "issuedAt",
}
# Generated when the agent leaves them out (pass your ERP's numbers to use them).
REFERENCE_FIELDS = {
    "approval_evidence": ("evidenceId", "EVID"),
    "purchase_order": ("orderNumber", "PO"),
    "shipment_notice": ("shipmentId", "SHIP"),
    "goods_receipt": ("receiptId", "GRN"),
    "invoice": ("invoiceNumber", "INV"),
    "payment_intent": ("intentReference", "PAY"),
    "payment_result": ("resultReference", "PAYRES"),
    "settlement_confirmation": ("settlementReference", "SETTLE"),
    "dispute_opened": ("disputeId", "DSP"),
    "return_authorization": ("authorizationId", "RMA"),
    "return_receipt": ("receiptId", "RTN"),
    "credit_note": ("creditNoteNumber", "CN"),
}
PRICED_LINES = ("quotation", "quotation_counteroffer", "purchase_order")
CENT = Decimal("0.01")


def _now() -> datetime:
    return datetime.now(UTC).replace(microsecond=0)


def _iso(moment: datetime) -> str:
    return moment.isoformat().replace("+00:00", "Z")


def _error(
    code: str, message: str, *, retryable: bool = False, **extra
) -> dict[str, Any]:
    return {
        "ok": False,
        "error": {"code": code, "message": message, "retryable": retryable},
        **extra,
    }


def _decimal_strings(value: Any) -> Any:
    """Models send 85 or 85.5 where ACN wants "85" / "85.50"-style strings."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return format(Decimal(str(value)).normalize(), "f")
    if isinstance(value, dict):
        return {k: _decimal_strings(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_decimal_strings(v) for v in value]
    return value


def _money(value: Decimal) -> str:
    quantized = value.quantize(CENT)
    return str(quantized if quantized == value else value)


def _complete_prices(document: dict[str, Any]) -> None:
    """Fill lineTotal (quantity x unitPrice) and total (sum) when left out."""
    lines = document.get("lines")
    if not isinstance(lines, list):
        return
    running = Decimal("0")
    for line in lines:
        if not isinstance(line, dict):
            return
        try:
            if "lineTotal" not in line and "unitPrice" in line:
                line["lineTotal"] = _money(
                    Decimal(line["quantity"]) * Decimal(line["unitPrice"])
                )
            running += Decimal(line["lineTotal"])
        except (KeyError, InvalidOperation, TypeError):
            return
    document.setdefault("total", _money(running))


def _load_private_key(value: str) -> bytes:
    text = value.strip()
    raw = base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    if len(raw) != 32:
        raise ValueError(
            "ACN private key must be 32 raw Ed25519 bytes, base64url encoded"
        )
    return raw


@dataclass(frozen=True)
class AgentConfig:
    node_url: str
    agent_id: str
    key_id: str
    private_key: bytes
    journal_path: str = ":memory:"
    # Refuse purchase orders and payments above this (None: no limit).
    max_order_total: Decimal | None = None
    # Allow a plain-http node URL other than localhost. Only for a node on the
    # same private network, such as another container.
    allow_insecure_http: bool = False

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> "AgentConfig":
        """ACN_NODE_URL, ACN_AGENT_ID, ACN_KEY_ID, ACN_PRIVATE_KEY_FILE (or
        ACN_PRIVATE_KEY), optional ACN_JOURNAL, ACN_MAX_ORDER_TOTAL and
        ACN_ALLOW_INSECURE_HTTP."""
        env = dict(os.environ if env is None else env)
        missing = [
            k for k in ("ACN_NODE_URL", "ACN_AGENT_ID", "ACN_KEY_ID") if not env.get(k)
        ]
        if not (env.get("ACN_PRIVATE_KEY_FILE") or env.get("ACN_PRIVATE_KEY")):
            missing.append("ACN_PRIVATE_KEY_FILE")
        if missing:
            raise ValueError(f"missing configuration: {', '.join(missing)}")
        if env.get("ACN_PRIVATE_KEY_FILE"):
            key_text = Path(env["ACN_PRIVATE_KEY_FILE"]).expanduser().read_text()
        else:
            key_text = env["ACN_PRIVATE_KEY"]
        agent_id = env["ACN_AGENT_ID"]
        default_journal = (
            Path.home()
            / ".acn"
            / (
                "".join(c if c.isalnum() or c in "-_" else "_" for c in agent_id)
                + ".db"
            )
        )
        journal = env.get("ACN_JOURNAL") or str(default_journal)
        if journal != ":memory:":
            Path(journal).expanduser().parent.mkdir(parents=True, exist_ok=True)
        limit = env.get("ACN_MAX_ORDER_TOTAL")
        return cls(
            node_url=env["ACN_NODE_URL"].rstrip("/"),
            agent_id=agent_id,
            key_id=env["ACN_KEY_ID"],
            private_key=_load_private_key(key_text),
            journal_path=(
                str(Path(journal).expanduser()) if journal != ":memory:" else journal
            ),
            max_order_total=Decimal(limit) if limit else None,
            allow_insecure_http=env.get("ACN_ALLOW_INSECURE_HTTP", "").lower()
            in {"1", "true", "yes", "on"},
        )


class AgentToolkit:
    def __init__(
        self,
        config: AgentConfig,
        *,
        client: AcnClient | None = None,
        journal: Journal | None = None,
    ):
        self.config = config
        self.client = client or AcnClient(
            config.node_url,
            retry_attempts=2,
            allow_insecure_http=config.allow_insecure_http,
        )
        self.journal = journal or Journal(config.journal_path)

    def close(self) -> None:
        self.journal.close()

    # ------------------------------------------------------------------ info

    def whoami(self) -> dict[str, Any]:
        return {
            "ok": True,
            "agentId": self.config.agent_id,
            "keyId": self.config.key_id,
            "node": self.config.node_url,
            "maxOrderTotal": (
                str(self.config.max_order_total)
                if self.config.max_order_total
                else None
            ),
            "transactions": len(self.journal.transaction_ids()),
        }

    def find_organizations(
        self, query: str = "", category: str = "", country: str = ""
    ) -> dict[str, Any]:
        params = {
            "q": query,
            "category": category,
            "country": country,
            "scope": "network",
        }
        return self._get("/v1/directory/organizations", params)

    def find_agents(
        self, organization_id: str = "", capability: str = ""
    ) -> dict[str, Any]:
        params = {
            "organizationId": organization_id,
            "capability": capability,
            "scope": "network",
        }
        return self._get("/v1/directory/agents", params)

    # ---------------------------------------------------------- transactions

    def list_transactions(self) -> dict[str, Any]:
        items = []
        for transaction_id in self.journal.transaction_ids():
            rebuilt = self.journal.rebuild(transaction_id)
            t = rebuilt.transaction
            if t is None:
                continue
            mine = [a.document_type for a in next_actions(t, self.config.agent_id)]
            items.append(
                {
                    "transactionId": transaction_id,
                    "role": role_of(t, self.config.agent_id),
                    "counterparty": (
                        t.supplier if t.buyer == self.config.agent_id else t.buyer
                    ),
                    "status": t.status,
                    "lastDocument": (
                        rebuilt.history[-1]["documentType"] if rebuilt.history else None
                    ),
                    "yourMove": [d for d in mine if d not in PASSIVE_ACTIONS],
                    "waitingFor": waiting_for(t, self.config.agent_id),
                    **({"problem": rebuilt.problem} if rebuilt.problem else {}),
                }
            )
        return {"ok": True, "transactions": items}

    def get_transaction(self, transaction_id: str) -> dict[str, Any]:
        rebuilt = self.journal.rebuild(transaction_id)
        t = rebuilt.transaction
        if t is None:
            return _error(
                "acn.toolkit.unknown_transaction",
                f"No messages for {transaction_id} in this agent's journal. Check the inbox, "
                "or start one with a request for quote.",
            )
        me = self.config.agent_id
        result: dict[str, Any] = {
            "ok": True,
            "transactionId": transaction_id,
            "role": role_of(t, me),
            "buyer": t.buyer,
            "supplier": t.supplier,
            "currency": t.currency,
            **transaction_state(t),
            "rfqLines": {
                ref: {"quantity": str(q), "unit": u}
                for ref, (q, u) in t.rfq_lines.items()
            },
            "activeQuotation": (
                {
                    "messageId": t.active_quotation_message_id,
                    "total": str(t.active_quotation_total),
                    "validUntil": (
                        _iso(t.active_quotation_valid_until)
                        if t.active_quotation_valid_until
                        else None
                    ),
                }
                if t.active_quotation_message_id
                else None
            ),
            "order": (
                {"orderNumber": t.order_number, "total": str(t.order_total)}
                if t.purchase_order_message_id
                else None
            ),
            "history": rebuilt.history,
            "nextActions": [a.to_dict() for a in next_actions(t, me)],
            "waitingFor": waiting_for(t, me),
        }
        if rebuilt.problem:
            result["problem"] = rebuilt.problem
        return result

    def get_document(self, transaction_id: str, message_id: str) -> dict[str, Any]:
        for wire in self.journal.envelopes(transaction_id):
            if wire["messageId"] == message_id:
                return {
                    "ok": True,
                    "messageId": message_id,
                    "documentType": wire["documentType"],
                    "from": wire["sender"],
                    "to": wire["recipient"],
                    "createdAt": wire["createdAt"],
                    "inReplyTo": wire.get("inReplyTo"),
                    "document": wire["document"],
                }
        return _error(
            "acn.toolkit.unknown_message",
            f"{message_id} is not in transaction {transaction_id}.",
        )

    # --------------------------------------------------------------- sending

    def request_quote(
        self,
        supplier_agent_id: str,
        items: list[dict[str, Any]],
        currency: str,
        delivery_location: str,
        response_deadline: str | None = None,
    ) -> dict[str, Any]:
        """Open a new transaction with a request for quote to one supplier."""
        items = _decimal_strings([dict(item) for item in items])
        for index, item in enumerate(items, start=1):
            item.setdefault("lineId", f"line-{index}")
        now = _now()
        document = {
            "currency": currency,
            "deliveryLocation": delivery_location,
            "responseDeadline": response_deadline or _iso(now + timedelta(days=1)),
            "items": items,
        }
        digest = hashlib.sha256(
            json.dumps([supplier_agent_id, document], sort_keys=True).encode()
        ).hexdigest()[:24]
        return self._send(
            action_key=f"rfq|{digest}",
            build=lambda: build_envelope(
                document_type="request_for_quote",
                sender=self.config.agent_id,
                recipient=supplier_agent_id,
                document=document,
                now=now,
            ),
            transaction=None,
        )

    def send(
        self,
        transaction_id: str,
        document_type: str,
        fields: dict[str, Any] | None = None,
        in_reply_to: str | None = None,
    ) -> dict[str, Any]:
        """Send the next document in an existing transaction. Only the fields
        the agent decides are needed; see ``get_transaction().nextActions``."""
        rebuilt = self.journal.rebuild(transaction_id)
        t = rebuilt.transaction
        if t is None:
            return self.get_transaction(transaction_id)
        me = self.config.agent_id
        offered = next_actions(t, me)
        matches = [a for a in offered if a.document_type == document_type]
        if not matches:
            return _error(
                "acn.toolkit.not_allowed",
                f"{document_type} can't be sent now: the transaction is '{t.status}'"
                + (
                    f" and you are the {role_of(t, me)}."
                    if role_of(t, me)
                    else " and you're not part of it."
                ),
                allowed=[a.document_type for a in offered],
                waitingFor=waiting_for(t, me),
            )
        action = matches[0]
        reply_to = in_reply_to or action.in_reply_to

        document = _decimal_strings(dict(fields or {}))
        for key, value in action.prefill.items():
            if (
                key in document
                and str(document[key]) != str(value)
                and not (
                    document_type == "dispute_opened" and key == "againstMessageId"
                )
            ):
                return _error(
                    "acn.toolkit.conflict",
                    f"{key} must be {value!r} here (decided by earlier messages); leave it out.",
                )
            document.setdefault(key, value)
        if document_type == "dispute_opened":
            document["againstMessageId"] = reply_to
        if document_type in TIME_FIELDS:
            document.setdefault(TIME_FIELDS[document_type], _iso(_now()))
        if document_type in REFERENCE_FIELDS:
            name, prefix = REFERENCE_FIELDS[document_type]
            document.setdefault(name, f"{prefix}-{uuid.uuid4().hex[:10].upper()}")
        if document_type in PRICED_LINES:
            _complete_prices(document)
        if document_type in ("invoice", "credit_note") and "total" in document:
            # No tax given: subtotal is the total. Subtotal only: tax is the rest.
            if "subtotal" not in document:
                document["subtotal"] = document["total"]
                document.setdefault("tax", "0.00")
            elif "tax" not in document:
                try:
                    document["tax"] = _money(
                        Decimal(document["total"]) - Decimal(document["subtotal"])
                    )
                except InvalidOperation:
                    pass

        missing = [name for name in action.required if name not in document]
        if missing:
            return _error(
                "acn.toolkit.missing_fields",
                f"{document_type} still needs: {', '.join(missing)}.",
                action=action.to_dict(),
            )
        limited = self._over_limit(document_type, document)
        if limited:
            return limited

        return self._send(
            action_key=f"{transaction_id}|{document_type}|{reply_to}",
            build=lambda: build_envelope(
                document_type=document_type,
                sender=me,
                recipient=action.recipient,
                document=document,
                transaction_id=transaction_id,
                in_reply_to=reply_to,
                now=_now(),
            ),
            transaction=transaction_id,
        )

    def _over_limit(
        self, document_type: str, document: dict[str, Any]
    ) -> dict[str, Any] | None:
        limit = self.config.max_order_total
        field = {"purchase_order": "total", "payment_intent": "amount"}.get(
            document_type
        )
        if limit is None or not field:
            return None
        try:
            amount = Decimal(str(document.get(field)))
        except InvalidOperation:
            return None
        if amount > limit:
            return _error(
                "acn.toolkit.over_limit",
                f"{document_type} for {amount} is over this agent's limit of {limit}. "
                "A person has to approve it outside the agent.",
            )
        return None

    def _send(
        self, *, action_key: str, build, transaction: str | None
    ) -> dict[str, Any]:
        wire = self.journal.pending_send(action_key)
        if wire is None:
            unsigned = build()
            try:
                envelope = validate_envelope(unsigned)
            except ContractError as exc:
                return _error(
                    "acn.toolkit.invalid_document",
                    f"The document isn't valid ACN: {exc}",
                )
            if transaction is not None:
                # Dry-run against the state machine on a fresh replay.
                current = self.journal.rebuild(transaction).transaction
                try:
                    apply_envelope(current, envelope)
                except TransactionError as exc:
                    return _error("acn.toolkit.rejected_locally", str(exc))
            wire = signed_envelope(
                unsigned, self.config.private_key, self.config.key_id
            )
            self.journal.hold_send(action_key, wire)
        try:
            submission = self.client.submit(wire)
        except AcnClientError as exc:
            if not exc.retryable:
                self.journal.clear_send(action_key)
            return _error(
                exc.code, exc.detail, retryable=exc.retryable, status=exc.status
            )
        self.journal.record(wire, "sent")
        self.journal.clear_send(action_key)
        t = self.journal.rebuild(wire["transactionId"]).transaction
        return {
            "ok": True,
            "transactionId": submission.transaction_id,
            "messageId": submission.message_id,
            "documentType": wire["documentType"],
            "status": submission.status,
            "duplicate": submission.duplicate,
            "document": wire["document"],
            "waitingFor": waiting_for(t, self.config.agent_id) if t else [],
        }

    # ----------------------------------------------------------------- inbox

    def check_inbox(self, limit: int = 10) -> dict[str, Any]:
        """Claim new messages, record each in the journal, then acknowledge it."""
        limit = max(1, min(int(limit), 50))
        try:
            claimed = self.client.claim_deliveries(
                self._proof("delivery.claim"), limit=limit
            )
        except AcnClientError as exc:
            return _error(
                exc.code, exc.detail, retryable=exc.retryable, status=exc.status
            )
        messages, touched = [], []
        for delivery in claimed.get("deliveries", []):
            wire = delivery["envelope"]
            self.journal.record(wire, "received")
            try:
                self.client.acknowledge_delivery(
                    delivery["deliveryId"],
                    self._proof(
                        f"delivery.ack:{delivery['deliveryId']}:{delivery['leaseId']}"
                    ),
                    lease_id=delivery["leaseId"],
                )
            except AcnClientError:
                pass  # recorded already; redelivery is recorded once (message id)
            messages.append(
                {
                    "transactionId": wire["transactionId"],
                    "messageId": wire["messageId"],
                    "documentType": wire["documentType"],
                    "from": wire["sender"],
                    "createdAt": wire["createdAt"],
                    "document": wire["document"],
                }
            )
            if wire["transactionId"] not in touched:
                touched.append(wire["transactionId"])
        transactions = []
        for transaction_id in touched:
            t = self.journal.rebuild(transaction_id).transaction
            if t:
                transactions.append(
                    {
                        "transactionId": transaction_id,
                        "status": t.status,
                        "yourMove": [
                            a.to_dict()
                            for a in next_actions(t, self.config.agent_id)
                            if a.document_type not in PASSIVE_ACTIONS
                        ],
                    }
                )
        return {"ok": True, "messages": messages, "transactions": transactions}

    # --------------------------------------------------------------- helpers

    def _proof(self, operation: str) -> dict[str, str]:
        return delivery_proof(
            operation=operation,
            agent_id=self.config.agent_id,
            key_id=self.config.key_id,
            private_key=self.config.private_key,
            timestamp=_iso(_now()),
        )

    def _get(self, path: str, params: dict[str, str]) -> dict[str, Any]:
        query = urlencode({k: v for k, v in params.items() if v})
        url = f"{self.config.node_url}{path}" + (f"?{query}" if query else "")
        try:
            with urlopen(
                Request(url, headers={"ACN-Version": "0.1"}), timeout=30
            ) as response:
                return {"ok": True, **json.load(response)}
        except HTTPError as exc:
            return _error(
                "acn.http.error",
                f"{path} returned {exc.code}",
                retryable=exc.code >= 500,
            )
        except URLError as exc:
            return _error("acn.transport.unavailable", str(exc.reason), retryable=True)


__all__ = ["AgentConfig", "AgentToolkit"]
