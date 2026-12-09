"""A supplier that runs itself: quotes from a price list and fulfils every order.

    export ACN_NODE_URL=... ACN_AGENT_ID=... ACN_KEY_ID=... ACN_PRIVATE_KEY_FILE=...
    python examples/supplier_bot.py --price-list examples/price_list.json

It polls its inbox and, for every transaction where it is the supplier's
move, does the obvious thing:

| When it receives        | It sends                                              |
|-------------------------|-------------------------------------------------------|
| a request for quote     | a quotation for every line it can price               |
| a purchase order        | an order acknowledgement (accepted)                   |
| …then, with `--carrier` | books delivery with the logistics agent (below)       |
| …then                   | a fulfillment status: delivered (with the carrier's   |
|                         | tracking reference when a carrier delivered it)       |
| …then                   | an invoice for the order total                        |
| a payment intent        | a payment result: captured (simulated — see below)    |
| …then                   | a settlement confirmation                             |

With `--carrier agent:…`, delivery goes through a logistics agent. ACN 0.1
transactions have two parties, so the supplier books the carrier in a second
transaction where it is the buyer: it requests a delivery quote, accepts it,
orders, waits for the carrier to report delivery, passes the tracking
reference on to its customer, and pays the carrier's invoice.

It is the counterparty on the public sandbox, and a starting point for a real
supplier integration: replace `price_for` with your catalogue, and the
fulfilment and payment steps with calls into your ERP and payment provider.
The simulated payment steps exist only so a sandbox transaction can finish;
a real supplier reports what its payment provider actually did.
"""

from __future__ import annotations

import argparse
from datetime import UTC, datetime, timedelta
import json
import logging
from pathlib import Path
import re
import time
from typing import Any

from acn_standard.agent import AgentConfig, AgentToolkit

log = logging.getLogger("supplier_bot")

# Which document to send when several are allowed. A supplier that has
# acknowledged an order could ship in parts, report progress or ask to cancel;
# this one reports delivery in one step.
PREFERENCE = (
    "quotation",
    "order_acknowledgement",
    "fulfillment_status",
    "invoice",
    "payment_result",
    "settlement_confirmation",
)
# The one state in which each document is this bot's next step. The protocol
# allows some of them later too — another quotation while the RFQ is open, a
# further settlement after settling — and a bot that sent whatever was allowed
# would supersede its own quotation or confirm the same payment forever.
SUPPLIER_WHEN = {
    "quotation": "rfq_open",
    "order_acknowledgement": "ordered",
    "fulfillment_status": "order_acknowledged",
    "invoice": "fulfilled",
    "payment_result": "payment_pending",
    "settlement_confirmation": "payment_captured",
}
BOOKING_WHEN = {
    "quotation_acceptance": "quoted",
    "approval_evidence": "quote_accepted",
    "purchase_order": "approved",
    "payment_intent": "invoiced",
}


def _iso(moment: datetime) -> str:
    return (
        moment.astimezone(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    )


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9.]+", text.lower()))


