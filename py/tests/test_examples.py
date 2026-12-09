"""The example agents trade a real order across two federated nodes.

Three businesses, each with its own agent, key and journal:

- a buyer and a roofing supplier on node "accra";
- a logistics company on node "lagos".

The buyer agent asks for quotes and buys; the supplier bot quotes, books
delivery with the logistics bot in a second transaction, passes the
carrier's tracking reference on, invoices and confirms payment; the
logistics bot quotes, delivers, invoices and is paid by the supplier. Both
transactions must settle.
"""

from pathlib import Path
import sys
import threading
import time
import unittest

from cryptography.hazmat.primitives import serialization

from acn_standard.agent import AgentConfig, AgentToolkit
from acn_standard.capabilities import BUYER_CAPABILITIES, SUPPLIER_CAPABILITIES

from test_node import Cluster, connect, enroll

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
sys.path.insert(0, str(EXAMPLES))

from buyer_agent import BuyerAgent  # noqa: E402
from logistics_bot import LogisticsBot  # noqa: E402
from supplier_bot import SupplierBot, load_price_list  # noqa: E402

BOTH_SIDES = sorted(set(BUYER_CAPABILITIES) | set(SUPPLIER_CAPABILITIES))
ONE_ORDER = [
    "request_for_quote",
    "quotation",
    "quotation_acceptance",
    "approval_evidence",
    "purchase_order",
    "order_acknowledgement",
    "fulfillment_status",
    "invoice",
    "payment_intent",
    "payment_result",
    "settlement_confirmation",
]


def config_for(participant) -> AgentConfig:
    raw = participant.private_key.private_bytes(
        serialization.Encoding.Raw,
        serialization.PrivateFormat.Raw,
        serialization.NoEncryption(),
    )
    return AgentConfig(
        node_url=participant.http.base.replace("127.0.0.1", "localhost"),
        agent_id=participant.agent_id,
        key_id=participant.key_id,
        private_key=raw,
    )


class Running:
    """A bot polling in its own thread, with a toolkit created in that thread."""

    def __init__(self, make_bot):
        self.stop = threading.Event()
        self.errors = []
        self.thread = threading.Thread(target=self._loop, args=(make_bot,), daemon=True)
        self.thread.start()

    def _loop(self, make_bot):
        bot = make_bot()
        while not self.stop.is_set():
            try:
                bot.step()
            except Exception as exc:  # surfaced by the test
                self.errors.append(repr(exc))
            time.sleep(0.2)

    def close(self):
        self.stop.set()
        self.thread.join(timeout=5)


class ExampleAgentsTests(unittest.TestCase):
    def setUp(self):
        self.cluster = Cluster(["accra", "lagos"])
        self.addCleanup(self.cluster.close)
        self.buyer = enroll(self.cluster, "accra", "buyer", BUYER_CAPABILITIES, "ex")
        # The supplier sells to the buyer and buys delivery from the carrier.
        self.supplier = enroll(self.cluster, "accra", "supplier", BOTH_SIDES, "ex")
        self.carrier = enroll(
            self.cluster, "lagos", "carrier", SUPPLIER_CAPABILITIES, "ex"
        )
        accra = self.cluster.nodes["accra"]
        accra.registry.update_profile(
            self.supplier.organization_id,
            {"productCategories": ["construction/roofing"]},
        )
        self.cluster.nodes["lagos"].registry.update_profile(
            self.carrier.organization_id, {"productCategories": ["logistics/road"]}
        )
        connect(self.buyer, self.supplier)  # the purchase
        connect(self.supplier, self.carrier)  # the delivery booking, across nodes
        connect(self.buyer, self.carrier)  # buyer-arranged transport; idle here

    def test_buyer_supplier_and_logistics_agents_complete_an_order(self):
        supplier = Running(
            lambda: SupplierBot(
                AgentToolkit(config_for(self.supplier)),
                load_price_list(str(EXAMPLES / "price_list.json")),
                carrier=self.carrier.agent_id,
            )
        )
        carrier = Running(
            lambda: LogisticsBot(
                AgentToolkit(config_for(self.carrier)),
                load_price_list(str(EXAMPLES / "delivery_rates.json")),
            )
        )
        self.addCleanup(supplier.close)
        self.addCleanup(carrier.close)

        buyer = BuyerAgent(AgentToolkit(config_for(self.buyer)), poll=0.2, timeout=60)
        result = buyer.buy(
            category="construction/roofing",
            items=[
                {
                    "description": "Blue 0.45mm PPGL roofing sheets",
                    "quantity": "500",
                    "unit": "sheet",
                }
            ],
            currency="GHS",
            deliver_to="Accra, GH",
            budget=50000,
        )

        self.assertEqual(result["status"], "settled", result)
        self.assertEqual(result["order"]["total"], "42500.00")
        delivered = next(
            item
            for item in result["history"]
            if item["documentType"] == "fulfillment_status"
        )
        tracking = buyer.toolkit.get_document(
            result["transactionId"], delivered["messageId"]
        )
        self.assertTrue(tracking["document"]["trackingReference"].startswith("TRK-"))

        # The supplier's own purchase of delivery settles too, on both nodes.
        lagos = self.cluster.nodes["lagos"]
        deadline = time.monotonic() + 30
        booking = None
        while time.monotonic() < deadline:
            booking = next(
                (
                    item
                    for item in lagos.transactions.envelopes
                    if item["documentType"] == "request_for_quote"
                ),
                None,
            )
            if (
                booking
                and lagos.transactions.get(booking["transactionId"]).status == "settled"
            ):
                break
            time.sleep(0.2)
        self.assertIsNotNone(booking)
        on_lagos = lagos.transactions.get(booking["transactionId"])
        on_accra = self.cluster.nodes["accra"].transactions.get(
            booking["transactionId"]
        )
        self.assertEqual(on_lagos.status, "settled")
        self.assertEqual(on_lagos, on_accra)
        self.assertEqual(on_lagos.order_total, 450)  # the Accra delivery rate
        self.assertEqual(supplier.errors + carrier.errors, [])

        # Each transaction carries exactly one of each document. A bot that
        # sent whatever the protocol still allowed would re-quote (superseding
        # the quotation being accepted), pay twice, or confirm settlement
        # forever; give it time to misbehave, then count.
        time.sleep(1.0)
        accra = self.cluster.nodes["accra"].transactions
        for transaction_id in (result["transactionId"], booking["transactionId"]):
            with self.subTest(transaction=transaction_id):
                sent = [
                    item["documentType"] for item in accra.envelopes_for(transaction_id)
                ]
                self.assertEqual(sent, ONE_ORDER)


if __name__ == "__main__":
    unittest.main()
