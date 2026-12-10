"""The reference ACN node: registry, directory, connections, inbox, ledger and
federation composed behind one object. `open_acn.node.http` exposes it
over HTTP; tests and the conformance harness can also drive it directly.
"""

from __future__ import annotations

from collections import defaultdict
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
import os
import threading
from typing import Any
from urllib.parse import quote

from ..extensions import validate_network_extension
from ..ledger import StaleTransaction, TransactionLedger
from ..lifecycle import (
    HANDLERS,
    CommerceTransaction,
    TransactionError,
    transaction_state,
)
from ..validation import ContractError, validate_envelope
from .connections import Connections
from .errors import (
    Conflict,
    Forbidden,
    Invalid,
    NodeError,
    NotFound,
    Unauthenticated,
    Unavailable,
)
from .federation import Federation, parse_peer
from .identity import NODE_ID_PATTERN, load_or_create_node_key
from .inbox import Inbox
from .registry import Registry
from .store import open_stores

PROFILES = (
    "document",
    "transaction-execution",
    "registry",
    "directory",
    "connections",
    "inbox",
    "federation",
)


def _flag(value: str | None) -> bool:
    return (value or "").strip().lower() in {"1", "true", "yes", "on"}


@dataclass
class NodeConfig:
    node_id: str
    url: str
    host: str = "127.0.0.1"
    port: int = 8700
    key_file: str | None = None
    database: str | None = None
    admin_token: str | None = None
    open_registration: bool = False
    peers: list[str] = field(default_factory=list)
    clock_skew_seconds: int = 300
    record_ttl_seconds: int = 60
    federation_timeout_seconds: float = 10
    lock_timeout_seconds: float = 5
    lease_seconds: int = 60
    max_body_bytes: int = 1_048_576
    max_organizations: int | None = None
    allow_insecure_peers: bool = False

    @classmethod
    def from_environment(cls, environ=None) -> "NodeConfig":
        env = os.environ if environ is None else environ
        host = env.get("ACN_NODE_HOST", "127.0.0.1")
        port = int(env.get("ACN_NODE_PORT", "8700"))
        node_id = env.get("ACN_NODE_ID", "")
        return cls(
            node_id=node_id,
            url=env.get("ACN_NODE_URL", f"http://{host}:{port}"),
            host=host,
            port=port,
            key_file=env.get("ACN_NODE_KEY_FILE", "acn-node.key") or None,
            database=env.get("ACN_NODE_DATABASE") or None,
            admin_token=env.get("ACN_NODE_ADMIN_TOKEN") or None,
            open_registration=_flag(env.get("ACN_NODE_OPEN_REGISTRATION")),
            peers=[
                item
                for item in env.get("ACN_NODE_PEERS", "").split(",")
                if item.strip()
            ],
            clock_skew_seconds=int(env.get("ACN_NODE_CLOCK_SKEW_SECONDS", "300")),
            record_ttl_seconds=int(env.get("ACN_NODE_RECORD_TTL_SECONDS", "60")),
            federation_timeout_seconds=float(
                env.get("ACN_NODE_FEDERATION_TIMEOUT_SECONDS", "10")
            ),
            lock_timeout_seconds=float(env.get("ACN_NODE_LOCK_TIMEOUT_SECONDS", "5")),
            lease_seconds=int(env.get("ACN_NODE_LEASE_SECONDS", "60")),
            max_body_bytes=int(env.get("ACN_NODE_MAX_BODY_BYTES", "1048576")),
            max_organizations=(
                int(env["ACN_NODE_MAX_ORGANIZATIONS"])
                if env.get("ACN_NODE_MAX_ORGANIZATIONS")
                else None
            ),
            allow_insecure_peers=_flag(env.get("ACN_NODE_ALLOW_INSECURE_PEERS")),
        )

    def validate(self) -> None:
        if not NODE_ID_PATTERN.fullmatch(self.node_id):
            raise ValueError(
                "ACN_NODE_ID must match node:<lowercase id>, e.g. node:accra-1"
            )
        if not self.admin_token and not self.open_registration:
            raise ValueError(
                "set ACN_NODE_ADMIN_TOKEN, or ACN_NODE_OPEN_REGISTRATION=true to let "
                "anyone register an organization"
            )
        if self.admin_token and len(self.admin_token) < 16:
            raise ValueError("ACN_NODE_ADMIN_TOKEN must be at least 16 characters")


