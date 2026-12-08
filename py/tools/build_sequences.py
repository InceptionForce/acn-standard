"""Generate the sequence conformance scenarios from the single-document corpus.

    python py/tools/build_sequences.py           # rewrite conformance/sequences/
    python py/tools/build_sequences.py --check   # fail if the files are stale

Every scenario is built from the fixtures in `conformance/valid`, changed only
where a step needs a different reference, amount or time. Building them
rather than hand-writing them keeps one transaction's identifiers consistent
across forty-odd files, and keeps the scenarios in step when a fixture is
corrected.

Each scenario is run against the reference engine before it is written. The
expected outcomes below come from the specification, so a scenario the engine
disagrees with is reported, not silently rewritten to match.
"""

from __future__ import annotations

import argparse
from copy import deepcopy
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from acn_standard.scenarios import run_scenario  # noqa: E402

PACKAGE = ROOT / "src" / "acn_standard"
VALID = PACKAGE / "conformance" / "valid"
OUTPUT = PACKAGE / "conformance" / "sequences"
SPEC = "procurement-lifecycle.md"


def fixture(name: str, document: dict | None = None, **envelope) -> dict:
    """A corpus fixture with top-level and `document` fields replaced."""
    value = json.loads((VALID / f"{name}.json").read_text(encoding="utf-8"))
    for key, item in envelope.items():
        key = {"in_reply_to": "inReplyTo"}.get(key, key)
        if item is None:
            value.pop(key, None)
        else:
            value[key] = item
    for key, item in (document or {}).items():
        if item is None:
            value["document"].pop(key, None)
        else:
            value["document"][key] = item
    return value


def ok(envelope: dict, **state) -> dict:
    return {"envelope": envelope, "expect": {"outcome": "accepted", "state": state}}


def again(envelope: dict, **state) -> dict:
    return {"envelope": envelope, "expect": {"outcome": "duplicate", "state": state}}


def refused(envelope: dict, reason: str) -> dict:
    return {"envelope": envelope, "expect": {"outcome": "rejected"}, "reason": reason}


# --- shared prefixes --------------------------------------------------------

RFQ = fixture("request-for-quote")
QUOTE = fixture("quotation")
COUNTER = fixture("quotation-counteroffer")
REVISED = fixture("revised-quotation")
ACCEPT = fixture("quotation-acceptance")
APPROVAL = fixture("approval-evidence")
ORDER = fixture("purchase-order")
ACK = fixture("order-acknowledgement")
DELIVERED = fixture("fulfillment-status")
SHIP_1 = fixture("shipment-notice-partial")
RECEIPT_1 = fixture("goods-receipt-partial")
SHIP_2 = fixture("shipment-notice-final")
RECEIPT_2 = fixture("goods-receipt-final")
INVOICE = fixture("invoice")
INTENT = fixture("payment-intent")
CAPTURED = fixture("payment-result")
SETTLED = fixture("settlement-confirmation")
DISPUTE = fixture("dispute-opened")
RESOLVED = fixture("dispute-resolved")
RMA = fixture("return-authorization")
RETURNED = fixture("return-receipt")
CREDIT = fixture("credit-note")
CANCEL_TX = fixture("transaction-cancellation")
CANCEL_REQ = fixture("order-cancellation-request")
CANCEL_RSP = fixture("order-cancellation-response")


def ordered() -> list[dict]:
    return [
        ok(RFQ, status="rfq_open"),
        ok(QUOTE, status="quoted"),
        ok(ACCEPT, status="quote_accepted"),
        ok(APPROVAL, status="approved"),
        ok(ORDER, status="ordered"),
        ok(ACK, status="order_acknowledged"),
    ]


def invoiced() -> list[dict]:
    return ordered() + [
        ok(DELIVERED, status="fulfilled", fulfillmentStatus="delivered"),
        ok(INVOICE, status="invoiced"),
    ]


