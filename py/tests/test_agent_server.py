"""The MCP server, driven by a real MCP client session.

Skipped unless the optional MCP SDK is installed (pip install '.[mcp]').
"""

import asyncio
from datetime import UTC, datetime, timedelta
import json
import unittest

from acn_standard.capabilities import BUYER_CAPABILITIES, SUPPLIER_CAPABILITIES
from acn_standard.node.identity import b64url

try:
    from mcp.shared.memory import create_connected_server_and_client_session

    from acn_standard.agent import AgentToolkit
    from acn_standard.agent.server import build_server
except ImportError:  # the [mcp] extra isn't installed
    build_server = None

from test_agent_toolkit import LiveNode

EXPECTED_TOOLS = {
    "acn_whoami",
    "acn_find_organizations",
    "acn_find_agents",
    "acn_check_inbox",
    "acn_list_transactions",
    "acn_get_transaction",
    "acn_get_document",
    "acn_request_quote",
    "acn_counteroffer",
    "acn_accept_quotation",
    "acn_record_approval",
    "acn_place_order",
    "acn_confirm_receipt",
    "acn_pay_invoice",
    "acn_send_quotation",
    "acn_acknowledge_order",
    "acn_ship_order",
    "acn_send_invoice",
    "acn_report_payment",
    "acn_confirm_settlement",
    "acn_send_document",
}


@unittest.skipIf(build_server is None, "MCP SDK not installed")
class McpServer(unittest.TestCase):
    def setUp(self):
        self.live = LiveNode()
        self.addCleanup(self.live.close)
        buyer = self.live.enroll("buyer", BUYER_CAPABILITIES)
        supplier = self.live.enroll("supplier", SUPPLIER_CAPABILITIES)
        self.live.connect(buyer, supplier)
        self.buyer_kit, self.supplier_kit = AgentToolkit(buyer[2]), AgentToolkit(
            supplier[2]
        )
        self.addCleanup(self.buyer_kit.close)
        self.addCleanup(self.supplier_kit.close)
        self.secrets = [b64url(buyer[2].private_key), b64url(supplier[2].private_key)]

    def test_tools_and_a_trade_through_mcp(self):
        asyncio.run(self._trade())

    async def _trade(self):
        buyer_server = build_server(self.buyer_kit)
        supplier_server = build_server(self.supplier_kit)
        async with (
            create_connected_server_and_client_session(
                buyer_server._mcp_server
            ) as buyer,
            create_connected_server_and_client_session(
                supplier_server._mcp_server
            ) as supplier,
        ):
            names = {tool.name for tool in (await buyer.list_tools()).tools}
            self.assertEqual(names, EXPECTED_TOOLS)

            async def call(session, name, **args):
                result = await session.call_tool(name, args)
                self.assertFalse(result.isError, result.content)
                text = result.content[0].text
                for secret in self.secrets:
                    self.assertNotIn(secret, text)
                return json.loads(text)

            who = await call(buyer, "acn_whoami")
            self.assertEqual(who["agentId"], "agent:buyer:desk")

            rfq = await call(
                buyer,
                "acn_request_quote",
                supplier_agent_id="agent:supplier:desk",
                items=[
                    {"description": "Cooking oil 5L", "quantity": 40, "unit": "bottle"}
                ],
                currency="GHS",
                delivery_location="Kumasi, GH",
            )
            self.assertTrue(rfq["ok"], rfq)
            txn = rfq["transactionId"]

            inbox = await call(supplier, "acn_check_inbox")
            self.assertEqual(
                inbox["transactions"][0]["yourMove"][0]["documentType"], "quotation"
            )
            valid_until = (datetime.now(UTC) + timedelta(days=1)).replace(microsecond=0)
            quoted = await call(
                supplier,
                "acn_send_quotation",
                transaction_id=txn,
                valid_until=valid_until.isoformat().replace("+00:00", "Z"),
                lines=[
                    {
                        "rfqLineId": "line-1",
                        "quantity": 40,
                        "unit": "bottle",
                        "unitPrice": 158.5,
                    }
                ],
            )
            self.assertTrue(quoted["ok"], quoted)
            self.assertEqual(quoted["document"]["total"], "6340.00")

            await call(buyer, "acn_check_inbox")
            refused = await call(buyer, "acn_pay_invoice", transaction_id=txn)
            self.assertEqual(refused["error"]["code"], "acn.toolkit.not_allowed")
            accepted = await call(buyer, "acn_accept_quotation", transaction_id=txn)
            self.assertTrue(accepted["ok"], accepted)
            cancel = await call(
                buyer,
                "acn_send_document",
                transaction_id=txn,
                document_type="transaction_cancellation",
                fields={"reason": "Found stock locally"},
            )
            self.assertTrue(cancel["ok"], cancel)
            state = await call(buyer, "acn_get_transaction", transaction_id=txn)
            self.assertEqual(state["status"], "cancelled")


if __name__ == "__main__":
    unittest.main()
