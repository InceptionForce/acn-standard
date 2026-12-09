# Transaction execution 0.1

This document is normative. It defines how an implementation decides whether
a well-formed ACN document is *legal* at its point in a transaction, how it
handles retries, and how conformance to those rules is tested.
`procurement-lifecycle.md` states the commercial rules in prose; this document
states the execution model they run in. The reference implementation is
`acn_standard.lifecycle` (state machine) and `acn_standard.ledger`
(submission path).

## Two levels of validity

1. **Document validity.** The envelope and its `document` satisfy the JSON
   Schemas and the per-document rules (totals, decimals, timestamps). An
   implementation MUST reject an invalid document before considering state.
   Tested by `conformance/valid` and `conformance/invalid`.
2. **Sequence validity.** The document is legal given every earlier accepted
   document in the same `transactionId`. Tested by `conformance/sequences`.

A document can be valid at level 1 and still be refused at level 2 — a second
counteroffer before the supplier has answered the first is a well-formed
document sent at the wrong time.

## Transaction state

A transaction is opened by exactly one `request_for_quote`. Its buyer is the
RFQ sender and its supplier is the RFQ recipient; those two agents are the
only participants for the rest of the transaction. Every later document MUST
carry the same `transactionId`.

The transaction has one commercial `status` and four overlays. Overlays are
tracked separately so that, for example, opening a dispute never erases where
the order stands.

| Field | Values |
|---|---|
| `status` | see the status table below |
| `fulfillmentStatus` | `null`, `processing`, `shipped`, `partially_received`, `delivered` |
| `paymentStatus` | `null`, `authorized`, `captured`, `failed` |
| `settlementStatus` | `null`, `settled`, `reversed` |
| `disputeStatus` | `null`, `open`, `resolved` |
| `returnStatus` | `null`, `authorized`, `received`, `credited` |

An implementation MUST be able to report these fields together with
`negotiationRound` (the number of accepted counteroffers). They are the
portable state summary that sequence scenarios assert on.

### Status values

| Status | Meaning | Terminal |
|---|---|---|
| `rfq_open` | RFQ accepted, no quotation yet | no |
| `quoted` | An active quotation exists | no |
| `negotiating` | Buyer counteroffer awaits a revised quotation | no |
| `quote_accepted` | Buyer accepted the active quotation | no |
| `approved` | Approval evidence approved the spend | no |
| `approval_rejected` | Approval evidence refused the spend | yes |
| `cancelled` | Buyer cancelled before ordering | yes |
| `ordered` | Purchase order accepted | no |
| `order_acknowledged` | Supplier accepted the order | no |
| `order_rejected` | Supplier rejected the order | yes |
| `order_cancellation_pending` | A cancellation request awaits the counterparty | no |
| `order_cancelled` | Counterparty accepted the cancellation | yes |
| `fulfilling` | Fulfillment status `processing` or `shipped` | no |
| `shipment_in_transit` | A shipment notice awaits its goods receipt | no |
| `partially_received` | Some, not all, ordered quantity accepted | no |
| `fulfilled` | Delivered, or every ordered quantity accepted | no |
| `invoiced` | Invoice accepted | no |
| `payment_pending` | Payment intent accepted | no |
| `payment_authorized` | Provider authorized the payment | no |
| `payment_captured` | Provider captured the payment | no |
| `payment_failed` | Provider reported failure | yes in 0.1 |
| `settled` | Settlement confirmed | no (dispute/return overlays continue) |
| `settlement_reversed` | Settlement reversed | yes in 0.1 |

### Transition table

"Replies to" is the message that `inReplyTo` MUST identify. Where a document
also carries a reference field (for example `quotationMessageId`), that field
MUST identify the same message.

| Document | Sender → recipient | Allowed when | Replies to | Result |
|---|---|---|---|---|
| `request_for_quote` | buyer → supplier | `transactionId` unused | — | `rfq_open` |
| `quotation` | supplier → buyer | `rfq_open`, `quoted`, `negotiating` | the RFQ; or, when `negotiating`, the latest counteroffer | `quoted` |
| `quotation_counteroffer` | buyer → supplier | `quoted`, round limit not reached | the active quotation | `negotiating` |
| `quotation_acceptance` | buyer → supplier | `quoted`, at or before the quotation's `validUntil` | the active quotation | `quote_accepted` |
| `approval_evidence` | buyer → supplier | `quote_accepted`; `approver` = sender | the acceptance | `approved` / `approval_rejected` |
| `purchase_order` | buyer → supplier | `approved`; uses the accepted quotation | the approval evidence | `ordered` |
| `order_acknowledgement` | supplier → buyer | `ordered` | the purchase order | `order_acknowledged` / `order_rejected` |
| `transaction_cancellation` | buyer → supplier | `rfq_open` … `approved` | the latest lifecycle message | `cancelled` |
| `order_cancellation_request` | either → other | `ordered`, `order_acknowledged`, or `fulfilling` with `processing` | the latest fulfillment status, else acknowledgement, else order | `order_cancellation_pending` |
| `order_cancellation_response` | counterparty → requester | `order_cancellation_pending` | the request | `order_cancelled`, or the exact prior status |
| `fulfillment_status` | supplier → buyer | `order_acknowledged`, `fulfilling`; never regresses | the previous fulfillment status, else the acknowledgement | `fulfilling` / `fulfilled` |
| `shipment_notice` | supplier → buyer | `order_acknowledged`, `partially_received` | the latest goods receipt, else the acknowledgement | `shipment_in_transit` |
| `goods_receipt` | buyer → supplier | `shipment_in_transit`; answers the latest shipment once | that shipment notice | `partially_received` / `fulfilled` |
| `invoice` | supplier → buyer | `fulfilled` | the latest goods receipt, else the latest fulfillment status | `invoiced` |
| `payment_intent` | buyer → supplier | `invoiced`, `payment_pending` | the invoice | `payment_pending` |
| `payment_result` | supplier → buyer | `payment_pending`, `payment_authorized`; `authorized` cannot become `failed` | the latest payment intent | `payment_authorized` / `payment_captured` / `payment_failed` |
| `settlement_confirmation` | supplier → buyer | `payment_captured`, `settled` | the latest payment result | `settled` / `settlement_reversed` |
| `dispute_opened` | either → other | a purchase order exists; no dispute open | the challenged message (`againstMessageId`) | `disputeStatus` = `open` |
| `dispute_resolved` | counterparty → opener | dispute open | the dispute | `disputeStatus` = `resolved` |
| `return_authorization` | supplier → buyer | buyer-opened dispute open | the dispute | `returnStatus` = `authorized` |
| `return_receipt` | supplier → buyer | `returnStatus` = `authorized` | the authorization | `returnStatus` = `received` |
| `credit_note` | supplier → buyer | `returnStatus` = `received`, invoice exists | the return receipt | `returnStatus` = `credited` |

