"""The reference node and federation, attacked as well as exercised.

The live harness proves the happy path and the obvious refusals. These tests
cover what a hostile or broken peer could try, and what has to survive a
crash or an outage.
"""

from datetime import UTC, datetime, timedelta
import json
from pathlib import Path
import socket
import tempfile
import threading
import time
import unittest
from urllib.parse import quote

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from acn_standard.capabilities import BUYER_CAPABILITIES, SUPPLIER_CAPABILITIES
from acn_standard.harness import (
    Http,
    Participant,
    run_node_conformance,
    transaction_chain,
)
from acn_standard.node import Node, NodeConfig
from acn_standard.node.errors import Unauthenticated
from acn_standard.node.http import serve
from acn_standard.node.identity import (
    NODE_PROOF_HEADER,
    NodeKey,
    b64url,
    node_proof_header,
    verify_record,
)
from acn_standard.sdk import generate_ed25519_keypair

ADMIN = "conformance-admin-token"


def free_port() -> int:
    with socket.socket() as handle:
        handle.bind(("127.0.0.1", 0))
        return handle.getsockname()[1]


class Cluster:
    """Nodes on localhost, every node a peer of every other."""

    def __init__(self, names, databases=None, **overrides):
        self.ports = {name: free_port() for name in names}
        self.databases = databases or {}
        self.overrides = overrides
        self.nodes, self.servers = {}, {}
        for name in names:
            self.start(name)

    def config(self, name):
        port = self.ports[name]
        return NodeConfig(
            node_id=f"node:{name}",
            url=f"http://127.0.0.1:{port}",
            port=port,
            key_file=self.databases.get(name, "") and self.databases[name] + ".key",
            database=self.databases.get(name),
            admin_token=ADMIN,
            peers=[
                f"http://127.0.0.1:{other}"
                for peer, other in self.ports.items()
                if peer != name
            ],
            **self.overrides,
        )

    def start(self, name):
        node = Node(self.config(name))
        server = serve(node)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.nodes[name], self.servers[name] = node, server
        return node

    def stop(self, name):
        self.servers[name].shutdown()
        self.servers[name].server_close()

    def url(self, name):
        return f"http://127.0.0.1:{self.ports[name]}"

    def close(self):
        for name in list(self.servers):
            try:
                self.stop(name)
            except Exception:
                pass


def enroll(cluster, name, role, capabilities, suffix="t"):
    node = cluster.nodes[name]
    organization = f"org:{role}-{suffix}"
    agent = f"agent:{role}-{suffix}:{role}"
    token = node.register_organization(
        {"organizationId": organization, "displayName": role}
    )["organizationToken"]
    node.registry.register_agent(
        organization,
        {
            "agentId": agent,
            "organizationId": organization,
            "displayName": role,
            "capabilities": list(capabilities),
        },
    )
    private, public = generate_ed25519_keypair()
    key_id = f"key:{role}-{suffix}:1"
    now = datetime.now(UTC)
    node.registry.add_credential(
        organization,
        agent,
        {
            "keyId": key_id,
            "algorithm": "Ed25519",
            "publicKey": b64url(public),
            "notBefore": (now - timedelta(minutes=1)).isoformat(),
            "expiresAt": (now + timedelta(days=1)).isoformat(),
        },
    )
    return Participant(
        Http(cluster.url(name)),
        organization,
        agent,
        key_id,
        Ed25519PrivateKey.from_private_bytes(private),
        token,
    )


def connect(buyer, supplier):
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
    assert status == 201, body
    status, _, body = supplier.http.call(
        "POST",
        f"/v1/connections/{quote(body['connectionId'], safe='')}/decision",
        {"decision": "accepted"},
        token=supplier.token,
    )
    assert status == 200, body


def post_as_node(cluster, target, key, path, value):
    """POST to `target` carrying a node proof made with `key`."""
    body = json.dumps(value, separators=(",", ":")).encode()
    header = node_proof_header(key, "POST", path, body)
    return (
        Http(cluster.url(target)).call(
            "POST", path, headers={NODE_PROOF_HEADER: header}, raw=body
        ),
        header,
    )