class Node:
    def __init__(self, config: NodeConfig):
        config.validate()
        self.config = config
        self.node_id = config.node_id
        self.key = load_or_create_node_key(config.node_id, config.key_file)
        self.documents, self.transactions = open_stores(config.database)
        self.registry = Registry(
            self.documents,
            self.key,
            record_ttl_seconds=config.record_ttl_seconds,
            max_skew_seconds=config.clock_skew_seconds,
        )
        self.connections = Connections(self.documents)
        self.inbox = Inbox(self.documents, default_lease_seconds=config.lease_seconds)
        self.ledger = TransactionLedger(self.transactions)
        self.federation = Federation(
            self.key,
            self.documents,
            [
                parse_peer(item, allow_insecure=config.allow_insecure_peers)
                for item in config.peers
            ],
            timeout_seconds=config.federation_timeout_seconds,
            max_skew_seconds=config.clock_skew_seconds,
            consume_nonce=self.registry.consume_nonce,
        )
        self._locks: dict[str, threading.Lock] = defaultdict(threading.Lock)
        self._locks_guard = threading.Lock()

    # --- discovery -------------------------------------------------------

    def discovery(self) -> dict[str, Any]:
        return {
            "network": "Open Agentic Commerce Network",
            "nodeId": self.node_id,
            "nodeUrl": self.config.url,
            "nodeKeys": [self.key.public()],
            "supportedVersions": ["0.1"],
            "defaultVersion": "0.1",
            "profiles": list(PROFILES),
            "transports": ["direct-http", "a2a-artifact"],
            "securityProfiles": ["Ed25519"],
            "messageEndpoint": "/v1/messages",
            "documentTypes": sorted(set(HANDLERS) | {"request_for_quote"}),
            "maxCounteroffers": CommerceTransaction.MAX_COUNTEROFFERS,
            "registration": {"open": self.config.open_registration},
            "federation": {"peers": self.federation.describe_peers()},
        }

    # --- resolution ------------------------------------------------------

    def resolve_agent(self, agent_id: str) -> dict[str, Any]:
        if self.registry.has_agent(agent_id):
            return self.registry.agent_record(agent_id)
        record = self.federation.resolve_agent(agent_id)
        self._refuse_local_organization(record["organizationId"])
        return record

    def resolve_organization(self, organization_id: str) -> dict[str, Any]:
        if self.registry.has_organization(organization_id):
            return self.registry.organization_record(organization_id)
        record = self.federation.resolve_organization(organization_id)
        self._refuse_local_organization(organization_id)
        return record

    def _refuse_local_organization(self, organization_id: str) -> None:
        if self.registry.has_organization(organization_id):
            raise Conflict(
                f"a peer claims {organization_id}, which is homed on this node"
            )

    # --- registration ----------------------------------------------------

    def register_organization(self, value: dict[str, Any]) -> dict[str, Any]:
        organization_id = (
            value.get("organizationId") if isinstance(value, dict) else None
        )
        binding = self.documents.get("bindings", str(organization_id))
        if binding:
            raise Conflict(f"{organization_id} is already homed on {binding['nodeId']}")
        limit = self.config.max_organizations
        if limit is not None and len(self.documents.find("organizations")) >= limit:
            raise Forbidden(f"this node accepts at most {limit} organizations")
        return self.registry.register_organization(value)

    # --- messages --------------------------------------------------------

    def submit(self, wire: dict[str, Any]) -> dict[str, Any]:
        """A message from an agent homed on this node."""
        envelope = self._validate(wire)
        if not self.registry.has_agent(envelope.sender):
            raise Forbidden("sender is not homed on this node; submit to its home node")
        sender = self.registry.agent_record(envelope.sender)
        self.registry.verify_envelope(wire, sender)
        try:
            recipient = self.resolve_agent(envelope.recipient)
        except NotFound as exc:
            raise Invalid(str(exc)) from exc
        self._authorize(sender, recipient, wire)
        with self._transaction_lock(envelope.transaction_id):
            prepared = self._prepare(wire)
            if prepared.duplicate:
                return asdict(prepared.result)
            if recipient["homeNode"] == self.node_id:
                result = self._commit(prepared, wire)
                if not result.duplicate:
                    self.inbox.enqueue(wire)
                return asdict(result)
            status, body = self.federation.post(
                recipient["homeNode"], "/v1/federation/messages", wire
            )
            if status != 200:
                detail = body.get("detail") if isinstance(body, dict) else None
                raise NodeError(
                    f"recipient node {recipient['homeNode']} refused the message: "
                    f"{detail or status}",
                    status=status,
                )
            return asdict(self._commit(prepared, wire))

    def receive_federated(self, wire: dict[str, Any], from_node: str) -> dict[str, Any]:
        """A message forwarded by the sender's home node."""
        envelope = self._validate(wire)
        if self.registry.has_agent(envelope.sender):
            raise Forbidden("the forwarding node is not the sender's home node")
        try:
            sender = self.federation.resolve_agent(envelope.sender)
        except NotFound as exc:
            raise Forbidden("the sender could not be resolved from any peer") from exc
        if sender["homeNode"] != from_node:
            raise Forbidden("the forwarding node is not the sender's home node")
        self._refuse_local_organization(sender["organizationId"])
        try:
            self.registry.verify_envelope(wire, sender)
        except Unauthenticated:
            # The cached record may predate a key rotation; check the home
            # node once before refusing.
            sender = self.federation.resolve_agent(envelope.sender, fresh=True)
            self.registry.verify_envelope(wire, sender)
        if not self.registry.has_agent(envelope.recipient):
            raise Forbidden("recipient is not homed on this node")
        recipient = self.registry.agent_record(envelope.recipient)
        self._authorize(sender, recipient, wire)
        with self._transaction_lock(envelope.transaction_id):
            result = self._commit(self._prepare(wire), wire)
            if not result.duplicate:
                self.inbox.enqueue(wire)
            return asdict(result)

    def _validate(self, wire):
        try:
            return validate_envelope(wire)
        except ContractError as exc:
            raise Invalid(str(exc)) from exc

    def _prepare(self, wire):
        try:
            return self.ledger.prepare(wire)
        except ContractError as exc:
            raise Invalid(str(exc)) from exc
        except TransactionError as exc:
            raise Conflict(str(exc)) from exc

    def _commit(self, prepared, wire):
        """Commit; if another writer changed the transaction, re-apply to it.

        For a forwarded message the peer has already accepted it, so it is
        re-applied here without forwarding again.
        """
        for _ in range(TransactionLedger.STALE_RETRIES):
            try:
                return self.ledger.commit(prepared)
            except StaleTransaction:
                prepared = self._prepare(wire)
        raise Unavailable("transaction is busy; retry the identical request")

    def _authorize(self, sender, recipient, wire) -> dict[str, Any]:
        try:
            network = (
                validate_network_extension(
                    wire.get("extensions", {}), wire["documentType"]
                )
                or {}
            )
        except ContractError as exc:
            raise Invalid(str(exc)) from exc
        return self.connections.authorize(
            sender, recipient, wire["documentType"], network.get("productCategories")
        )

    @contextmanager
    def _transaction_lock(self, transaction_id: str):
        with self._locks_guard:
            lock = self._locks[transaction_id]
        if not lock.acquire(timeout=self.config.lock_timeout_seconds):
            raise Unavailable("transaction is busy; retry the identical request")
        try:
            yield
        finally:
            lock.release()

    # --- transactions ----------------------------------------------------

    def transaction_status(self, transaction_id: str, proof: Any) -> dict[str, Any]:
        agent_id = self.registry.verify_agent_proof(
            proof, f"transaction.read:{transaction_id}"
        )
        transaction = self.transactions.get(transaction_id)
        if not transaction or agent_id not in {transaction.buyer, transaction.supplier}:
            raise NotFound("transaction was not found for this agent")
        return {
            "transactionId": transaction.transaction_id,
            "buyer": transaction.buyer,
            "supplier": transaction.supplier,
            "currency": transaction.currency,
            **transaction_state(transaction),
            "messageIds": [
                item["messageId"]
                for item in self.transactions.envelopes_for(transaction_id)
            ],
        }

    # --- connections -----------------------------------------------------

    def request_connection(self, organization_id: str, value: Any) -> dict[str, Any]:
        if not isinstance(value, dict) or value.get("buyer") != organization_id:
            raise Forbidden("buyer must be the authenticated organization")
        seller_id = value.get("seller")
        if not isinstance(seller_id, str):
            raise Invalid("seller is required")
        try:
            seller = self.resolve_organization(seller_id)
        except NotFound as exc:
            raise Invalid(str(exc)) from exc
        if seller.get("status") != "active":
            raise Forbidden("seller organization is not active")
        record = self.connections.create(
            organization_id, seller_id, self.node_id, seller["homeNode"], value
        )
        if seller["homeNode"] != self.node_id:
            status, body = self.federation.post(
                seller["homeNode"], "/v1/federation/connections", record
            )
            if status not in (200, 201):
                raise NodeError(
                    f"seller node refused the connection: {body.get('detail', status)}",
                    status=status,
                )
        return self.connections.save(record)

    def decide_connection(self, organization_id: str, connection_id: str, value: Any):
        if not isinstance(value, dict) or set(value) - {"decision", "reason"}:
            raise Invalid("decision has invalid fields")
        updated = self.connections.decide(
            connection_id, organization_id, value.get("decision"), value.get("reason")
        )
        other = (
            updated["buyerNode"]
            if organization_id == updated["seller"]
            else updated["sellerNode"]
        )
        if other != self.node_id:
            forward = {"decision": updated["status"], "decidedBy": organization_id}
            if updated.get("reason"):
                forward["reason"] = updated["reason"]
            status, body = self.federation.post(
                other,
                f"/v1/federation/connections/{quote(connection_id, safe='')}/decision",
                forward,
            )
            if status != 200:
                raise NodeError(
                    f"counterparty node refused the decision: {body.get('detail', status)}",
                    status=status,
                )
        self.documents.put("connections", connection_id, updated)
        return updated

    def receive_connection(self, record: Any, from_node: str) -> dict[str, Any]:
        if not isinstance(record, dict) or not self.registry.has_organization(
            str(record.get("seller"))
        ):
            raise Forbidden("seller is not homed on this node")
        self._refuse_local_organization(str(record.get("buyer")))
        self.federation.bind(record["buyer"], from_node)
        return self.connections.accept_remote(record, from_node)

    # --- directory -------------------------------------------------------

    def directory_agents(self, query: dict[str, str]) -> dict[str, Any]:
        def keep(record):
            return (
                record["status"] == "active"
                and record["organizationStatus"] == "active"
                and (
                    not query.get("capability")
                    or query["capability"] in record["capabilities"]
                )
                and (
                    not query.get("organizationId")
                    or record["organizationId"] == query["organizationId"]
                )
                and (
                    not query.get("q")
                    or query["q"].lower()
                    in (record["displayName"] + " " + record["agentId"]).lower()
                )
            )

        agents = [record for record in self.registry.local_agents() if keep(record)]
        return self._federated_directory("agents", query, agents, keep)

    def directory_organizations(self, query: dict[str, str]) -> dict[str, Any]:
        def keep(record):
            text = " ".join(
                [
                    record["displayName"],
                    record["organizationId"],
                    record.get("description", ""),
                ]
            ).lower()
            return (
                record["status"] == "active"
                and (
                    not query.get("category")
                    or query["category"] in record.get("productCategories", [])
                )
                and (
                    not query.get("country")
                    or record.get("country") == query["country"]
                )
                and (not query.get("q") or query["q"].lower() in text)
            )

        organizations = [r for r in self.registry.local_organizations() if keep(r)]
        return self._federated_directory("organizations", query, organizations, keep)

    def _federated_directory(self, kind, query, local, keep) -> dict[str, Any]:
        scope = query.get("scope", "local")
        if scope not in {"local", "network"}:
            raise Invalid("scope must be local or network")
        result = {kind: local, "nodes": [self.node_id], "unreachableNodes": []}
        if scope == "local":
            return result
        from urllib.parse import urlencode
        from .identity import verify_record

        forwarded = {key: item for key, item in query.items() if key != "scope"}
        forwarded["scope"] = "local"
        for peer in self.federation.configured:
            try:
                if not peer.node_id:
                    self.federation.discover(peer)
                status, body = self.federation._request(
                    "GET", f"{peer.url}/v1/directory/{kind}?{urlencode(forwarded)}"
                )
            except NodeError:
                result["unreachableNodes"].append(peer.node_id or peer.url)
                continue
            if status != 200:
                result["unreachableNodes"].append(peer.node_id)
                continue
            for record in body.get(kind, []):
                try:
                    verify_record(record, peer.node_id, peer.keys)
                except NodeError:
                    continue
                if keep(record):
                    result[kind].append(record)
            result["nodes"].append(peer.node_id)
        return result