Quantity, currency and amount invariants:

- Every quotation, counteroffer and order line MUST reference an RFQ line,
  keep its unit, and not exceed its quantity. Currency MUST equal the RFQ's.
- Cumulative shipped quantity per line MUST NOT exceed ordered quantity plus
  quantity previously rejected on receipt.
- A goods receipt MUST list exactly the lines of its shipment, with
  `acceptedQuantity + rejectedQuantity` equal to the shipped quantity.
  Cumulative accepted quantity MUST NOT exceed the order.
- Version 0.1 has one invoice per transaction; its total MUST equal the order
  total. Payment intent, payment result and settlement amounts MUST equal the
  invoice total.
- Return lines MUST NOT exceed ordered (authorization) or authorized
  (receipt) quantities. A credit note total MUST NOT exceed the invoice.

### Negotiation bound

An implementation MUST bound the number of counteroffers per transaction.
The default is 20. An implementation using a different bound MUST publish it
as `maxCounteroffers` in `GET /.well-known/acn`. Sequence scenarios do not
depend on the bound.

## Refusal leaves state unchanged

A refused document MUST NOT change any part of the transaction state, consume
an idempotency key, or count toward the negotiation bound. Implementations
SHOULD check every condition before writing any state.

## Concurrent submissions

Two documents for one transaction may arrive at once — at different workers
of one node, or one locally and one from a peer. An implementation MUST apply
them one after the other: a document is evaluated against the state that
includes every document committed before it, never against a state another
writer has since replaced.

The reference implementation counts applied documents in `revision` (the RFQ
makes it 1) and saves a transaction only if the stored revision is the one the
change was read at; otherwise the store raises `StaleTransaction` and the
ledger re-applies the document to the new state. If the document is no
longer legal there, it is refused as if it had arrived second. `revision` is
deterministic, so every node holding a transaction holds the same value.

## Idempotency

The idempotency namespace is `(sender, idempotencyKey)`. The key is bound to
the SHA-256 of the envelope serialized as compact JSON with sorted keys.

- Same key, same payload: the implementation MUST return the current
  transaction status with `duplicate: true` and MUST NOT apply the document
  again.
- Same key, different payload: the implementation MUST refuse the document.
- Two concurrent submissions with the same key MUST resolve to exactly one
  application of the document.

Idempotency is checked after document validity and before sequence validity,
so a retry of an accepted document is acknowledged even though applying it
again would be illegal.

## Order of checks

A conforming implementation evaluates a submission in this logical order:

1. document validity (schema and per-document rules);
2. identity and signature, where the implementation requires the signed
   profile (`security-profile.md`);
3. idempotency;
4. local policy — admission, partner authorization, approvals — where the
   implementation has any;
5. sequence validity;
6. atomic commit of the new state, the idempotency record and the accepted
   event.

The relative order of steps 1, 3, 5 and 6 is normative. Steps 2 and 4 are
implementation-specific and MAY run earlier — ACN Cloud verifies identity and
partner authorization before idempotency, so a retry from a since-suspended
organization is refused rather than acknowledged — but they MUST NOT accept a
document that steps 1, 3 or 5 would refuse.

## Sequence scenarios

`conformance/sequences/*.json` are the executable form of this document. Each
file is one transaction:

```json
{
  "id": "invalid-07-counteroffer-out-of-turn",
  "title": "A second counteroffer before the supplier has answered the first",
  "description": "",
  "specReference": "procurement-lifecycle.md#quotation-negotiation",
  "steps": [
    {"envelope": {"...": "..."}, "expect": {"outcome": "accepted", "state": {"status": "rfq_open"}}},
    {"envelope": {"...": "..."}, "expect": {"outcome": "rejected"}, "reason": "participants must strictly alternate"}
  ]
}
```

An implementation conforms to the transaction-execution profile when, for
every scenario, submitting each step's envelope in order to a fresh
transaction store produces:

- `accepted` — the document is applied;
- `duplicate` — the document is acknowledged as a retry and not re-applied;
- `rejected` — the document is refused and state is unchanged;

and, after each step, every field listed in `expect.state` has the stated
value. `reason` is informative; implementations MUST NOT be required to
produce particular error text. Every envelope in a scenario is individually
valid, so a scenario rejection is always a sequence or idempotency refusal.

Scenario envelopes are unsigned. An implementation that requires the signed
profile runs them with signature verification disabled or with its own test
keys substituted; the expected outcomes do not change.
