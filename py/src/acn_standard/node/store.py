"""Persistence for a reference node: memory for tests, SQLite for anything else.

Two stores. `DocumentStore` holds registry, connection, delivery and
federation records as JSON documents in named collections. The transaction
store implements `acn_standard.ledger.TransactionStore` and additionally
keeps every accepted envelope so a participant can read its history.
"""

from __future__ import annotations

from copy import deepcopy
from datetime import UTC, datetime
import json
import sqlite3
import threading
from typing import Any, Callable, Protocol

from ..ledger import (
    InMemoryTransactionStore,
    StaleTransaction,
    StoreConflict,
    expected_revision,
    decode_transaction,
    encode_transaction,
)
from ..lifecycle import CommerceTransaction


class DocumentStore(Protocol):
    def get(self, collection: str, key: str) -> dict[str, Any] | None: ...

    def put(self, collection: str, key: str, value: dict[str, Any]) -> None: ...

    def insert(self, collection: str, key: str, value: dict[str, Any]) -> bool: ...

    def delete(self, collection: str, key: str) -> None: ...

    def find(
        self, collection: str, where: Callable[[dict[str, Any]], bool] | None = None
    ) -> list[dict[str, Any]]: ...


class MemoryDocumentStore:
    def __init__(self):
        self._data: dict[str, dict[str, dict[str, Any]]] = {}
        self._lock = threading.RLock()

    def get(self, collection, key):
        with self._lock:
            value = self._data.get(collection, {}).get(key)
            return deepcopy(value) if value is not None else None

    def put(self, collection, key, value):
        with self._lock:
            self._data.setdefault(collection, {})[key] = deepcopy(value)

    def insert(self, collection, key, value):
        """Store only if absent; False when the key already exists."""
        with self._lock:
            bucket = self._data.setdefault(collection, {})
            if key in bucket:
                return False
            bucket[key] = deepcopy(value)
            return True

    def delete(self, collection, key):
        with self._lock:
            self._data.get(collection, {}).pop(key, None)

    def find(self, collection, where=None):
        with self._lock:
            values = [
                deepcopy(item) for item in self._data.get(collection, {}).values()
            ]
        return [item for item in values if where is None or where(item)]


class MemoryTransactionStore(InMemoryTransactionStore):
    def envelopes_for(self, transaction_id: str) -> list[dict]:
        return [
            deepcopy(item)
            for item in self.envelopes
            if item.get("transactionId") == transaction_id
        ]


SCHEMA = """
    CREATE TABLE IF NOT EXISTS documents (
        collection TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL,
        PRIMARY KEY (collection, key));
    CREATE TABLE IF NOT EXISTS transactions (
        transaction_id TEXT PRIMARY KEY, state TEXT NOT NULL,
        updated_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS idempotency (
        sender TEXT NOT NULL, idempotency_key TEXT NOT NULL,
        payload_hash TEXT NOT NULL, PRIMARY KEY (sender, idempotency_key));
    CREATE TABLE IF NOT EXISTS envelopes (
        sequence INTEGER PRIMARY KEY AUTOINCREMENT,
        transaction_id TEXT NOT NULL, envelope TEXT NOT NULL,
        event TEXT NOT NULL);
    CREATE INDEX IF NOT EXISTS envelopes_by_transaction
        ON envelopes (transaction_id, sequence);
"""


class SqliteDatabase:
    """One SQLite file shared by both stores, serialized by a lock."""

    def __init__(self, path: str):
        self.connection = sqlite3.connect(path, check_same_thread=False)
        self.connection.execute("PRAGMA journal_mode=WAL")
        self.lock = threading.RLock()
        with self.lock, self.connection:
            self.connection.executescript(SCHEMA)


