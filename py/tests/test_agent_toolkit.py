"""The agent toolkit against a live reference node.

Two agents -- a buyer and a supplier on one node -- trade from RFQ to
settlement using only what an AI agent would send: the business fields it
decides. Everything else (references, replies, amounts, signing, inbox) is
the toolkit's job, so a full transaction here is the toolkit's contract.
"""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
import socket
import tempfile
import threading
import unittest
from urllib.parse import quote

from acn_standard.agent import AgentConfig, AgentToolkit, Journal
from acn_standard.capabilities import BUYER_CAPABILITIES, SUPPLIER_CAPABILITIES
from acn_standard.harness import Http
from acn_standard.node import Node, NodeConfig
from acn_standard.node.http import serve
from acn_standard.node.identity import b64url
from acn_standard.sdk import AcnClient, AcnClientError, generate_ed25519_keypair

ADMIN = "toolkit-admin-token-0001"


def _free_port() -> int:
    with socket.socket() as handle:
        handle.bind(("127.0.0.1", 0))
        return handle.getsockname()[1]


def _iso(moment):
    return moment.replace(microsecond=0).isoformat().replace("+00:00", "Z")


class LiveNode:
    def __init__(self):
        self.port = _free_port()
        self.node = Node(
            NodeConfig(
                node_id="node:toolkit",
                url=f"http://127.0.0.1:{self.port}",
                port=self.port,
                admin_token=ADMIN,
                key_file=None,
            )
        )
        self.server = serve(self.node)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        # AcnClient accepts plain HTTP only for localhost.
        self.url = f"http://localhost:{self.port}"

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def enroll(self, name, capabilities, **config):
        organization, agent = f"org:{name}", f"agent:{name}:desk"
        token = self.node.register_organization(
            {"organizationId": organization, "displayName": name.title()}
        )["organizationToken"]
        self.node.registry.register_agent(
            organization,
            {
                "agentId": agent,
                "organizationId": organization,
                "displayName": f"{name} desk",
                "capabilities": list(capabilities),
            },
        )
        private, public = generate_ed25519_keypair()
        now = datetime.now(UTC)
        self.node.registry.add_credential(
            organization,
            agent,
            {
                "keyId": f"key:{name}:1",
                "algorithm": "Ed25519",
                "publicKey": b64url(public),
                "notBefore": (now - timedelta(minutes=1)).isoformat(),
                "expiresAt": (now + timedelta(days=1)).isoformat(),
            },
        )
        cfg = AgentConfig(
            node_url=self.url,
            agent_id=agent,
            key_id=f"key:{name}:1",
            private_key=private,
            **config,
        )
        return organization, token, cfg

    def connect(self, buyer, supplier):
        http = Http(self.url)
        status, _, body = http.call(
            "POST",
            "/v1/connections",
            {
                "buyer": buyer[0],
                "seller": supplier[0],
                "capabilities": sorted(
                    set(BUYER_CAPABILITIES) | set(SUPPLIER_CAPABILITIES)
                ),
            },
            token=buyer[1],
        )
        assert status == 201, body
        status, _, body = http.call(
            "POST",
            f"/v1/connections/{quote(body['connectionId'], safe='')}/decision",
            {"decision": "accepted"},
            token=supplier[1],
        )
        assert status == 200, body


