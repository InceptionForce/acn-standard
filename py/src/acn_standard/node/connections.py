"""Partner connections and the authorization rule they feed.

Normative text: `specification/connections-and-authorization.md`.

Two organizations may trade only after one requests a connection and the
other accepts it. A connection lists the capabilities it covers and,
optionally, the product categories. When the organizations are homed on
different nodes, both nodes hold the same connection record and every
change to it is forwarded to the other node before it takes effect.
"""

from __future__ import annotations

from datetime import timedelta
import uuid
from typing import Any

from ..capabilities import required_capability
from .errors import Conflict, Forbidden, Invalid, NotFound
from .identity import parse_timestamp, timestamp, utc_now
from .registry import _categories, capabilities
from .store import DocumentStore

DECISIONS = ("accepted", "rejected", "revoked")


class Connections:
    def __init__(self, store: DocumentStore):
        self.store = store

    def create(
        self,
        buyer: str,
        seller: str,
        buyer_node: str,
        seller_node: str,
        value: dict[str, Any],
    ) -> dict[str, Any]:
        allowed = {
            "buyer",
            "seller",
            "capabilities",
            "productCategories",
            "expiresInDays",
        }
        if not isinstance(value, dict) or set(value) - allowed:
            raise Invalid("connection request has invalid fields")
        if buyer == seller:
            raise Invalid("connection organizations must differ")
        expires_in = value.get("expiresInDays", 30)
        if not isinstance(expires_in, int) or not 1 <= expires_in <= 30:
            raise Invalid("expiresInDays must be between 1 and 30")
        now = utc_now()
        return {
            "connectionId": f"connection:{uuid.uuid4().hex}",
            "buyer": buyer,
            "seller": seller,
            "buyerNode": buyer_node,
            "sellerNode": seller_node,
            "capabilities": capabilities(value.get("capabilities")),
            "productCategories": _categories(value.get("productCategories")),
            "status": "pending",
            "createdAt": timestamp(now),
            "expiresAt": timestamp(now + timedelta(days=expires_in)),
        }

    def save(self, record: dict[str, Any]) -> dict[str, Any]:
        if not self.store.insert("connections", record["connectionId"], record):
            raise Conflict("connectionId already exists")
        return record

    def accept_remote(self, record: Any, from_node: str) -> dict[str, Any]:
        """Store a pending connection forwarded by the buyer's home node."""
        required = {
            "connectionId",
            "buyer",
            "seller",
            "buyerNode",
            "sellerNode",
            "capabilities",
            "productCategories",
            "status",
            "createdAt",
            "expiresAt",
        }
        if not isinstance(record, dict) or set(record) != required:
            raise Invalid("forwarded connection has invalid fields")
        if record["buyerNode"] != from_node:
            raise Forbidden(
                "only the buyer's home node may forward a connection request"
            )
        if record["status"] != "pending":
            raise Invalid("a forwarded connection must be pending")
        capabilities(record["capabilities"])
        _categories(record["productCategories"])
        existing = self.store.get("connections", record["connectionId"])
        if existing:
            if existing == record:
                return existing  # a retry of the same forward
            raise Conflict("connectionId already exists with different content")
        return self.save(record)

    def get(self, connection_id: str) -> dict[str, Any]:
        record = self.store.get("connections", connection_id)
        if not record:
            raise NotFound("connection was not found")
        return record

    def decide(
        self,
        connection_id: str,
        organization_id: str,
        decision: Any,
        reason: Any = None,
    ) -> dict[str, Any]:
        """Return the connection as it will be after the decision, unsaved.

        The caller forwards it to the other node first when the parties are
        on different nodes, and saves only once that succeeds.
        """
        if decision not in DECISIONS:
            raise Invalid("decision must be accepted, rejected or revoked")
        record = self.get(connection_id)
        if organization_id not in {record["buyer"], record["seller"]}:
            raise Forbidden("organization is not a party to this connection")
        if (
            record["status"] == "pending"
            and parse_timestamp(record["expiresAt"]) <= utc_now()
        ):
            record["status"] = "expired"
            self.store.put("connections", connection_id, record)
            raise Conflict("connection request has expired")
        if decision in {"accepted", "rejected"}:
            if organization_id != record["seller"] or record["status"] != "pending":
                raise Conflict(
                    "only the seller may accept or reject a pending connection"
                )
        if decision == "revoked" and record["status"] not in {"pending", "accepted"}:
            raise Conflict("connection cannot be revoked from its current state")
        if reason is not None and (
            not isinstance(reason, str) or not reason.strip() or len(reason) > 1000
        ):
            raise Invalid("reason must be 1-1000 characters")
        record["status"] = decision
        record["updatedAt"] = timestamp(utc_now())
        record["decidedBy"] = organization_id
        if reason:
            record["reason"] = reason.strip()
        return record

    def apply_remote_decision(
        self, connection_id: str, value: Any, from_node: str
    ) -> dict[str, Any]:
        if not isinstance(value, dict) or set(value) - {
            "decision",
            "decidedBy",
            "reason",
        }:
            raise Invalid("forwarded decision has invalid fields")
        record = self.get(connection_id)
        decided_by = value.get("decidedBy")
        side_node = (
            record["buyerNode"]
            if decided_by == record["buyer"]
            else record["sellerNode"] if decided_by == record["seller"] else None
        )
        if side_node != from_node:
            raise Forbidden(
                "only the deciding organization's home node may forward a decision"
            )
        if record["status"] == value.get("decision"):
            return record  # a retry of the same forward
        updated = self.decide(
            connection_id, decided_by, value.get("decision"), value.get("reason")
        )
        self.store.put("connections", connection_id, updated)
        return updated

    def for_organization(self, organization_id: str) -> list[dict[str, Any]]:
        values = self.store.find(
            "connections",
            lambda item: organization_id in {item["buyer"], item["seller"]},
        )
        return sorted(values, key=lambda item: item["createdAt"], reverse=True)

    def authorize(
        self,
        sender: dict[str, Any],
        recipient: dict[str, Any],
        document_type: str,
        product_categories: list[str] | None = None,
    ) -> dict[str, Any]:
        """The authorization rule. `sender` and `recipient` are agent records."""
        if (
            recipient.get("status") != "active"
            or recipient.get("organizationStatus") != "active"
        ):
            raise Forbidden("recipient agent or organization is not active")
        source, target = sender["organizationId"], recipient["organizationId"]
        if source == target:
            return {"decision": "same_organization"}
        needed = required_capability(document_type)
        categories = set(product_categories or [])
        for record in self.store.find(
            "connections",
            lambda item: item["status"] == "accepted"
            and {item["buyer"], item["seller"]} == {source, target},
        ):
            if needed not in record["capabilities"]:
                continue
            if (
                categories
                and record["productCategories"]
                and not categories <= set(record["productCategories"])
            ):
                continue
            return {"decision": "connected", "connectionId": record["connectionId"]}
        raise Forbidden(
            f"no accepted connection between {source} and {target} covers {needed}"
        )
