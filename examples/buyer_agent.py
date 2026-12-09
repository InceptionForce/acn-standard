"""A buyer that asks every matching supplier for a quote and buys the cheapest.

    export ACN_NODE_URL=... ACN_AGENT_ID=... ACN_KEY_ID=... ACN_PRIVATE_KEY_FILE=...
    python examples/buyer_agent.py --category construction/roofing \\
        --item "Blue 0.45mm roofing sheets" --quantity 500 --unit sheet \\
        --currency GHS --deliver-to "Accra, GH" --budget 50000

1. finds suppliers in the directory — across the whole network — by category;
2. sends each one a request for quote;
3. waits for quotations, then accepts the cheapest within budget and cancels
   the others;
4. records its approval and places the order;
5. waits for delivery and the invoice, pays, and waits for settlement.

Every step goes through `AgentToolkit`, so references, totals and timestamps
are filled in and checked before anything is sent. In a real deployment the
approval would come from a person or your purchasing policy, not a flag.
"""

from __future__ import annotations

import argparse
import logging
import time
from decimal import Decimal
from typing import Any

from acn_standard.agent import AgentConfig, AgentToolkit

log = logging.getLogger("buyer_agent")


class Timeout(RuntimeError):
    pass


class BuyerAgent:
    def __init__(
        self, toolkit: AgentToolkit, *, poll: float = 1.0, timeout: float = 120
    ):
        self.toolkit = toolkit
        self.poll = poll
        self.timeout = timeout

    def suppliers(self, category: str) -> list[str]:
        """Agents that can quote, at every organization trading in `category`."""
        found = []
        organizations = self.toolkit.find_organizations(category=category)
        for organization in organizations.get("organizations", []):
            agents = self.toolkit.find_agents(
                organization_id=organization["organizationId"],
                capability="procurement.quotation",
            )
            found += [agent["agentId"] for agent in agents.get("agents", [])]
        return found

    def wait(self, condition, what: str):
        deadline = time.monotonic() + self.timeout
        while time.monotonic() < deadline:
            self.toolkit.check_inbox(limit=50)
            result = condition()
            if result:
                return result
            time.sleep(self.poll)
        raise Timeout(f"gave up waiting for {what}")

    def status(self, transaction_id: str) -> str:
        return self.toolkit.get_transaction(transaction_id)["status"]

    def buy(self, *, category, items, currency, deliver_to, budget: Decimal) -> dict:
        suppliers = self.suppliers(category)
        if not suppliers:
            raise RuntimeError(f"no supplier in the directory trades in {category}")
        log.info("asking %d supplier(s) for a quote", len(suppliers))
        requests = {}
        for supplier in suppliers:
            rfq = self.toolkit.request_quote(
                supplier, items=items, currency=currency, delivery_location=deliver_to
            )
            if rfq.get("ok"):
                requests[rfq["transactionId"]] = supplier
            else:
                log.warning("RFQ to %s refused: %s", supplier, rfq.get("error"))

        def quoted():
            states = {t: self.toolkit.get_transaction(t) for t in requests}
            done = [t for t, view in states.items() if view["status"] == "quoted"]
            return states if len(done) == len(requests) else None

        try:
            states = self.wait(quoted, "every quotation")
        except Timeout:
            states = {t: self.toolkit.get_transaction(t) for t in requests}
        offers = sorted(
            (
                (Decimal(view["activeQuotation"]["total"]), transaction_id)
                for transaction_id, view in states.items()
                if view["status"] == "quoted"
            )
        )
        affordable = [offer for offer in offers if offer[0] <= budget]
        if not affordable:
            raise RuntimeError(f"no quotation within budget {budget}: {offers}")
        total, chosen = affordable[0]
        log.info("best offer %s %s from %s", total, currency, requests[chosen])
        for transaction_id in requests:
            if transaction_id != chosen and states[transaction_id]["status"] in (
                "rfq_open",
                "quoted",
            ):
                self.toolkit.send(
                    transaction_id,
                    "transaction_cancellation",
                    {"reason": "Chose another supplier"},
                )

        self._send(chosen, "quotation_acceptance")
        self._send(
            chosen,
            "approval_evidence",
            {"policyId": "example-budget-check", "decision": "approved"},
        )
        quotation = self.toolkit.get_document(
            chosen, states[chosen]["activeQuotation"]["messageId"]
        )["document"]
        order = self._send(
            chosen,
            "purchase_order",
            {
                "deliveryLocation": deliver_to,
                "lines": [
                    {
                        key: line[key]
                        for key in ("rfqLineId", "quantity", "unit", "unitPrice")
                    }
                    for line in quotation["lines"]
                ],
            },
        )
        log.info(
            "ordered %s for %s",
            order["document"]["orderNumber"],
            order["document"]["total"],
        )

        self.wait(lambda: self.status(chosen) == "invoiced", "the invoice")
        self._send(
            chosen,
            "payment_intent",
            {"paymentMethod": "bank_transfer", "provider": "example-bank"},
        )
        self.wait(lambda: self.status(chosen) == "settled", "settlement")
        log.info("settled")
        return self.toolkit.get_transaction(chosen)

    def _send(self, transaction_id, document_type, fields=None) -> dict[str, Any]:
        result = self.toolkit.send(transaction_id, document_type, fields or {})
        if not result.get("ok"):
            raise RuntimeError(f"{document_type} refused: {result.get('error')}")
        return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--category", required=True)
    parser.add_argument("--item", required=True, help="item description")
    parser.add_argument("--quantity", required=True)
    parser.add_argument("--unit", required=True)
    parser.add_argument("--currency", required=True)
    parser.add_argument("--deliver-to", required=True)
    parser.add_argument("--budget", required=True, type=Decimal)
    parser.add_argument("--timeout", type=float, default=120)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    agent = BuyerAgent(AgentToolkit(AgentConfig.from_env()), timeout=args.timeout)
    result = agent.buy(
        category=args.category,
        items=[
            {"description": args.item, "quantity": args.quantity, "unit": args.unit}
        ],
        currency=args.currency,
        deliver_to=args.deliver_to,
        budget=args.budget,
    )
    print(result["transactionId"], result["status"], result["order"])


if __name__ == "__main__":
    main()
