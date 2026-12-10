"""Live node conformance: drive real nodes through the whole network path.

    acn-conformance node https://a.example --admin-token A
    acn-conformance node https://a.example --admin-token A \\
        --peer https://b.example --peer-admin-token B

The harness answers one question, the one Open ACN has to answer yes to:

    Can a node built by anyone register businesses, discover another node,
    verify identities, exchange messages and execute a valid transaction —
    without any private infrastructure?

With one URL it checks a single node end to end. With `--peer`, the buyer is
registered on the first node and the supplier on the second, so every
document crosses between independently operated nodes, and the two nodes'
views of the transaction are compared at the end.

It needs the node-administration token of each node, because registration is
node administration (see specification/registry.md). Everything else it does
uses only the public protocol. Normative text: specification/node-conformance.md.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
import json
import re
import uuid
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from .capabilities import BUYER_CAPABILITIES, SUPPLIER_CAPABILITIES
from .scenarios import load_scenarios
from .sdk import generate_ed25519_keypair
from .security import sign_agent_proof, sign_envelope

_TIMESTAMP = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})$"
)
# POST /v1/messages succeeds with 200; some nodes (ACN Cloud among them) answer
# 202, which the specification also allows.
ACCEPTED = (200, 202)
BUYER = "agent:company-a:procurement"
SUPPLIER = "agent:company-b:sales"


# --- HTTP -------------------------------------------------------------------


class Http:
    def __init__(self, base_url: str, timeout: float = 20):
        self.base = base_url.rstrip("/")
        self.timeout = timeout

    def call(self, method, path, value=None, token=None, headers=None, raw=None):
        body = (
            raw
            if raw is not None
            else (None if value is None else json.dumps(value).encode())
        )
        sent = {
            "Content-Type": "application/json",
            "ACN-Version": "0.1",
            **(headers or {}),
        }
        if token:
            sent["Authorization"] = f"Bearer {token}"
        request = Request(self.base + path, data=body, method=method, headers=sent)
        try:
            with urlopen(request, timeout=self.timeout) as response:
                return response.status, dict(response.headers), json.load(response)
        except HTTPError as exc:
            try:
                payload = json.load(exc)
            except ValueError:
                payload = {}
            return exc.code, dict(exc.headers), payload
        except URLError as exc:
            return 0, {}, {"detail": str(exc.reason)}


# --- participants -----------------------------------------------------------


@dataclass
class Participant:
    http: Http
    organization_id: str
    agent_id: str
    key_id: str
    private_key: Ed25519PrivateKey
    token: str = ""

    def proof(self, operation: str) -> dict[str, str]:
        return sign_agent_proof(
            operation,
            self.agent_id,
            self.key_id,
            self.private_key,
            timestamp=datetime.now(UTC).isoformat().replace("+00:00", "Z"),
            nonce=uuid.uuid4().hex,
        )

    def sign(self, envelope: dict) -> dict:
        return sign_envelope(envelope, self.private_key, self.key_id)


@dataclass
class Check:
    name: str
    passed: bool
    detail: str = ""


@dataclass
class Report:
    checks: list[Check] = field(default_factory=list)

    @property
    def conformant(self) -> bool:
        return bool(self.checks) and all(item.passed for item in self.checks)

    def to_dict(self) -> dict[str, Any]:
        return {
            "conformant": self.conformant,
            "specVersion": "0.1",
            "checks": [item.__dict__ for item in self.checks],
        }


class Abort(Exception):
    """A failed check that later checks depend on."""


# --- envelope preparation ---------------------------------------------------


def retime(envelope: dict, created: datetime) -> dict:
    """Move an envelope to `created`, shifting every timestamp in it equally.

    Keeps each document's internal time relationships — a quotation still
    expires 21.5 hours after it was sent — while making the chain current.
    """
    original = datetime.fromisoformat(envelope["createdAt"].replace("Z", "+00:00"))
    delta = created - original

    def shift(value):
        if isinstance(value, dict):
            return {key: shift(item) for key, item in value.items()}
        if isinstance(value, list):
            return [shift(item) for item in value]
        if isinstance(value, str) and _TIMESTAMP.fullmatch(value):
            moved = datetime.fromisoformat(value.replace("Z", "+00:00")) + delta
            return moved.astimezone(UTC).isoformat().replace("+00:00", "Z")
        return value

    return shift(envelope)


def transaction_chain(run: str, buyer: str, supplier: str) -> list[dict]:
    """The valid-01 scenario, re-identified for this run and made current."""
    scenario = next(
        item
        for item in load_scenarios()
        if item["id"] == "valid-01-order-to-settlement"
    )
    text = json.dumps([step["envelope"] for step in scenario["steps"]])
    ids = set(re.findall(r'"(msg_[A-Za-z0-9_-]+)"', text))
    for message_id in sorted(ids, key=len, reverse=True):
        text = text.replace(f'"{message_id}"', f'"{message_id}_{run}"')
    text = text.replace('"txn_purchase0001"', f'"txn_{run}"')
    text = text.replace(f'"{BUYER}"', f'"{buyer}"').replace(
        f'"{SUPPLIER}"', f'"{supplier}"'
    )
    envelopes = json.loads(text)
    start = datetime.now(UTC).replace(microsecond=0) - timedelta(seconds=len(envelopes))
    chain = []
    for index, envelope in enumerate(envelopes):
        envelope = retime(envelope, start + timedelta(seconds=index))
        envelope["idempotencyKey"] = f"{envelope['idempotencyKey']}-{run}"
        chain.append(envelope)
    return chain


# --- the harness ------------------------------------------------------------


class NodeConformance:
    def __init__(
        self,
        url: str,
        admin_token: str,
        peer_url: str | None = None,
        peer_admin_token: str | None = None,
    ):
        self.a = Http(url)
        self.b = Http(peer_url) if peer_url else self.a
        self.admin_a = admin_token
        self.admin_b = peer_admin_token if peer_url else admin_token
        self.federated = bool(peer_url)
        self.run = uuid.uuid4().hex[:12]
        self.report = Report()

    def check(self, name: str, passed: bool, detail: str = "", *, fatal: bool = False):
        self.report.checks.append(Check(name, bool(passed), "" if passed else detail))
        if fatal and not passed:
            raise Abort(name)

    def execute(self) -> Report:
        try:
            self._discovery()
            buyer, supplier = self._register()
            self._resolution(buyer, supplier)
            self._directory(supplier)
            chain = transaction_chain(self.run, buyer.agent_id, supplier.agent_id)
            self._refused_without_connection(buyer, chain[0])
            self._connect(buyer, supplier)
            self._bad_signature(buyer, supplier, chain[0])
            self._transaction(buyer, supplier, chain)
            self._revocation(buyer, chain)
        except Abort:
            pass
        return self.report

    # each step -----------------------------------------------------------

    def _discovery(self):
        nodes = [("node", self.a)] + ([("peer", self.b)] if self.federated else [])
        ids = []
        for label, http in nodes:
            status, headers, body = http.call("GET", "/.well-known/acn")
            ok = status == 200 and isinstance(body, dict)
            self.check(
                f"{label}: GET /.well-known/acn answers",
                ok,
                f"status {status}",
                fatal=True,
            )
            profiles = set(body.get("profiles", []))
            needed = {
                "registry",
                "directory",
                "connections",
                "inbox",
                "transaction-execution",
            }
            if self.federated:
                needed.add("federation")
            self.check(
                f"{label}: discovery declares nodeId, nodeKeys and the network profiles",
                bool(body.get("nodeId"))
                and bool(body.get("nodeKeys"))
                and needed <= profiles,
                f"missing profiles {sorted(needed - profiles)}",
                fatal=True,
            )
            ids.append(body["nodeId"])
            status, _, body = http.call(
                "POST", "/v1/messages", {}, headers={"ACN-Version": "9.0"}
            )
            self.check(
                f"{label}: unsupported ACN-Version is refused with 426",
                status == 426 and body.get("code") == "acn.version.unsupported",
                f"status {status}",
            )
        if self.federated:
            self.check(
                "the two nodes have different nodeIds", ids[0] != ids[1], str(ids)
            )

    def _participant(self, http, admin, role, capabilities, categories):
        organization_id = f"org:conformance-{role}-{self.run}"
        agent_id = f"agent:conformance-{role}-{self.run}:{role}"
        status, _, body = http.call(
            "POST",
            "/v1/registry/organizations",
            {
                "organizationId": organization_id,
                "displayName": f"Conformance {role} {self.run}",
                "country": "GH",
                "productCategories": categories,
            },
            token=admin,
        )
        self.check(
            f"register {role} organization",
            status == 201 and body.get("organizationToken"),
            f"status {status}: {body.get('detail')}",
            fatal=True,
        )
        token = body["organizationToken"]
        status, _, body = http.call(
            "POST",
            "/v1/registry/agents",
            {
                "agentId": agent_id,
                "organizationId": organization_id,
                "displayName": f"Conformance {role} agent",
                "capabilities": list(capabilities),
            },
            token=token,
        )
        self.check(
            f"register {role} agent",
            status == 201,
            f"status {status}: {body.get('detail')}",
            fatal=True,
        )
        private_raw, public_raw = generate_ed25519_keypair()
        key_id = f"key:conformance-{role}-{self.run}:1"
        now = datetime.now(UTC)
        status, _, body = http.call(
            "POST",
            f"/v1/registry/agents/{quote(agent_id, safe='')}/credentials",
            {
                "keyId": key_id,
                "algorithm": "Ed25519",
                "publicKey": _b64(public_raw),
                "notBefore": _ts(now - timedelta(minutes=5)),
                "expiresAt": _ts(now + timedelta(days=1)),
            },
            token=token,
        )
        self.check(
            f"register {role} credential",
            status == 201,
            f"status {status}: {body.get('detail')}",
            fatal=True,
        )
        return Participant(
            http,
            organization_id,
            agent_id,
            key_id,
            Ed25519PrivateKey.from_private_bytes(private_raw),
            token,
        )

    def _register(self):
        buyer = self._participant(self.a, self.admin_a, "buyer", BUYER_CAPABILITIES, [])
        supplier = self._participant(
            self.b,
            self.admin_b,
            "supplier",
            SUPPLIER_CAPABILITIES,
            ["construction/roofing"],
        )
        return buyer, supplier

    def _resolution(self, buyer, supplier):
        for participant in (buyer, supplier):
            status, _, body = participant.http.call(
                "GET", f"/v1/registry/agents/{quote(participant.agent_id, safe='')}"
            )
            keys = [item.get("keyId") for item in body.get("credentials", [])]
            self.check(
                f"resolve {participant.agent_id} from its home node, with its key",
                status == 200 and participant.key_id in keys and "nodeProof" in body,
                f"status {status}",
                fatal=True,
            )

    def _directory(self, supplier):
        scope = "network" if self.federated else "local"
        query = urlencode({"capability": "procurement.quotation", "scope": scope})
        status, _, body = self.a.call("GET", f"/v1/directory/agents?{query}")
        found = [item["agentId"] for item in body.get("agents", [])]
        self.check(
            f"discover the supplier agent by capability from the buyer's node (scope={scope})",
            status == 200 and supplier.agent_id in found,
            f"status {status}, found {len(found)} agents",
            fatal=True,
        )
        query = urlencode({"category": "construction/roofing", "scope": scope})
        status, _, body = self.a.call("GET", f"/v1/directory/organizations?{query}")
        found = [item["organizationId"] for item in body.get("organizations", [])]
        self.check(
            "discover the supplier organization by product category",
            status == 200 and supplier.organization_id in found,
            f"status {status}",
        )

    def _refused_without_connection(self, buyer, rfq):
        status, _, body = buyer.http.call("POST", "/v1/messages", buyer.sign(rfq))
        self.check(
            "an RFQ before any partner connection is refused with 403",
            status == 403,
            f"status {status}: {body.get('detail')}",
        )

    def _connect(self, buyer, supplier):
        status, _, body = buyer.http.call(
            "POST",
            "/v1/connections",
            {
                "buyer": buyer.organization_id,
                "seller": supplier.organization_id,
                "capabilities": sorted(
                    set(BUYER_CAPABILITIES) | set(SUPPLIER_CAPABILITIES)
                ),
            },
            token=buyer.token,
        )
        self.check(
            "buyer requests a connection to the supplier",
            status == 201 and body.get("status") == "pending",
            f"status {status}: {body.get('detail')}",
            fatal=True,
        )
        connection_id = body["connectionId"]
        status, _, body = supplier.http.call(
            "POST",
            f"/v1/connections/{quote(connection_id, safe='')}/decision",
            {"decision": "accepted"},
            token=supplier.token,
        )
        self.check(
            "supplier accepts the connection on its own node",
            status == 200 and body.get("status") == "accepted",
            f"status {status}: {body.get('detail')}",
            fatal=True,
        )
        status, _, body = buyer.http.call("GET", "/v1/connections", token=buyer.token)
        mine = [
            item
            for item in body.get("connections", [])
            if item["connectionId"] == connection_id
        ]
        self.check(
            "the buyer's node sees the connection as accepted",
            bool(mine) and mine[0]["status"] == "accepted",
            "connection missing or not accepted on the buyer's node",
            fatal=True,
        )

    def _bad_signature(self, buyer, supplier, rfq):
        forged = sign_envelope(rfq, Ed25519PrivateKey.generate(), buyer.key_id)
        status, _, _ = buyer.http.call("POST", "/v1/messages", forged)
        self.check(
            "an envelope signed with the wrong key is refused with 401",
            status == 401,
            f"status {status}",
        )
        if self.federated:
            # Single-node mode skips this: there the supplier's node is the
            # buyer's node, and the probe would be a genuine submission.
            status, _, _ = supplier.http.call("POST", "/v1/messages", buyer.sign(rfq))
            self.check(
                "a node refuses a message whose sender is homed elsewhere (403)",
                status == 403,
                f"status {status}",
            )

    def _transaction(self, buyer, supplier, chain):
        by_agent = {buyer.agent_id: buyer, supplier.agent_id: supplier}
        expected = [
            step["expect"]["state"]
            for step in next(
                item
                for item in load_scenarios()
                if item["id"] == "valid-01-order-to-settlement"
            )["steps"]
        ]
        for envelope, state in zip(chain, expected):
            sender = by_agent[envelope["sender"]]
            recipient = by_agent[envelope["recipient"]]
            signed = sender.sign(envelope)
            status, headers, body = sender.http.call("POST", "/v1/messages", signed)
            self.check(
                f"{envelope['documentType']} accepted with status {state['status']}",
                status in ACCEPTED and body.get("status") == state["status"],
                f"status {status}: {body.get('detail') or body.get('status')}",
                fatal=True,
            )
            if envelope is chain[0]:
                self.check(
                    "/v1 responses carry ACN-Version",
                    {key.lower(): item for key, item in headers.items()}.get(
                        "acn-version"
                    )
                    == "0.1",
                    "header missing",
                )
                status, _, body = sender.http.call("POST", "/v1/messages", signed)
                self.check(
                    "an identical retry is acknowledged as a duplicate",
                    status in ACCEPTED and body.get("duplicate") is True,
                    f"status {status}",
                )
            self._deliver(recipient, envelope["messageId"])
        late = sender_of(chain, "quotation_acceptance")
        refused = by_agent[late["sender"]].sign(
            {
                **late,
                "messageId": late["messageId"] + "x",
                "idempotencyKey": late["idempotencyKey"] + "x",
            }
        )
        status, _, _ = by_agent[late["sender"]].http.call(
            "POST", "/v1/messages", refused
        )
        self.check(
            "a valid document sent at the wrong time is refused with 409",
            status == 409,
            f"status {status}",
        )
        views = []
        for participant in (buyer, supplier):
            transaction_id = chain[0]["transactionId"]
            status, _, body = participant.http.call(
                "POST",
                f"/v1/transactions/{quote(transaction_id, safe='')}/status",
                {"proof": participant.proof(f"transaction.read:{transaction_id}")},
            )
            self.check(
                f"{participant.agent_id} reads the transaction from its home node",
                status == 200 and body.get("status") == "settled",
                f"status {status}: {body.get('detail') or body.get('status')}",
            )
            views.append(
                {key: body.get(key) for key in list(_STATE_KEYS) + ["messageIds"]}
            )
        if self.federated:
            self.check(
                "both nodes hold identical transaction state and message history",
                views[0] == views[1],
                json.dumps(views),
            )

    def _deliver(self, recipient, message_id):
        status, _, body = recipient.http.call(
            "POST",
            "/v1/delivery/claims",
            {"proof": recipient.proof("delivery.claim"), "limit": 10},
        )
        deliveries = body.get("deliveries", []) if status == 200 else []
        match = [item for item in deliveries if item["messageId"] == message_id]
        self.check(
            f"recipient claims {message_id.split('_')[1]} from its own node's inbox",
            bool(match),
            f"status {status}, {len(deliveries)} deliveries",
            fatal=True,
        )
        for item in deliveries:
            operation = f"delivery.ack:{item['deliveryId']}:{item['leaseId']}"
            status, _, body = recipient.http.call(
                "POST",
                f"/v1/delivery/{quote(item['deliveryId'], safe='')}/ack",
                {"proof": recipient.proof(operation), "leaseId": item["leaseId"]},
            )
            if item is match[0]:
                self.check(
                    "recipient acknowledges the delivery",
                    status == 200,
                    f"status {status}",
                )

    def _revocation(self, buyer, chain):
        status, _, _ = buyer.http.call(
            "POST",
            f"/v1/registry/credentials/{quote(buyer.key_id, safe='')}/revoke",
            {},
            token=buyer.token,
        )
        self.check("buyer revokes its key", status == 200, f"status {status}")
        envelope = dict(chain[0])
        envelope.update(
            messageId=f"msg_after_revoke_{self.run}",
            transactionId=f"txn_after_revoke_{self.run}",
            idempotencyKey=f"after-revoke-{self.run}",
        )
        status, _, _ = buyer.http.call("POST", "/v1/messages", buyer.sign(envelope))
        self.check(
            "a message signed with a revoked key is refused with 401",
            status == 401,
            f"status {status}",
        )


_STATE_KEYS = (
    "status",
    "negotiationRound",
    "fulfillmentStatus",
    "paymentStatus",
    "settlementStatus",
    "disputeStatus",
    "returnStatus",
)


def sender_of(chain, document_type):
    return next(item for item in chain if item["documentType"] == document_type)


def _b64(raw: bytes) -> str:
    import base64

    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _ts(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def run_node_conformance(
    url, admin_token, peer_url=None, peer_admin_token=None
) -> Report:
    return NodeConformance(url, admin_token, peer_url, peer_admin_token).execute()