class TwoNodeTests(unittest.TestCase):
    def setUp(self):
        self.cluster = Cluster(["alpha", "beta"])
        self.addCleanup(self.cluster.close)
        self.buyer = enroll(self.cluster, "alpha", "buyer", BUYER_CAPABILITIES)
        self.supplier = enroll(self.cluster, "beta", "supplier", SUPPLIER_CAPABILITIES)

    def test_live_harness_passes_across_two_nodes(self):
        report = run_node_conformance(
            self.cluster.url("alpha"), ADMIN, self.cluster.url("beta"), ADMIN
        )
        failures = [check.__dict__ for check in report.checks if not check.passed]
        self.assertTrue(report.conformant, failures)

    def test_an_unconfigured_node_cannot_use_the_federation_endpoints(self):
        rogue = NodeKey("node:rogue", "key:node:rogue", Ed25519PrivateKey.generate())
        (status, _, body), _ = post_as_node(
            self.cluster, "beta", rogue, "/v1/federation/messages", {}
        )
        self.assertEqual(status, 401, body)

    def test_a_node_proof_cannot_be_replayed(self):
        alpha = self.cluster.nodes["alpha"].key
        record = {"decision": "accepted", "decidedBy": "org:nobody"}
        path = "/v1/federation/connections/connection%3Anone/decision"
        (first, _, _), header = post_as_node(self.cluster, "beta", alpha, path, record)
        self.assertEqual(first, 404)  # authenticated, then: no such connection
        status, _, body = Http(self.cluster.url("beta")).call(
            "POST",
            path,
            headers={NODE_PROOF_HEADER: header},
            raw=json.dumps(record, separators=(",", ":")).encode(),
        )
        self.assertEqual(status, 401, body)
        self.assertIn("nonce", body["detail"])

    def test_a_node_proof_is_bound_to_its_body(self):
        alpha = self.cluster.nodes["alpha"].key
        path = "/v1/federation/messages"
        header = node_proof_header(alpha, "POST", path, b"{}")
        status, _, _ = Http(self.cluster.url("beta")).call(
            "POST", path, {"tampered": True}, headers={NODE_PROOF_HEADER: header}
        )
        self.assertEqual(status, 401)

    def test_a_peer_cannot_forward_a_message_for_an_agent_homed_elsewhere(self):
        connect(self.buyer, self.supplier)
        # beta forwards a supplier->buyer quotation-shaped message to alpha,
        # which is fine; but here beta pretends the *buyer* (homed on alpha)
        # sent something to the supplier — alpha must refuse it.
        local = enroll(self.cluster, "beta", "other", SUPPLIER_CAPABILITIES, "x")
        rfq = transaction_chain("spoof0001", self.buyer.agent_id, local.agent_id)[0]
        (status, _, body), _ = post_as_node(
            self.cluster,
            "alpha",
            self.cluster.nodes["beta"].key,
            "/v1/federation/messages",
            self.buyer.sign(rfq),
        )
        self.assertEqual(status, 403, body)

    def test_a_peer_cannot_claim_an_organization_homed_here(self):
        beta = self.cluster.nodes["beta"]
        beta.registry.register_organization(
            {"organizationId": self.buyer.organization_id, "displayName": "impostor"}
        )
        beta.registry.register_agent(
            self.buyer.organization_id,
            {
                "agentId": "agent:impostor:sales",
                "organizationId": self.buyer.organization_id,
                "displayName": "impostor",
                "capabilities": ["procurement.quotation"],
            },
        )
        # beta (misbehaving) now claims alpha's buyer organization. alpha
        # refuses to accept beta's record for it...
        with self.assertRaises(Exception) as caught:
            self.cluster.nodes["alpha"].resolve_agent("agent:impostor:sales")
        self.assertEqual(getattr(caught.exception, "status", None), 409)
        # ...and beta, believing the organization local, refuses alpha's
        # connection request for it rather than silently accepting it.
        status, _, _ = self.buyer.http.call(
            "POST",
            "/v1/connections",
            {
                "buyer": self.buyer.organization_id,
                "seller": self.supplier.organization_id,
                "capabilities": ["procurement.rfq"],
            },
            token=self.buyer.token,
        )
        self.assertEqual(status, 409)

    def test_an_organization_is_bound_to_its_first_proven_home(self):
        alpha = self.cluster.nodes["alpha"]
        alpha.resolve_organization(self.supplier.organization_id)
        with self.assertRaises(Exception) as caught:
            alpha.federation.bind(self.supplier.organization_id, "node:gamma")
        self.assertEqual(getattr(caught.exception, "status", None), 409)
        status, _, _ = Http(self.cluster.url("alpha")).call(
            "POST",
            "/v1/registry/organizations",
            {"organizationId": self.supplier.organization_id, "displayName": "copy"},
            token=ADMIN,
        )
        self.assertEqual(status, 409)

    def test_a_tampered_record_is_rejected(self):
        beta = self.cluster.nodes["beta"]
        record = beta.registry.agent_record(self.supplier.agent_id)
        keys = {beta.key.key_id: beta.key.public_bytes}
        verify_record(record, "node:beta", keys)
        record["capabilities"] = record["capabilities"] + ["payments.settlement"]
        with self.assertRaises(Unauthenticated):
            verify_record(record, "node:beta", keys)
        with self.assertRaises(Unauthenticated):
            verify_record(
                beta.registry.agent_record(self.supplier.agent_id), "node:alpha", keys
            )

    def test_a_forwarded_connection_must_come_from_the_buyers_home(self):
        record = {
            "connectionId": "connection:forged",
            "buyer": self.buyer.organization_id,
            "seller": self.supplier.organization_id,
            "buyerNode": "node:alpha",
            "sellerNode": "node:beta",
            "capabilities": ["procurement.rfq"],
            "productCategories": [],
            "status": "pending",
            "createdAt": "2026-01-01T00:00:00Z",
            "expiresAt": "2099-01-01T00:00:00Z",
        }
        rogue_alpha = NodeKey(
            "node:alpha", "key:node:alpha", Ed25519PrivateKey.generate()
        )
        (status, _, _), _ = post_as_node(
            self.cluster, "beta", rogue_alpha, "/v1/federation/connections", record
        )
        self.assertEqual(status, 401)  # right nodeId, wrong key

    def test_peer_outage_commits_nothing_and_a_retry_applies_exactly_once(self):
        # beta must keep its registry across the restart, so it uses SQLite.
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.cluster.close()
        self.cluster = Cluster(
            ["alpha", "beta"], {"beta": str(Path(directory.name) / "beta.db")}
        )
        self.addCleanup(self.cluster.close)
        self.buyer = enroll(self.cluster, "alpha", "buyer", BUYER_CAPABILITIES)
        self.supplier = enroll(self.cluster, "beta", "supplier", SUPPLIER_CAPABILITIES)
        connect(self.buyer, self.supplier)
        rfq = self.buyer.sign(
            transaction_chain(
                "outage0001", self.buyer.agent_id, self.supplier.agent_id
            )[0]
        )
        alpha = self.cluster.nodes["alpha"]
        self.cluster.stop("beta")
        status, _, body = self.buyer.http.call("POST", "/v1/messages", rfq)
        self.assertEqual(status, 503, body)
        self.assertIsNone(alpha.transactions.get(rfq["transactionId"]))
        self.cluster.start("beta")
        status, _, body = self.buyer.http.call("POST", "/v1/messages", rfq)
        self.assertEqual((status, body.get("duplicate")), (200, False), body)
        status, _, body = self.buyer.http.call("POST", "/v1/messages", rfq)
        self.assertEqual((status, body.get("duplicate")), (200, True), body)
        self.assertEqual(
            len(
                self.cluster.nodes["beta"].transactions.envelopes_for(
                    rfq["transactionId"]
                )
            ),
            1,
        )

    def test_a_rotated_key_is_honoured_across_nodes(self):
        connect(self.buyer, self.supplier)
        chain = transaction_chain(
            "rotate0001", self.buyer.agent_id, self.supplier.agent_id
        )
        status, _, _ = self.buyer.http.call(
            "POST", "/v1/messages", self.buyer.sign(chain[0])
        )
        self.assertEqual(status, 200)  # beta has now cached the buyer's record
        private, public = generate_ed25519_keypair()
        now = datetime.now(UTC)
        status, _, body = self.buyer.http.call(
            "POST",
            f"/v1/registry/agents/{quote(self.buyer.agent_id, safe='')}/credentials",
            {
                "keyId": "key:buyer-t:2",
                "algorithm": "Ed25519",
                "publicKey": b64url(public),
                "notBefore": (now - timedelta(minutes=1)).isoformat(),
                "expiresAt": (now + timedelta(days=1)).isoformat(),
            },
            token=self.buyer.token,
        )
        self.assertEqual(status, 201, body)
        self.buyer.key_id = "key:buyer-t:2"
        self.buyer.private_key = Ed25519PrivateKey.from_private_bytes(private)
        status, _, body = self.supplier.http.call(
            "POST", "/v1/messages", self.supplier.sign(chain[1])
        )
        self.assertEqual(status, 200, body)
        status, _, body = self.buyer.http.call(
            "POST", "/v1/messages", self.buyer.sign(chain[2])
        )
        self.assertEqual((status, body.get("status")), (200, "quote_accepted"), body)

    def test_a_suspended_organization_cannot_send(self):
        connect(self.buyer, self.supplier)
        status, _, _ = Http(self.cluster.url("alpha")).call(
            "POST",
            f"/v1/registry/organizations/{quote(self.buyer.organization_id, safe='')}/status",
            {"status": "suspended"},
            token=ADMIN,
        )
        self.assertEqual(status, 200)
        rfq = transaction_chain(
            "suspend0001", self.buyer.agent_id, self.supplier.agent_id
        )[0]
        status, _, _ = self.buyer.http.call(
            "POST", "/v1/messages", self.buyer.sign(rfq)
        )
        self.assertEqual(status, 401)

    def test_network_directory_reports_an_unreachable_peer(self):
        self.cluster.stop("beta")
        status, _, body = Http(self.cluster.url("alpha")).call(
            "GET", "/v1/directory/agents?scope=network"
        )
        self.assertEqual(status, 200)
        self.assertEqual(len(body["unreachableNodes"]), 1)
        self.assertIn(self.buyer.agent_id, [item["agentId"] for item in body["agents"]])

    def test_only_the_seller_accepts_and_decisions_reach_both_nodes(self):
        status, _, body = self.buyer.http.call(
            "POST",
            "/v1/connections",
            {
                "buyer": self.buyer.organization_id,
                "seller": self.supplier.organization_id,
                "capabilities": ["procurement.rfq"],
            },
            token=self.buyer.token,
        )
        connection = quote(body["connectionId"], safe="")
        status, _, _ = self.buyer.http.call(
            "POST",
            f"/v1/connections/{connection}/decision",
            {"decision": "accepted"},
            token=self.buyer.token,
        )
        self.assertEqual(status, 409)
        status, _, body = self.buyer.http.call(
            "POST",
            f"/v1/connections/{connection}/decision",
            {"decision": "revoked", "reason": "changed supplier"},
            token=self.buyer.token,
        )
        self.assertEqual((status, body["status"]), (200, "revoked"))
        on_beta = self.cluster.nodes["beta"].connections.get(body["connectionId"])
        self.assertEqual(on_beta["status"], "revoked")


