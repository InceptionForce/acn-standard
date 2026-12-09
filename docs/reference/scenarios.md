# Sequence scenarios

[Docs home](../README.md) · [Reference](README.md)


A scenario is one transaction: an ordered list of envelopes, each with the
outcome a conforming implementation must produce. They live in
`py/src/acn_standard/conformance/sequences/` and ship inside the package
(`acn_standard.scenarios.scenario_directory()`).

```json
{
  "id": "invalid-07-counteroffer-out-of-turn",
  "title": "A second counteroffer before the supplier has answered the first",
  "description": "",
  "specReference": "procurement-lifecycle.md#quotation-negotiation",
  "steps": [
    {"envelope": {"documentType": "request_for_quote", "...": "..."},
     "expect": {"outcome": "accepted", "state": {"status": "rfq_open"}}},
    {"envelope": {"documentType": "quotation_counteroffer", "...": "..."},
     "expect": {"outcome": "rejected"},
     "reason": "participants must strictly alternate"}
  ]
}
```

| Key | Meaning |
|---|---|
| `expect.outcome` | `accepted` (applied), `duplicate` (acknowledged retry, not applied) or `rejected` (refused) |
| `expect.state` | Fields of the state summary that must hold after the step |
| `reason` | Informative only; implementations need not produce particular error text |

Every envelope in a scenario is individually valid, so a rejection is always
about order or idempotency, never about shape. A rejected step must leave the
state exactly as it was. Scenario envelopes are unsigned; an implementation
that enforces signatures runs them with verification disabled or its own
test keys.

In the flow column, ✗ marks the step that must be rejected and ↺ a retry that
must be acknowledged as a duplicate.

