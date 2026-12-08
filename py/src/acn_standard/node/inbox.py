"""Delivery inbox: how an agent receives documents without a public endpoint.

Normative text: `specification/delivery-inbox.md`.

Every accepted document addressed to an agent homed on this node becomes a
delivery. The agent claims deliveries under a lease, processes them, and
acknowledges each one. A lease that expires puts the delivery back in the
queue, so an agent that crashes mid-work loses nothing.
"""

from __future__ import annotations

from datetime import timedelta
import threading
import uuid
from typing import Any

from .errors import Conflict, Invalid
from .identity import parse_timestamp, timestamp, utc_now
from .store import DocumentStore

MAX_LEASE_SECONDS = 300
MAX_CLAIM = 100


class Inbox:
    def __init__(self, store: DocumentStore, *, default_lease_seconds: int = 60):
        self.store = store
        self.default_lease = default_lease_seconds
        # Claim reads then writes; without the lock two concurrent claims
        # could lease the same delivery to two workers.
        self._lock = threading.Lock()

    def enqueue(self, envelope: dict[str, Any]) -> str:
        delivery_id = f"dlv_{uuid.uuid4().hex}"
        self.store.put(
            "deliveries",
            delivery_id,
            {
                "deliveryId": delivery_id,
                "recipient": envelope["recipient"],
                "messageId": envelope["messageId"],
                "transactionId": envelope["transactionId"],
                "envelope": envelope,
                "status": "pending",
                "attempts": 0,
                "createdAt": timestamp(utc_now()),
            },
        )
        return delivery_id

    def _claim(
        self, recipient: str, limit: Any = 10, lease_seconds: Any = None
    ) -> dict:
        if not isinstance(limit, int) or not 1 <= limit <= MAX_CLAIM:
            raise Invalid(f"limit must be an integer from 1 to {MAX_CLAIM}")
        lease = self.default_lease if lease_seconds is None else lease_seconds
        if not isinstance(lease, int) or not 1 <= lease <= MAX_LEASE_SECONDS:
            raise Invalid(
                f"leaseSeconds must be an integer from 1 to {MAX_LEASE_SECONDS}"
            )
        now = utc_now()

        def available(item):
            if item["recipient"] != recipient:
                return False
            if item["status"] == "pending":
                return True
            return (
                item["status"] == "leased"
                and parse_timestamp(item["leaseUntil"]) <= now
            )

        ready = sorted(
            self.store.find("deliveries", available), key=lambda i: i["createdAt"]
        )
        claimed = []
        for item in ready[:limit]:
            item.update(
                status="leased",
                leaseId=f"lease_{uuid.uuid4().hex}",
                leaseUntil=timestamp(now + timedelta(seconds=lease)),
                attempts=item["attempts"] + 1,
            )
            self.store.put("deliveries", item["deliveryId"], item)
            claimed.append(
                {
                    "deliveryId": item["deliveryId"],
                    "messageId": item["messageId"],
                    "transactionId": item["transactionId"],
                    "leaseId": item["leaseId"],
                    "leaseUntil": item["leaseUntil"],
                    "attempt": item["attempts"],
                    "envelope": item["envelope"],
                }
            )
        return {"deliveries": claimed}

    def _acknowledge(self, recipient: str, delivery_id: str, lease_id: Any) -> dict:
        item = self._held(recipient, delivery_id)
        if item["status"] == "acknowledged":
            if item.get("leaseId") == lease_id:
                return {
                    "deliveryId": delivery_id,
                    "status": "acknowledged",
                    "duplicate": True,
                }
            raise Conflict("delivery lease is missing, expired, or does not match")
        self._check_lease(item, lease_id)
        item.update(status="acknowledged", acknowledgedAt=timestamp(utc_now()))
        self.store.put("deliveries", delivery_id, item)
        return {"deliveryId": delivery_id, "status": "acknowledged", "duplicate": False}

    def _reject(
        self, recipient: str, delivery_id: str, lease_id: Any, reason: Any
    ) -> dict:
        if not isinstance(reason, str) or not reason.strip() or len(reason) > 1000:
            raise Invalid("reason must be 1-1000 characters")
        item = self._held(recipient, delivery_id)
        self._check_lease(item, lease_id)
        item.update(status="pending", lastRejection=reason.strip())
        item.pop("leaseId", None)
        item.pop("leaseUntil", None)
        self.store.put("deliveries", delivery_id, item)
        return {"deliveryId": delivery_id, "status": "pending"}

    def _held(self, recipient: str, delivery_id: str) -> dict:
        item = self.store.get("deliveries", delivery_id)
        if not item or item["recipient"] != recipient:
            raise Conflict("delivery lease is missing, expired, or does not match")
        return item

    @staticmethod
    def _check_lease(item: dict, lease_id: Any) -> None:
        if (
            item["status"] != "leased"
            or item.get("leaseId") != lease_id
            or parse_timestamp(item["leaseUntil"]) <= utc_now()
        ):
            raise Conflict("delivery lease is missing, expired, or does not match")

    def claim(self, recipient, limit=10, lease_seconds=None):
        with self._lock:
            return self._claim(recipient, limit, lease_seconds)

    def acknowledge(self, recipient, delivery_id, lease_id):
        with self._lock:
            return self._acknowledge(recipient, delivery_id, lease_id)

    def reject(self, recipient, delivery_id, lease_id, reason):
        with self._lock:
            return self._reject(recipient, delivery_id, lease_id, reason)