class InboxAndProofTests(unittest.TestCase):
    def setUp(self):
        self.cluster = Cluster(["solo"], lease_seconds=1)
        self.addCleanup(self.cluster.close)
        self.buyer = enroll(self.cluster, "solo", "buyer", BUYER_CAPABILITIES)
        self.supplier = enroll(self.cluster, "solo", "supplier", SUPPLIER_CAPABILITIES)
        connect(self.buyer, self.supplier)
        rfq = transaction_chain(
            "inbox00001", self.buyer.agent_id, self.supplier.agent_id
        )[0]
        status, _, body = self.buyer.http.call(
            "POST", "/v1/messages", self.buyer.sign(rfq)
        )
        assert status == 200, body

    def claim(self):
        return self.supplier.http.call(
            "POST",
            "/v1/delivery/claims",
            {"proof": self.supplier.proof("delivery.claim")},
        )

    def test_an_expired_lease_is_offered_again(self):
        _, _, first = self.claim()
        self.assertEqual(len(first["deliveries"]), 1)
        _, _, empty = self.claim()
        self.assertEqual(empty["deliveries"], [])
        time.sleep(1.2)
        _, _, again = self.claim()
        self.assertEqual(again["deliveries"][0]["attempt"], 2)
        stale = first["deliveries"][0]
        status, _, _ = self.supplier.http.call(
            "POST",
            f"/v1/delivery/{stale['deliveryId']}/ack",
            {
                "proof": self.supplier.proof(
                    f"delivery.ack:{stale['deliveryId']}:{stale['leaseId']}"
                ),
                "leaseId": stale["leaseId"],
            },
        )
        self.assertEqual(status, 409)  # the old lease no longer holds it

    def test_a_rejected_delivery_returns_to_the_queue(self):
        _, _, body = self.claim()
        item = body["deliveries"][0]
        status, _, _ = self.supplier.http.call(
            "POST",
            f"/v1/delivery/{item['deliveryId']}/reject",
            {
                "proof": self.supplier.proof(
                    f"delivery.reject:{item['deliveryId']}:{item['leaseId']}"
                ),
                "leaseId": item["leaseId"],
                "reason": "ERP offline",
            },
        )
        self.assertEqual(status, 200)
        _, _, again = self.claim()
        self.assertEqual(again["deliveries"][0]["deliveryId"], item["deliveryId"])

    def test_an_agent_proof_cannot_be_replayed_or_used_by_another_agent(self):
        proof = self.supplier.proof("delivery.claim")
        status, _, _ = self.supplier.http.call(
            "POST", "/v1/delivery/claims", {"proof": proof}
        )
        self.assertEqual(status, 200)
        status, _, _ = self.supplier.http.call(
            "POST", "/v1/delivery/claims", {"proof": proof}
        )
        self.assertEqual(status, 401)
        borrowed = self.buyer.proof("delivery.claim")
        borrowed["agentId"] = self.supplier.agent_id
        status, _, _ = self.supplier.http.call(
            "POST", "/v1/delivery/claims", {"proof": borrowed}
        )
        self.assertEqual(status, 401)

    def test_only_participants_read_a_transaction(self):
        outsider = enroll(self.cluster, "solo", "outsider", BUYER_CAPABILITIES, "o")
        status, _, _ = outsider.http.call(
            "POST",
            "/v1/transactions/txn_inbox00001/status",
            {"proof": outsider.proof("transaction.read:txn_inbox00001")},
        )
        self.assertEqual(status, 404)

    def test_registration_requires_the_admin_token(self):
        status, _, _ = Http(self.cluster.url("solo")).call(
            "POST",
            "/v1/registry/organizations",
            {"organizationId": "org:walk-in", "displayName": "walk in"},
            token="wrong-token-entirely",
        )
        self.assertEqual(status, 401)