class SqliteDocumentStore:
    def __init__(self, database: SqliteDatabase):
        self.db = database

    def get(self, collection, key):
        with self.db.lock:
            row = self.db.connection.execute(
                "SELECT value FROM documents WHERE collection=? AND key=?",
                (collection, key),
            ).fetchone()
        return json.loads(row[0]) if row else None

    def put(self, collection, key, value):
        with self.db.lock, self.db.connection:
            self.db.connection.execute(
                "INSERT INTO documents VALUES (?,?,?) ON CONFLICT(collection, key) "
                "DO UPDATE SET value=excluded.value",
                (collection, key, json.dumps(value)),
            )

    def insert(self, collection, key, value):
        try:
            with self.db.lock, self.db.connection:
                self.db.connection.execute(
                    "INSERT INTO documents VALUES (?,?,?)",
                    (collection, key, json.dumps(value)),
                )
            return True
        except sqlite3.IntegrityError:
            return False

    def delete(self, collection, key):
        with self.db.lock, self.db.connection:
            self.db.connection.execute(
                "DELETE FROM documents WHERE collection=? AND key=?", (collection, key)
            )

    def find(self, collection, where=None):
        with self.db.lock:
            rows = self.db.connection.execute(
                "SELECT value FROM documents WHERE collection=?", (collection,)
            ).fetchall()
        values = [json.loads(row[0]) for row in rows]
        return [item for item in values if where is None or where(item)]


class SqliteTransactionStore:
    def __init__(self, database: SqliteDatabase):
        self.db = database

    def get(self, transaction_id: str) -> CommerceTransaction | None:
        with self.db.lock:
            row = self.db.connection.execute(
                "SELECT state FROM transactions WHERE transaction_id=?",
                (transaction_id,),
            ).fetchone()
        return decode_transaction(json.loads(row[0])) if row else None

    def idempotency_hash(self, sender: str, key: str) -> str | None:
        with self.db.lock:
            row = self.db.connection.execute(
                "SELECT payload_hash FROM idempotency WHERE sender=? AND idempotency_key=?",
                (sender, key),
            ).fetchone()
        return row[0] if row else None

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
        stored = self.get(transaction.transaction_id)
        if (stored.revision if stored else 0) != expected_revision(transaction):
            raise StaleTransaction("transaction changed since it was read")
        try:
            with self.db.lock, self.db.connection:
                current = self.db.connection.execute(
                    "SELECT state FROM transactions WHERE transaction_id=?",
                    (transaction.transaction_id,),
                ).fetchone()
                revision = json.loads(current[0]).get("revision", 0) if current else 0
                if revision != expected_revision(transaction):
                    raise StaleTransaction("transaction changed since it was read")
                self.db.connection.execute(
                    "INSERT INTO idempotency VALUES (?,?,?)",
                    (sender, idempotency_key, payload_hash),
                )
                self.db.connection.execute(
                    "INSERT INTO transactions VALUES (?,?,?) ON CONFLICT(transaction_id) "
                    "DO UPDATE SET state=excluded.state, updated_at=excluded.updated_at",
                    (
                        transaction.transaction_id,
                        json.dumps(encode_transaction(transaction)),
                        datetime.now(UTC).isoformat(),
                    ),
                )
                self.db.connection.execute(
                    "INSERT INTO envelopes (transaction_id, envelope, event) VALUES (?,?,?)",
                    (
                        transaction.transaction_id,
                        json.dumps(envelope),
                        json.dumps(event),
                    ),
                )
        except sqlite3.IntegrityError as exc:
            raise StoreConflict("idempotency key already committed") from exc

    def envelopes_for(self, transaction_id: str) -> list[dict]:
        with self.db.lock:
            rows = self.db.connection.execute(
                "SELECT envelope FROM envelopes WHERE transaction_id=? ORDER BY sequence",
                (transaction_id,),
            ).fetchall()
        return [json.loads(row[0]) for row in rows]


def open_stores(path: str | None):
    """(DocumentStore, TransactionStore) — SQLite at `path`, or memory."""
    if not path:
        return MemoryDocumentStore(), MemoryTransactionStore()
    database = SqliteDatabase(path)
    return SqliteDocumentStore(database), SqliteTransactionStore(database)