def settled() -> list[dict]:
    return invoiced() + [
        ok(INTENT, status="payment_pending"),
        ok(CAPTURED, status="payment_captured", paymentStatus="captured"),
        ok(SETTLED, status="settled", settlementStatus="settled"),
    ]


def scenario(id_, title, section, steps, description=""):
    return {
        "id": id_,
        "title": title,
        "description": description,
        "specReference": f"{SPEC}#{section}",
        "steps": steps,
    }


# --- scenarios ---------------------------------------------------------------


def scenarios() -> list[dict]:
    revised_accept = fixture(
        "quotation-acceptance",
        {"quotationMessageId": "msg_quote00002"},
        in_reply_to="msg_quote00002",
        createdAt="2026-08-15T11:40:00Z",
        expiresAt="2026-08-16T11:40:00Z",
    )
    revised_approval = fixture(
        "approval-evidence",
        {"decidedAt": "2026-08-15T11:44:00Z"},
        createdAt="2026-08-15T11:45:00Z",
        expiresAt="2026-08-16T11:45:00Z",
    )
    revised_order = fixture(
        "purchase-order",
        {
            "quotationMessageId": "msg_quote00002",
            "lines": [
                {
                    "rfqLineId": "line-1",
                    "quantity": "500",
                    "unit": "sheet",
                    "unitPrice": "82.00",
                    "lineTotal": "41000.00",
                }
            ],
            "total": "41000.00",
        },
        createdAt="2026-08-15T11:50:00Z",
        expiresAt="2026-08-16T11:50:00Z",
    )
    rejected_cancellation = fixture(
        "order-cancellation-response",
        {"accepted": False, "rejectionReason": "Materials already cut to size"},
    )
    failed_payment = fixture(
        "payment-result",
        {
            "status": "failed",
            "resultReference": "PAYRES-FAILED-1",
            "failureReason": "Insufficient funds",
        },
    )
    authorized_payment = fixture("payment-result", {"status": "authorized"})
    invoice_after_receipts = fixture("invoice", in_reply_to="msg_receipt0002")

    return [
        # ---------------------------------------------------------- valid
        scenario(
            "valid-01-order-to-settlement",
            "RFQ through settlement with a single delivery update",
            "invoice-and-payment-intent-boundary",
            settled(),
            "The shortest complete lifecycle: one quotation, approval, order, "
            "delivery, invoice, captured payment and settlement.",
        ),
        scenario(
            "valid-02-negotiated-order",
            "Counteroffer, revised quotation, and an order on the revised terms",
            "quotation-negotiation",
            [
                ok(RFQ, status="rfq_open"),
                ok(QUOTE, status="quoted", negotiationRound=0),
                ok(COUNTER, status="negotiating", negotiationRound=1),
                ok(REVISED, status="quoted", negotiationRound=1),
                ok(revised_accept, status="quote_accepted"),
                ok(revised_approval, status="approved"),
                ok(revised_order, status="ordered"),
            ],
            "The buyer counters, the supplier revises, and the order uses the "
            "revised quotation and its total.",
        ),
        scenario(
            "valid-03-partial-shipments",
            "Two shipments, each answered by a goods receipt, then an invoice",
            "order-acknowledgement-and-fulfillment",
            ordered()
            + [
                ok(SHIP_1, status="shipment_in_transit", fulfillmentStatus="shipped"),
                ok(RECEIPT_1, status="partially_received"),
                ok(SHIP_2, status="shipment_in_transit"),
                ok(RECEIPT_2, status="fulfilled", fulfillmentStatus="delivered"),
                ok(invoice_after_receipts, status="invoiced"),
            ],
            "300 sheets then 200 sheets. The transaction is only fulfilled when "
            "accepted quantities equal the order, and the invoice replies to the "
            "last goods receipt.",
        ),
        scenario(
            "valid-04-cancel-before-order",
            "Buyer cancels after a quotation; the cancellation is terminal",
            "cancellation",
            [
                ok(RFQ, status="rfq_open"),
                ok(QUOTE, status="quoted"),
                ok(CANCEL_TX, status="cancelled"),
                refused(ACCEPT, "a cancelled transaction accepts nothing further"),
            ],
        ),
        scenario(
            "valid-05-order-cancellation-accepted",
            "Order cancellation requested and accepted",
            "cancellation",
            ordered()
            + [
                ok(CANCEL_REQ, status="order_cancellation_pending"),
                ok(CANCEL_RSP, status="order_cancelled"),
                refused(DELIVERED, "a cancelled order cannot be fulfilled"),
            ],
        ),
        scenario(
            "valid-06-order-cancellation-rejected",
            "A rejected cancellation restores the exact prior state",
            "cancellation",
            ordered()
            + [
                ok(CANCEL_REQ, status="order_cancellation_pending"),
                ok(rejected_cancellation, status="order_acknowledged"),
                ok(
                    fixture("fulfillment-status", in_reply_to="msg_orderack01"),
                    status="fulfilled",
                ),
            ],
        ),
        scenario(
            "valid-07-payment-failed",
            "A failed payment result is recorded without settling",
            "invoice-and-payment-intent-boundary",
            invoiced()
            + [
                ok(INTENT, status="payment_pending"),
                ok(failed_payment, status="payment_failed", paymentStatus="failed"),
                refused(SETTLED, "only a captured payment may be settled"),
            ],
        ),
        scenario(
            "valid-08-dispute-overlay",
            "A dispute opens and resolves without changing commercial status",
            "disputes",
            settled()
            + [
                ok(DISPUTE, status="settled", disputeStatus="open"),
                ok(RESOLVED, status="settled", disputeStatus="resolved"),
            ],
        ),
        scenario(
            "valid-09-return-and-credit",
            "Buyer-opened dispute, return authorization, return receipt, credit note",
            "returns-and-credits",
            settled()
            + [
                ok(DISPUTE, disputeStatus="open"),
                ok(RMA, returnStatus="authorized"),
                ok(RETURNED, returnStatus="received"),
                ok(CREDIT, status="settled", returnStatus="credited"),
            ],
        ),
        scenario(
            "valid-10-idempotent-retry",
            "Resending an identical envelope is acknowledged, not re-applied",
            "participation-and-transports",
            [
                ok(RFQ, status="rfq_open"),
                again(RFQ, status="rfq_open"),
                ok(QUOTE, status="quoted"),
                again(QUOTE, status="quoted"),
                again(RFQ, status="quoted"),
            ],
            "A retry after a lost response must return the current status and "
            "must not create a second quotation or a second transaction.",
        ),
        # ---------------------------------------------------------- invalid
        scenario(
            "invalid-01-quotation-without-rfq",
            "A quotation for a transaction that was never opened",
            "quotation",
            [refused(QUOTE, "transactions begin with request_for_quote")],
        ),
        scenario(
            "invalid-02-transaction-id-reused",
            "A second RFQ reusing an open transactionId",
            "request-for-quote",
            [
                ok(RFQ, status="rfq_open"),
                refused(
                    fixture(
                        "request-for-quote",
                        messageId="msg_rfq000002",
                        idempotencyKey="company-a-rfq-2",
                    ),
                    "transactionId already exists",
                ),
            ],
        ),
        scenario(
            "invalid-03-idempotency-key-reused",
            "One idempotency key used for two different documents",
            "participation-and-transports",
            [
                ok(RFQ, status="rfq_open"),
                ok(QUOTE, status="quoted"),
                refused(
                    fixture("quotation", {"paymentTerms": "Full payment on order"}),
                    "same sender and idempotencyKey with a different payload",
                ),
            ],
        ),
        scenario(
            "invalid-04-quotation-from-third-party",
            "A quotation sent by an agent that did not receive the RFQ",
            "quotation",
            [
                ok(RFQ),
                refused(
                    fixture("quotation", sender="agent:company-c:sales"),
                    "quotation participants must reverse the RFQ participants",
                ),
            ],
        ),
        scenario(
            "invalid-05-quotation-currency-mismatch",
            "A quotation in a different currency from the RFQ",
            "quotation",
            [
                ok(RFQ),
                refused(
                    fixture("quotation", {"currency": "USD"}),
                    "a quotation MUST use the RFQ currency",
                ),
            ],
        ),
        scenario(
            "invalid-06-quotation-exceeds-rfq-quantity",
            "Quoting more than was requested",
            "quotation",
            [
                ok(RFQ),
                refused(
                    fixture(
                        "quotation",
                        {
                            "lines": [
                                {
                                    "rfqLineId": "line-1",
                                    "quantity": "600",
                                    "unit": "sheet",
                                    "unitPrice": "85.00",
                                    "lineTotal": "51000.00",
                                }
                            ],
                            "total": "51000.00",
                        },
                    ),
                    "quoted quantity cannot exceed the RFQ quantity",
                ),
            ],
        ),
        scenario(
            "invalid-07-counteroffer-out-of-turn",
            "A second counteroffer before the supplier has answered the first",
            "quotation-negotiation",
            [
                ok(RFQ),
                ok(QUOTE),
                ok(COUNTER, status="negotiating"),
                refused(
                    fixture(
                        "quotation-counteroffer",
                        messageId="msg_counter002",
                        idempotencyKey="company-a-counter-2",
                    ),
                    "participants must strictly alternate",
                ),
            ],
        ),
        scenario(
            "invalid-08-revision-ignores-counteroffer",
            "A revised quotation that replies to the RFQ instead of the counteroffer",
            "quotation-negotiation",
            [
                ok(RFQ),
                ok(QUOTE),
                ok(COUNTER, status="negotiating"),
                refused(
                    fixture("revised-quotation", in_reply_to="msg_rfq000001"),
                    "a revised quotation replies to the latest counteroffer",
                ),
            ],
        ),
        scenario(
            "invalid-09-accept-superseded-quotation",
            "Accepting the original quotation after it was revised",
            "quotation-negotiation",
            [
                ok(RFQ),
                ok(QUOTE),
                ok(COUNTER),
                ok(REVISED, status="quoted"),
                refused(ACCEPT, "acceptance of a superseded quotation"),
            ],
        ),
        scenario(
            "invalid-10-accept-expired-quotation",
            "Accepting a quotation after its validUntil",
            "quotation-negotiation",
            [
                ok(RFQ),
                ok(QUOTE),
                refused(
                    fixture(
                        "quotation-acceptance",
                        createdAt="2026-08-16T09:00:00Z",
                        expiresAt="2026-08-17T09:00:00Z",
                    ),
                    "quotation validUntil was 2026-08-16T08:00:00Z",
                ),
            ],
        ),
        scenario(
            "invalid-11-order-without-approval",
            "A purchase order with no approval evidence",
            "quotation-acceptance-and-purchase-order",
            [
                ok(RFQ),
                ok(QUOTE),
                ok(ACCEPT, status="quote_accepted"),
                refused(
                    fixture("purchase-order", in_reply_to="msg_accept0001"),
                    "a purchase order requires approval_evidence",
                ),
            ],
        ),
        scenario(
            "invalid-12-order-after-rejected-approval",
            "Ordering after approval was refused",
            "quotation-acceptance-and-purchase-order",
            [
                ok(RFQ),
                ok(QUOTE),
                ok(ACCEPT),
                ok(
                    fixture(
                        "approval-evidence",
                        {"decision": "rejected", "reason": "Over budget"},
                    ),
                    status="approval_rejected",
                ),
                refused(ORDER, "approval rejection is terminal"),
            ],
        ),
        scenario(
            "invalid-13-order-exceeds-rfq",
            "Ordering more than the RFQ requested",
            "quotation-acceptance-and-purchase-order",
            [
                ok(RFQ),
                ok(QUOTE),
                ok(ACCEPT),
                ok(APPROVAL, status="approved"),
                refused(
                    fixture(
                        "purchase-order",
                        {
                            "lines": [
                                {
                                    "rfqLineId": "line-1",
                                    "quantity": "600",
                                    "unit": "sheet",
                                    "unitPrice": "85.00",
                                    "lineTotal": "51000.00",
                                }
                            ],
                            "total": "51000.00",
                        },
                    ),
                    "an order cannot exceed RFQ quantities",
                ),
            ],
        ),
        scenario(
            "invalid-14-invoice-before-delivery",
            "Invoicing an acknowledged but undelivered order",
            "invoice-and-payment-intent-boundary",
            ordered()
            + [
                refused(
                    fixture("invoice", in_reply_to="msg_orderack01"),
                    "the supplier may invoice only after delivery",
                )
            ],
        ),
        scenario(
            "invalid-15-invoice-total-differs-from-order",
            "An invoice whose total is not the order total",
            "invoice-and-payment-intent-boundary",
            ordered()
            + [
                ok(DELIVERED, status="fulfilled"),
                refused(
                    fixture("invoice", {"subtotal": "40000.00", "total": "40000.00"}),
                    "in 0.1 the single invoice covers the whole order",
                ),
            ],
        ),
        scenario(
            "invalid-16-transaction-cancellation-after-order",
            "Using transaction_cancellation once a purchase order exists",
            "cancellation",
            [
                ok(RFQ),
                ok(QUOTE),
                ok(ACCEPT),
                ok(APPROVAL),
                ok(ORDER, status="ordered"),
                refused(
                    fixture(
                        "transaction-cancellation",
                        {"againstMessageId": "msg_order00001"},
                        in_reply_to="msg_order00001",
                    ),
                    "after ordering, use order_cancellation_request",
                ),
            ],
        ),
        scenario(
            "invalid-17-order-cancellation-after-shipment",
            "Requesting order cancellation once goods have shipped",
            "cancellation",
            ordered()
            + [
                ok(SHIP_1, status="shipment_in_transit"),
                refused(
                    fixture(
                        "order-cancellation-request", in_reply_to="msg_shipment001"
                    ),
                    "a shipped order requires a return, credit or dispute",
                ),
            ],
        ),
        scenario(
            "invalid-18-fulfillment-moves-backwards",
            "Fulfillment status regressing from shipped to processing",
            "order-acknowledgement-and-fulfillment",
            ordered()
            + [
                ok(
                    fixture("fulfillment-status", {"status": "shipped"}),
                    status="fulfilling",
                    fulfillmentStatus="shipped",
                ),
                refused(
                    fixture(
                        "fulfillment-status",
                        {"status": "processing"},
                        messageId="msg_fulfill002",
                        idempotencyKey="company-b-fulfillment-2",
                        in_reply_to="msg_fulfill001",
                    ),
                    "fulfillment cannot move backwards",
                ),
            ],
        ),
        scenario(
            "invalid-19-over-shipment",
            "Shipping more than was ordered",
            "order-acknowledgement-and-fulfillment",
            ordered()
            + [
                refused(
                    fixture(
                        "shipment-notice-partial",
                        {
                            "lines": [
                                {
                                    "rfqLineId": "line-1",
                                    "quantity": "600",
                                    "unit": "sheet",
                                }
                            ]
                        },
                    ),
                    "cumulative shipped quantity cannot exceed the order",
                )
            ],
        ),
        scenario(
            "invalid-20-goods-receipt-incomplete",
            "A goods receipt that does not account for the whole shipment",
            "order-acknowledgement-and-fulfillment",
            ordered()
            + [
                ok(SHIP_1),
                refused(
                    fixture(
                        "goods-receipt-partial",
                        {
                            "lines": [
                                {
                                    "rfqLineId": "line-1",
                                    "acceptedQuantity": "200",
                                    "rejectedQuantity": "0",
                                    "unit": "sheet",
                                }
                            ]
                        },
                    ),
                    "every shipped quantity must be accepted or rejected",
                ),
            ],
        ),
        scenario(
            "invalid-21-payment-amount-mismatch",
            "A payment intent for less than the invoice",
            "invoice-and-payment-intent-boundary",
            invoiced()
            + [
                refused(
                    fixture("payment-intent", {"amount": "40000.00"}),
                    "a payment intent is for the exact invoice amount",
                )
            ],
        ),
        scenario(
            "invalid-22-settlement-before-capture",
            "Settling a payment that was only authorized",
            "invoice-and-payment-intent-boundary",
            invoiced()
            + [
                ok(INTENT),
                ok(authorized_payment, status="payment_authorized"),
                refused(SETTLED, "only a captured result may be settled"),
            ],
        ),
        scenario(
            "invalid-23-second-open-dispute",
            "Opening a dispute while another is still open",
            "disputes",
            settled()
            + [
                ok(DISPUTE, disputeStatus="open"),
                refused(
                    fixture(
                        "dispute-opened",
                        {"disputeId": "DSP-2026-0002"},
                        messageId="msg_dispute002",
                        idempotencyKey="company-a-dispute-2",
                    ),
                    "ACN 0.1 supports one open dispute per transaction",
                ),
            ],
        ),
        scenario(
            "invalid-24-return-on-supplier-dispute",
            "A return authorization against a dispute the supplier opened",
            "returns-and-credits",
            settled()
            + [
                ok(
                    fixture(
                        "dispute-opened",
                        sender="agent:company-b:sales",
                        recipient="agent:company-a:procurement",
                    ),
                    disputeStatus="open",
                ),
                refused(RMA, "returns follow a buyer-opened dispute"),
            ],
        ),
        scenario(
            "invalid-25-credit-exceeds-invoice",
            "A credit note larger than the invoice it credits",
            "returns-and-credits",
            settled()
            + [
                ok(DISPUTE),
                ok(RMA),
                ok(RETURNED, returnStatus="received"),
                refused(
                    fixture(
                        "credit-note", {"subtotal": "50000.00", "total": "50000.00"}
                    ),
                    "a credit note cannot exceed the invoice",
                ),
            ],
        ),
        scenario(
            "invalid-26-dispute-before-order",
            "Opening a dispute before any purchase order exists",
            "disputes",
            [
                ok(RFQ),
                ok(QUOTE),
                refused(
                    fixture(
                        "dispute-opened",
                        {"againstMessageId": "msg_quote00001"},
                        in_reply_to="msg_quote00001",
                    ),
                    "disputes require an existing purchase order",
                ),
            ],
        ),
    ]


def render(value: dict) -> str:
    return json.dumps(value, indent=2, ensure_ascii=False) + "\n"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)

    built = {item["id"]: deepcopy(item) for item in scenarios()}
    broken = [
        result for result in map(run_scenario, built.values()) if not result.passed
    ]
    for result in broken:
        print(f"{result.id}: " + "; ".join(result.failures), file=sys.stderr)
    if broken:
        return 1

    expected = {f"{id_}.json": render(item) for id_, item in built.items()}
    existing = (
        {path.name: path for path in OUTPUT.glob("*.json")} if OUTPUT.exists() else {}
    )
    if args.check:
        stale = sorted(
            name
            for name in set(expected) | set(existing)
            if name not in existing
            or name not in expected
            or existing[name].read_text(encoding="utf-8") != expected[name]
        )
        for name in stale:
            print(f"stale: {name}", file=sys.stderr)
        return 1 if stale else 0

    OUTPUT.mkdir(parents=True, exist_ok=True)
    for name, path in existing.items():
        if name not in expected:
            path.unlink()
    for name, text in expected.items():
        (OUTPUT / name).write_text(text, encoding="utf-8")
    print(f"wrote {len(expected)} scenarios to {OUTPUT.relative_to(ROOT.parent)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