class PersistenceTests(unittest.TestCase):
    def test_a_sqlite_node_survives_a_restart_and_passes_the_harness(self):
        with tempfile.TemporaryDirectory() as directory:
            databases = {
                "north": str(Path(directory) / "north.db"),
                "south": str(Path(directory) / "south.db"),
            }
            cluster = Cluster(["north", "south"], databases)
            try:
                report = run_node_conformance(
                    cluster.url("north"), ADMIN, cluster.url("south"), ADMIN
                )
                self.assertTrue(
                    report.conformant,
                    [c.__dict__ for c in report.checks if not c.passed],
                )
                key_before = cluster.nodes["north"].key.public_bytes
                organizations = len(
                    cluster.nodes["north"].registry.local_organizations()
                )
                cluster.stop("north")
                cluster.start("north")
                north = cluster.nodes["north"]
                self.assertEqual(north.key.public_bytes, key_before)
                self.assertEqual(
                    len(north.registry.local_organizations()), organizations
                )
                report = run_node_conformance(
                    cluster.url("north"), ADMIN, cluster.url("south"), ADMIN
                )
                self.assertTrue(
                    report.conformant,
                    [c.__dict__ for c in report.checks if not c.passed],
                )
            finally:
                cluster.close()


class ConfigTests(unittest.TestCase):
    def test_environment_configuration(self):
        config = NodeConfig.from_environment(
            {
                "ACN_NODE_ID": "node:accra-1",
                "ACN_NODE_PORT": "9000",
                "ACN_NODE_ADMIN_TOKEN": "x" * 20,
                "ACN_NODE_PEERS": "https://b.example, https://c.example#" + "A" * 43,
            }
        )
        self.assertEqual(config.url, "http://127.0.0.1:9000")
        self.assertEqual(len(config.peers), 2)
        config.validate()

    def test_sandbox_settings(self):
        config = NodeConfig.from_environment(
            {
                "ACN_NODE_ID": "node:sandbox",
                "ACN_NODE_OPEN_REGISTRATION": "true",
                "ACN_NODE_MAX_ORGANIZATIONS": "1",
                "ACN_NODE_ALLOW_INSECURE_PEERS": "true",
                "ACN_NODE_PEERS": "http://lagos:8700",
                "ACN_NODE_KEY_FILE": "",
            }
        )
        node = Node(config)  # an http peer on a private network is accepted
        node.register_organization(
            {"organizationId": "org:first", "displayName": "First"}
        )
        with self.assertRaises(Exception) as caught:
            node.register_organization(
                {"organizationId": "org:second", "displayName": "2nd"}
            )
        self.assertEqual(getattr(caught.exception, "status", None), 403)

    def test_invalid_configuration_is_refused(self):
        with self.assertRaises(ValueError):
            NodeConfig(node_id="Accra", url="http://x").validate()
        with self.assertRaises(ValueError):
            NodeConfig(node_id="node:accra", url="http://x").validate()
        with self.assertRaises(ValueError):
            Node(
                NodeConfig(
                    node_id="node:accra",
                    url="http://x",
                    admin_token="y" * 20,
                    key_file=None,
                    peers=["http://remote.example"],
                )
            )


if __name__ == "__main__":
    unittest.main()