class FlakyClient(AcnClient):
    """Fails the first submission as a timeout would, after it was sent."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, retry_attempts=0, **kwargs)
        self.failed, self.sent = False, []

    def submit(self, envelope):
        self.sent.append(envelope["messageId"])
        if not self.failed:
            self.failed = True
            raise AcnClientError(
                0, "acn.transport.unavailable", "timeout", retryable=True
            )
        return super().submit(envelope)


class ToolkitTrade(unittest.TestCase):
    def setUp(self):
        self.live = LiveNode()
        self.addCleanup(self.live.close)
        buyer = self.live.enroll(
            "buyer", BUYER_CAPABILITIES, max_order_total=Decimal("100000")
        )
        supplier = self.live.enroll("supplier", SUPPLIER_CAPABILITIES)
        self.live.connect(buyer, supplier)
        self.buyer = AgentToolkit(buyer[2])
        self.supplier = AgentToolkit(supplier[2])
        self.addCleanup(self.buyer.close)
        self.addCleanup(self.supplier.close)
        self.supplier_id = supplier[2].agent_id

    def ok(self, result):
        self.assertTrue(result.get("ok"), result)
        return result

    def open_rfq(self):
        sent = self.ok(
            self.buyer.request_quote(
                self.supplier_id,
                [
                    {
                        "description": "Rice, 25 kg bag",
                        "sku": "RICE-25",
                        "quantity": 100,
                        "unit": "bag",
                    }
                ],
                currency="GHS",
                delivery_location="Accra, GH",
            )
        )
        return sent["transactionId"]

    def test_rfq_to_settlement_with_business_fields_only(self):
        txn = self.open_rfq()
        inbox = self.ok(self.supplier.check_inbox())
        self.assertEqual(
            [m["documentType"] for m in inbox["messages"]], ["request_for_quote"]
        )
        self.assertEqual(
            [a["documentType"] for a in inbox["transactions"][0]["yourMove"]],
            ["quotation"],
        )
        line = {"rfqLineId": "line-1", "quantity": 100, "unit": "bag", "unitPrice": 520}
        quote_sent = self.ok(
            self.supplier.send(
                txn,
                "quotation",
                {
                    "validUntil": _iso(datetime.now(UTC) + timedelta(days=1)),
                    "lines": [line],
                },
            )
        )
        self.assertEqual(quote_sent["document"]["total"], "52000.00")  # computed

        self.ok(self.buyer.check_inbox())
        self.ok(self.buyer.send(txn, "quotation_acceptance"))
        self.ok(
            self.buyer.send(
                txn,
                "approval_evidence",
                {"policyId": "po-under-100k", "decision": "approved"},
            )
        )
        order = self.ok(
            self.buyer.send(
                txn,
                "purchase_order",
                {"deliveryLocation": "Accra, GH", "lines": [line]},
            )
        )
        self.assertEqual(order["waitingFor"], ["order_acknowledgement"])

        self.ok(self.supplier.check_inbox())
        self.ok(self.supplier.send(txn, "order_acknowledgement", {"accepted": True}))
        self.ok(
            self.supplier.send(
                txn,
                "shipment_notice",
                {"lines": [{"rfqLineId": "line-1", "quantity": 100, "unit": "bag"}]},
            )
        )

        self.ok(self.buyer.check_inbox())
        self.ok(
            self.buyer.send(
                txn,
                "goods_receipt",
                {
                    "lines": [
                        {
                            "rfqLineId": "line-1",
                            "acceptedQuantity": 100,
                            "rejectedQuantity": 0,
                            "unit": "bag",
                        }
                    ]
                },
            )
        )

        self.ok(self.supplier.check_inbox())
        invoice = self.ok(
            self.supplier.send(
                txn, "invoice", {"dueAt": _iso(datetime.now(UTC) + timedelta(days=30))}
            )
        )
        self.assertEqual(invoice["document"]["total"], "52000.00")
        self.assertEqual(invoice["document"]["tax"], "0.00")

        self.ok(self.buyer.check_inbox())
        self.ok(
            self.buyer.send(txn, "payment_intent", {"paymentMethod": "mobile_money"})
        )

        self.ok(self.supplier.check_inbox())
        self.ok(
            self.supplier.send(
                txn, "payment_result", {"status": "captured", "provider": "momo"}
            )
        )
        self.ok(
            self.supplier.send(txn, "settlement_confirmation", {"status": "settled"})
        )

        self.ok(self.buyer.check_inbox())
        state = self.ok(self.buyer.get_transaction(txn))
        self.assertEqual(state["status"], "settled")
        self.assertEqual(len(state["history"]), 12)
        self.assertEqual(state["waitingFor"], [])
        listed = self.ok(self.buyer.list_transactions())["transactions"]
        self.assertEqual(listed[0]["status"], "settled")
        doc = self.ok(self.buyer.get_document(txn, state["history"][0]["messageId"]))
        self.assertEqual(doc["documentType"], "request_for_quote")

    def test_refuses_with_an_explanation_instead_of_sending(self):
        txn = self.open_rfq()
        wrong_turn = self.buyer.send(txn, "invoice", {"dueAt": "2027-01-01T00:00:00Z"})
        self.assertEqual(wrong_turn["error"]["code"], "acn.toolkit.not_allowed")
        self.assertEqual(wrong_turn["waitingFor"], ["quotation"])

        self.ok(self.supplier.check_inbox())
        missing = self.supplier.send(txn, "quotation", {"lines": []})
        self.assertEqual(missing["error"]["code"], "acn.toolkit.missing_fields")
        conflict = self.supplier.send(
            txn,
            "quotation",
            {
                "currency": "USD",
                "validUntil": "2099-01-01T00:00:00Z",
                "lines": [],
                "total": 0,
            },
        )
        self.assertEqual(conflict["error"]["code"], "acn.toolkit.conflict")
        too_much = self.supplier.send(
            txn,
            "quotation",
            {
                "validUntil": _iso(datetime.now(UTC) + timedelta(days=1)),
                "lines": [
                    {
                        "rfqLineId": "line-1",
                        "quantity": 500,
                        "unit": "bag",
                        "unitPrice": 1,
                    }
                ],
            },
        )
        self.assertEqual(too_much["error"]["code"], "acn.toolkit.rejected_locally")
        self.assertIn("exceed", too_much["error"]["message"])

        unknown = self.buyer.send("txn_nope", "quotation_acceptance")
        self.assertEqual(unknown["error"]["code"], "acn.toolkit.unknown_transaction")

    def test_spending_limit(self):
        txn = self.open_rfq()
        self.ok(self.supplier.check_inbox())
        line = {
            "rfqLineId": "line-1",
            "quantity": 100,
            "unit": "bag",
            "unitPrice": 5000,
        }
        self.ok(
            self.supplier.send(
                txn,
                "quotation",
                {
                    "validUntil": _iso(datetime.now(UTC) + timedelta(days=1)),
                    "lines": [line],
                },
            )
        )
        self.ok(self.buyer.check_inbox())
        self.ok(self.buyer.send(txn, "quotation_acceptance"))
        self.ok(
            self.buyer.send(
                txn, "approval_evidence", {"policyId": "p", "decision": "approved"}
            )
        )
        over = self.buyer.send(
            txn, "purchase_order", {"deliveryLocation": "Accra", "lines": [line]}
        )
        self.assertEqual(over["error"]["code"], "acn.toolkit.over_limit")

    def test_a_retried_send_resubmits_the_same_envelope(self):
        flaky = FlakyClient(self.live.url)
        buyer = AgentToolkit(self.buyer.config, client=flaky, journal=Journal())
        self.addCleanup(buyer.close)
        args = (
            self.supplier_id,
            [{"description": "Oil 5L", "quantity": 10, "unit": "bottle"}],
            "GHS",
            "Accra",
            _iso(datetime.now(UTC) + timedelta(hours=6)),
        )
        first = buyer.request_quote(*args)
        self.assertTrue(first["error"]["retryable"])
        second = self.ok(buyer.request_quote(*args))
        self.assertEqual(flaky.sent[0], flaky.sent[1])
        self.assertEqual(second["messageId"], flaky.sent[0])

    def test_config_from_env(self):
        private = self.buyer.config.private_key
        with tempfile.NamedTemporaryFile("w", suffix=".key", delete=False) as handle:
            handle.write(b64url(private))
        config = AgentConfig.from_env(
            {
                "ACN_NODE_URL": self.live.url + "/",
                "ACN_AGENT_ID": "agent:buyer:desk",
                "ACN_KEY_ID": "key:buyer:1",
                "ACN_PRIVATE_KEY_FILE": handle.name,
                "ACN_JOURNAL": ":memory:",
                "ACN_MAX_ORDER_TOTAL": "2500",
            }
        )
        self.assertEqual(config.private_key, private)
        self.assertEqual(config.max_order_total, Decimal("2500"))
        self.assertEqual(config.node_url, self.live.url)
        with self.assertRaises(ValueError):
            AgentConfig.from_env({"ACN_NODE_URL": "x"})


if __name__ == "__main__":
    unittest.main()