class SupplierBot:
    def __init__(
        self,
        toolkit: AgentToolkit,
        price_list: list[dict[str, Any]],
        *,
        quote_valid_hours: int = 48,
        delivery_days: int = 2,
        payment_days: int = 30,
        carrier: str | None = None,
    ):
        self.toolkit = toolkit
        self.price_list = price_list
        # A logistics agent to book delivery with. None: report delivery directly.
        self.carrier = carrier
        self.quote_valid = timedelta(hours=quote_valid_hours)
        self.delivery = timedelta(days=delivery_days)
        self.payment_terms = timedelta(days=payment_days)

    # --- pricing -----------------------------------------------------------------

    def price_for(self, item: dict[str, Any]) -> dict[str, Any] | None:
        """The price-list entry for an RFQ line: exact SKU, else best word match."""
        sku = item.get("sku")
        for entry in self.price_list:
            if sku and entry.get("sku") == sku:
                return entry
        wanted = _words(item.get("description", ""))
        best, score = None, 0
        for entry in self.price_list:
            overlap = len(wanted & _words(entry["description"]))
            if overlap > score and entry.get("unit") == item.get("unit"):
                best, score = entry, overlap
        return best if score >= 2 else None

    # --- one pass ----------------------------------------------------------------

    def step(self) -> list[dict[str, Any]]:
        """Collect new documents and make every move that is ours. Returns what was sent."""
        inbox = self.toolkit.check_inbox(limit=50)
        if not inbox.get("ok", True):
            log.warning("inbox: %s", inbox.get("error"))
            return []
        sent = []
        for transaction in self.toolkit.list_transactions().get("transactions", []):
            if not transaction.get("yourMove"):
                continue
            if transaction.get("role") == "supplier":
                sent += self.advance(transaction["transactionId"])
            elif transaction.get("role") == "buyer":
                # Our side of a delivery booking with the carrier.
                sent += self.advance_booking(transaction["transactionId"])
        return sent

    def advance(self, transaction_id: str) -> list[dict[str, Any]]:
        """Keep moving one transaction until the buyer owes the next document."""
        sent = []
        for _ in range(len(PREFERENCE)):
            view = self.toolkit.get_transaction(transaction_id)
            moves = {item["documentType"]: item for item in view.get("nextActions", [])}
            choice = next(
                (
                    name
                    for name in PREFERENCE
                    if name in moves and SUPPLIER_WHEN[name] == view["status"]
                ),
                None,
            )
            if not choice:
                break
            fields = self.fields_for(choice, moves[choice], view)
            if fields is None:
                break
            result = self.toolkit.send(transaction_id, choice, fields)
            if not result.get("ok"):
                log.warning(
                    "%s %s refused: %s", transaction_id, choice, result.get("error")
                )
                break
            log.info("%s sent %s -> %s", transaction_id, choice, result["status"])
            sent.append(result)
        return sent

    def fields_for(self, document_type, action, view) -> dict[str, Any] | None:
        now = datetime.now(UTC)
        if document_type == "quotation":
            rfq = self._rfq(view)
            lines = []
            for item in rfq["items"]:
                entry = self.price_for(item)
                if entry:
                    lines.append(
                        {
                            "rfqLineId": item["lineId"],
                            "quantity": item["quantity"],
                            "unit": item["unit"],
                            "unitPrice": entry["unitPrice"],
                        }
                    )
            if not lines:
                log.info(
                    "%s: nothing on the price list matches; not quoting",
                    view["transactionId"],
                )
                return None
            return {
                "validUntil": _iso(now + self.quote_valid),
                "lines": lines,
                "paymentTerms": f"Net {self.payment_terms.days} days",
                "deliveryTerms": f"Delivered within {self.delivery.days} days",
            }
        if document_type == "order_acknowledgement":
            return {"accepted": True, "expectedDeliveryAt": _iso(now + self.delivery)}
        if document_type == "fulfillment_status":
            if not self.carrier:
                return {"status": "delivered"}
            return self.delivery_from_carrier(view)
        if document_type == "invoice":
            return {"dueAt": _iso(now + self.payment_terms)}
        if document_type == "payment_result":
            return {"status": "captured", "provider": "sandbox-simulated"}
        if document_type == "settlement_confirmation":
            return {"status": "settled"}
        return None

    # --- delivery through a logistics agent ------------------------------------
    #
    # ACN 0.1 transactions have two parties, so the carrier is booked in a
    # second transaction in which this supplier is the buyer. The booking's RFQ
    # names the customer transaction in its line specifications; that link
    # lives in the journal, so it survives a restart.

    DELIVERED = {
        "fulfilled",
        "invoiced",
        "payment_pending",
        "payment_authorized",
        "payment_captured",
        "settled",
    }

    def booking_for(self, transaction_id: str) -> str | None:
        for item in self.toolkit.list_transactions().get("transactions", []):
            if item.get("role") != "buyer":
                continue
            rfq = self._rfq(self.toolkit.get_transaction(item["transactionId"]))
            specifications = rfq["items"][0].get("specifications") or {}
            if specifications.get("forTransaction") == transaction_id:
                return item["transactionId"]
        return None

    def delivery_from_carrier(self, view) -> dict[str, Any] | None:
        """Book the carrier if needed; report delivery once the carrier has."""
        transaction_id = view["transactionId"]
        booking = self.booking_for(transaction_id)
        if not booking:
            order = self._document(view, "purchase_order")
            request = self.toolkit.request_quote(
                self.carrier,
                items=[
                    {
                        "description": f"Delivery of order {order['orderNumber']} "
                        f"to {order['deliveryLocation']}",
                        "quantity": "1",
                        "unit": "delivery",
                        "specifications": {
                            "forTransaction": transaction_id,
                            "orderNumber": order["orderNumber"],
                        },
                    }
                ],
                currency=view["currency"],
                delivery_location=order["deliveryLocation"],
            )
            if request.get("ok"):
                log.info("%s: delivery requested from %s", transaction_id, self.carrier)
            else:
                log.warning(
                    "%s: carrier refused: %s", transaction_id, request.get("error")
                )
            return None
        carrier_view = self.toolkit.get_transaction(booking)
        if carrier_view["status"] not in self.DELIVERED:
            return None
        delivered = self._document(carrier_view, "fulfillment_status")
        return {
            "status": "delivered",
            "trackingReference": delivered.get("trackingReference", booking),
        }

    def advance_booking(self, booking: str) -> list[dict[str, Any]]:
        """Accept the carrier's quote, order the delivery, and pay its invoice."""
        sent = []
        for _ in range(4):
            view = self.toolkit.get_transaction(booking)
            moves = {
                item["documentType"]
                for item in view.get("nextActions", [])
                if BOOKING_WHEN.get(item["documentType"]) == view["status"]
            }
            if "quotation_acceptance" in moves:
                choice, fields = "quotation_acceptance", {}
            elif "approval_evidence" in moves:
                choice, fields = "approval_evidence", {
                    "policyId": "carrier-booking",
                    "decision": "approved",
                }
            elif "purchase_order" in moves:
                quotation = self._document(view, "quotation")
                rfq = self._rfq(view)
                choice, fields = "purchase_order", {
                    "deliveryLocation": rfq["deliveryLocation"],
                    "lines": [
                        {
                            k: line[k]
                            for k in ("rfqLineId", "quantity", "unit", "unitPrice")
                        }
                        for line in quotation["lines"]
                    ],
                }
            elif "payment_intent" in moves:
                choice, fields = "payment_intent", {
                    "paymentMethod": "bank_transfer",
                    "provider": "sandbox-simulated",
                }
            else:
                break
            result = self.toolkit.send(booking, choice, fields)
            if not result.get("ok"):
                log.warning(
                    "booking %s %s refused: %s", booking, choice, result.get("error")
                )
                break
            log.info("booking %s sent %s -> %s", booking, choice, result["status"])
            sent.append(result)
        return sent

    def _document(self, view, document_type: str) -> dict[str, Any]:
        """The latest document of `document_type` in a transaction."""
        message = next(
            item
            for item in reversed(view["history"])
            if item["documentType"] == document_type
        )
        return self.toolkit.get_document(view["transactionId"], message["messageId"])[
            "document"
        ]

    def _rfq(self, view) -> dict[str, Any]:
        first = view["history"][0]
        document = self.toolkit.get_document(view["transactionId"], first["messageId"])
        return document["document"]

    def run(self, interval: float = 5.0) -> None:
        while True:
            try:
                self.step()
            except Exception:  # keep a long-running bot alive; log and retry
                log.exception("step failed")
            time.sleep(interval)


def load_price_list(path: str) -> list[dict[str, Any]]:
    entries = json.loads(Path(path).read_text())
    for entry in entries:
        missing = {"description", "unit", "unitPrice"} - set(entry)
        if missing:
            raise ValueError(f"price list entry {entry} is missing {sorted(missing)}")
    return entries


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--price-list", required=True)
    parser.add_argument("--interval", type=float, default=5.0)
    parser.add_argument(
        "--carrier", help="agent id of a logistics agent to book delivery with"
    )
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    bot = SupplierBot(
        AgentToolkit(AgentConfig.from_env()),
        load_price_list(args.price_list),
        carrier=args.carrier,
    )
    bot.run(args.interval)


if __name__ == "__main__":
    main()