| Scenario | What it proves | Steps | Flow |
|---|---|---|---|
| `invalid-01-quotation-without-rfq` | A quotation for a transaction that was never opened | 1 | ✗ quotation |
| `invalid-02-transaction-id-reused` | A second RFQ reusing an open transactionId | 2 | request_for_quote → ✗ request_for_quote |
| `invalid-03-idempotency-key-reused` | One idempotency key used for two different documents | 3 | request_for_quote → quotation → ✗ quotation |
| `invalid-04-quotation-from-third-party` | A quotation sent by an agent that did not receive the RFQ | 2 | request_for_quote → ✗ quotation |
| `invalid-05-quotation-currency-mismatch` | A quotation in a different currency from the RFQ | 2 | request_for_quote → ✗ quotation |
| `invalid-06-quotation-exceeds-rfq-quantity` | Quoting more than was requested | 2 | request_for_quote → ✗ quotation |
| `invalid-07-counteroffer-out-of-turn` | A second counteroffer before the supplier has answered the first | 4 | request_for_quote → quotation → quotation_counteroffer → ✗ quotation_counteroffer |
| `invalid-08-revision-ignores-counteroffer` | A revised quotation that replies to the RFQ instead of the counteroffer | 4 | request_for_quote → quotation → quotation_counteroffer → ✗ quotation |
| `invalid-09-accept-superseded-quotation` | Accepting the original quotation after it was revised | 5 | request_for_quote → quotation → quotation_counteroffer → quotation → ✗ quotation_acceptance |
| `invalid-10-accept-expired-quotation` | Accepting a quotation after its validUntil | 3 | request_for_quote → quotation → ✗ quotation_acceptance |
| `invalid-11-order-without-approval` | A purchase order with no approval evidence | 4 | request_for_quote → quotation → quotation_acceptance → ✗ purchase_order |
| `invalid-12-order-after-rejected-approval` | Ordering after approval was refused | 5 | request_for_quote → quotation → quotation_acceptance → approval_evidence → ✗ purchase_order |
| `invalid-13-order-exceeds-rfq` | Ordering more than the RFQ requested | 5 | request_for_quote → quotation → quotation_acceptance → approval_evidence → ✗ purchase_order |
| `invalid-14-invoice-before-delivery` | Invoicing an acknowledged but undelivered order | 7 | request_for_quote → quotation → quotation_acceptance → approval_evidence → purchase_order → order_acknowledgement → ✗ invoice |
| `invalid-15-invoice-total-differs-from-order` | An invoice whose total is not the order total | 8 | request_for_quote → quotation → quotation_acceptance → approval_evidence → purchase_order → order_acknowledgement → fulfillment_status → ✗ invoice |
| `invalid-16-transaction-cancellation-after-order` | Using transaction_cancellation once a purchase order exists | 6 | request_for_quote → quotation → quotation_acceptance → approval_evidence → purchase_order → ✗ transaction_cancellation |
| `invalid-17-order-cancellation-after-shipment` | Requesting order cancellation once goods have shipped | 8 | request_for_quote → quotation → quotation_acceptance → approval_evidence → purchase_order → order_acknowledgement → shipment_notice → ✗ order_cancellation_request |
| `invalid-18-fulfillment-moves-backwards` | Fulfillment status regressing from shipped to processing | 8 | request_for_quote → quotation → quotation_acceptance → approval_evidence → purchase_order → order_acknowledgement → fulfillment_status → ✗ fulfillment_status |
| `invalid-19-over-shipment` | Shipping more than was ordered | 7 | request_for_quote → quotation → quotation_acceptance → approval_evidence → purchase_order → order_acknowledgement → ✗ shipment_notice |
| `invalid-20-goods-receipt-incomplete` | A goods receipt that does not account for the whole shipment | 8 | request_for_quote → quotation → quotation_acceptance → approval_evidence → purchase_order → order_acknowledgement → shipment_notice → ✗ goods_receipt |
| `invalid-21-payment-amount-mismatch` | A payment intent for less than the invoice | 9 | request_for_quote → quotation → quotation_acceptance → approval_evidence → purchase_order → order_acknowledgement → fulfillment_status → invoice → ✗ payment_intent |
| `invalid-22-settlement-before-capture` | Settling a payment that was only authorized | 11 | request_for_quote → quotation → quotation_acceptance → approval_evidence → purchase_order → order_acknowledgement → fulfillment_status → invoice → payment_intent → payment_result → ✗ settlement_confirmation |
| `invalid-23-second-open-dispute` | Opening a dispute while another is still open | 13 | request_for_quote → quotation → quotation_acceptance → approval_evidence → purchase_order → order_acknowledgement → fulfillment_status → invoice → payment_intent → payment_result → settlement_confirmation → dispute_opened → ✗ dispute_opened |
| `invalid-24-return-on-supplier-dispute` | A return authorization against a dispute the supplier opened | 13 | request_for_quote → quotation → quotation_acceptance → approval_evidence → purchase_order → order_acknowledgement → fulfillment_status → invoice → payment_intent → payment_result → settlement_confirmation → dispute_opened → ✗ return_authorization |
| `invalid-25-credit-exceeds-invoice` | A credit note larger than the invoice it credits | 15 | request_for_quote → quotation → quotation_acceptance → approval_evidence → purchase_order → order_acknowledgement → fulfillment_status → invoice → payment_intent → payment_result → settlement_confirmation → dispute_opened → return_authorization → return_receipt → ✗ credit_note |
| `invalid-26-dispute-before-order` | Opening a dispute before any purchase order exists | 3 | request_for_quote → quotation → ✗ dispute_opened |
| `valid-01-order-to-settlement` | RFQ through settlement with a single delivery update | 11 | request_for_quote → quotation → quotation_acceptance → approval_evidence → purchase_order → order_acknowledgement → fulfillment_status → invoice → payment_intent → payment_result → settlement_confirmation |
| `valid-02-negotiated-order` | Counteroffer, revised quotation, and an order on the revised terms | 7 | request_for_quote → quotation → quotation_counteroffer → quotation → quotation_acceptance → approval_evidence → purchase_order |
| `valid-03-partial-shipments` | Two shipments, each answered by a goods receipt, then an invoice | 11 | request_for_quote → quotation → quotation_acceptance → approval_evidence → purchase_order → order_acknowledgement → shipment_notice → goods_receipt → shipment_notice → goods_receipt → invoice |
| `valid-04-cancel-before-order` | Buyer cancels after a quotation; the cancellation is terminal | 4 | request_for_quote → quotation → transaction_cancellation → ✗ quotation_acceptance |
| `valid-05-order-cancellation-accepted` | Order cancellation requested and accepted | 9 | request_for_quote → quotation → quotation_acceptance → approval_evidence → purchase_order → order_acknowledgement → order_cancellation_request → order_cancellation_response → ✗ fulfillment_status |
| `valid-06-order-cancellation-rejected` | A rejected cancellation restores the exact prior state | 9 | request_for_quote → quotation → quotation_acceptance → approval_evidence → purchase_order → order_acknowledgement → order_cancellation_request → order_cancellation_response → fulfillment_status |
| `valid-07-payment-failed` | A failed payment result is recorded without settling | 11 | request_for_quote → quotation → quotation_acceptance → approval_evidence → purchase_order → order_acknowledgement → fulfillment_status → invoice → payment_intent → payment_result → ✗ settlement_confirmation |
| `valid-08-dispute-overlay` | A dispute opens and resolves without changing commercial status | 13 | request_for_quote → quotation → quotation_acceptance → approval_evidence → purchase_order → order_acknowledgement → fulfillment_status → invoice → payment_intent → payment_result → settlement_confirmation → dispute_opened → dispute_resolved |
| `valid-09-return-and-credit` | Buyer-opened dispute, return authorization, return receipt, credit note | 15 | request_for_quote → quotation → quotation_acceptance → approval_evidence → purchase_order → order_acknowledgement → fulfillment_status → invoice → payment_intent → payment_result → settlement_confirmation → dispute_opened → return_authorization → return_receipt → credit_note |
| `valid-10-idempotent-retry` | Resending an identical envelope is acknowledged, not re-applied | 5 | request_for_quote → ↺ request_for_quote → quotation → ↺ quotation → ↺ request_for_quote |

The scenarios are generated from the fixtures by
`py/tools/build_sequences.py`, which runs each one against the reference
engine before writing it. Edit the generator, not the JSON:

```bash
python py/tools/build_sequences.py           # regenerate
python py/tools/build_sequences.py --check   # fail if the files are stale (CI runs this via the tests)
```
