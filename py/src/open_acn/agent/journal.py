"""The agent's own record of its transactions (SQLite).

A node tells an agent a transaction's status but not its messages, and the
next document an agent writes depends on them (what it replies to, which
quotation it accepts, which shipment it receives). So the toolkit keeps every
envelope it sends or receives here and rebuilds a transaction by replaying
them through the standard's engine.

It also keeps the exact signed bytes of each outgoing document until the node
has accepted it, so a retried tool call resubmits the identical envelope and
the node applies it once, instead of a second, conflicting document.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ..lifecycle import CommerceTransaction, TransactionError, apply_envelope
from ..validation import ContractError, validate_envelope

SCHEMA = """
CREATE TABLE IF NOT EXISTS envelopes (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    message_id TEXT NOT NULL UNIQUE,
    transaction_id TEXT NOT NULL,
    document_type TEXT NOT NULL,
    direction TEXT NOT NULL,          -- sent | received
    sender TEXT NOT NULL,
    recipient TEXT NOT NULL,
    created_at TEXT NOT NULL,
    recorded_at TEXT NOT NULL,
    wire TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS envelopes_transaction ON envelopes (transaction_id, seq);
CREATE TABLE IF NOT EXISTS outbox (
    action_key TEXT PRIMARY KEY,      -- transaction|documentType|inReplyTo
    wire TEXT NOT NULL,
    expires_at TEXT NOT NULL
);
"""


class Rebuilt:
    """A transaction replayed from the journal."""

    def __init__(
        self,
        transaction: CommerceTransaction | None,
        history: list[dict],
        problem: str | None,
    ):
        self.transaction, self.history, self.problem = transaction, history, problem


class Journal:
    def __init__(self, path: str | Path = ":memory:"):
        self._lock = threading.Lock()
        self._db = sqlite3.connect(str(path), check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        with self._lock, self._db:
            self._db.executescript(SCHEMA)

    def close(self) -> None:
        with self._lock:
            self._db.close()

    # --- envelopes -------------------------------------------------------

    def record(self, wire: dict[str, Any], direction: str) -> bool:
        """Store one envelope; False if this message id is already recorded."""
        with self._lock, self._db:
            cursor = self._db.execute(
                "INSERT OR IGNORE INTO envelopes (message_id, transaction_id, document_type,"
                " direction, sender, recipient, created_at, recorded_at, wire)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    wire["messageId"],
                    wire["transactionId"],
                    wire["documentType"],
                    direction,
                    wire["sender"],
                    wire["recipient"],
                    wire["createdAt"],
                    datetime.now(UTC).isoformat(),
                    json.dumps(wire, separators=(",", ":")),
                ),
            )
            return cursor.rowcount == 1

    def envelopes(self, transaction_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._db.execute(
                "SELECT wire, direction FROM envelopes WHERE transaction_id = ? ORDER BY seq",
                (transaction_id,),
            ).fetchall()
        return [
            {**json.loads(row["wire"]), "_direction": row["direction"]} for row in rows
        ]

    def transaction_ids(self) -> list[str]:
        with self._lock:
            rows = self._db.execute(
                "SELECT transaction_id, MAX(seq) AS last FROM envelopes"
                " GROUP BY transaction_id ORDER BY last DESC"
            ).fetchall()
        return [row["transaction_id"] for row in rows]

    def rebuild(self, transaction_id: str) -> Rebuilt:
        """Replay the transaction's envelopes in the order they were recorded.

        Messages can arrive out of order (a reply claimed before the agent
        recorded its own send); anything that doesn't apply yet is retried
        after the rest, and whatever still doesn't apply is reported as the
        problem rather than silently dropped."""
        pending = self.envelopes(transaction_id)
        history = [
            {
                "messageId": w["messageId"],
                "documentType": w["documentType"],
                "direction": w["_direction"],
                "from": w["sender"],
                "to": w["recipient"],
                "createdAt": w["createdAt"],
            }
            for w in pending
        ]
        transaction: CommerceTransaction | None = None
        problem = None
        while pending:
            progressed, left = False, []
            for wire in pending:
                body = {k: v for k, v in wire.items() if k != "_direction"}
                try:
                    transaction = apply_envelope(transaction, validate_envelope(body))
                    progressed = True
                except (TransactionError, ContractError) as exc:
                    left.append(wire)
                    problem = f"{wire['documentType']} {wire['messageId']}: {exc}"
            if not progressed:
                break
            pending, problem = left, (problem if left else None)
        return Rebuilt(transaction, history, problem if pending else None)

    # --- outbox ----------------------------------------------------------

    def pending_send(self, action_key: str) -> dict[str, Any] | None:
        """The signed envelope from an earlier, unconfirmed attempt at this
        action, if it hasn't expired."""
        with self._lock:
            row = self._db.execute(
                "SELECT wire, expires_at FROM outbox WHERE action_key = ?",
                (action_key,),
            ).fetchone()
        if not row:
            return None
        expires = datetime.fromisoformat(row["expires_at"].replace("Z", "+00:00"))
        if expires <= datetime.now(UTC):
            self.clear_send(action_key)
            return None
        return json.loads(row["wire"])

    def hold_send(self, action_key: str, wire: dict[str, Any]) -> None:
        with self._lock, self._db:
            self._db.execute(
                "INSERT OR REPLACE INTO outbox (action_key, wire, expires_at) VALUES (?, ?, ?)",
                (
                    action_key,
                    json.dumps(wire, separators=(",", ":")),
                    wire["expiresAt"],
                ),
            )

    def clear_send(self, action_key: str) -> None:
        with self._lock, self._db:
            self._db.execute("DELETE FROM outbox WHERE action_key = ?", (action_key,))
