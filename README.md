# ACN Standard

ACN Standard is the open, transport-neutral contract for the **Agent Commerce
Network**: the documents independent business agents exchange, the rules
that decide which of those documents are legal at each point in a
transaction, and the conformance suite that lets two implementations prove
they agree. It does not require ACN Cloud, InceptionForce, a particular agent
framework or a particular transport.

| | |
|---|---|
| Wire version | `0.1` (development draft) |
| Python package | [`acn-standard`](https://pypi.org/project/acn-standard/) `0.1.2` |
| TypeScript SDK | `npm/` (not yet published) |
| License | Apache 2.0 |
| Status | Document contract, signing profile and transaction engine implemented. Registry, discovery and node-to-node interfaces not yet specified — see [Roadmap](#roadmap). |

This README is the complete reference. The [`specification/`](specification/)
documents are the normative text it summarizes; where they differ, the
specification wins and this README is a bug.

## Contents

1. [What is open, and what is not yet](#what-is-open-and-what-is-not-yet)
2. [Quick start](#quick-start)
3. [Concepts](#concepts)
4. [The envelope](#the-envelope)
5. [Transaction lifecycle](#transaction-lifecycle)
6. [Document reference](#document-reference) — all 22 document types
7. [Scenarios](#scenarios) — the 36 sequence conformance scenarios
8. [Transaction engine (Python)](#transaction-engine-python)
9. [Security profile](#security-profile)
10. [HTTP endpoints](#http-endpoints)
11. [Errors](#errors)
12. [Extensions](#extensions)
13. [SDKs](#sdks)
14. [Command-line tool](#command-line-tool)
15. [Configuration and environment variables](#configuration-and-environment-variables)
16. [Conformance](#conformance)
17. [Repository layout](#repository-layout)
18. [Development and release](#development-and-release)
19. [Roadmap](#roadmap)
20. [Governance, security and license](#governance-security-and-license)

## What is open, and what is not yet

| Layer | Status in this repository |
|---|---|
| Envelope, identifiers, decimal and time rules | ✅ Specified, schemas, validator |
| 22 commerce document types (RFQ → settlement, negotiation, cancellation, partial fulfillment, disputes, returns, credits) | ✅ Specified, schemas, validator, fixtures |
| **Transaction state machine** — which document is legal when | ✅ Specified ([`transaction-execution.md`](specification/transaction-execution.md)), reference engine (`acn_standard.lifecycle`), 36 sequence scenarios |
| **Idempotent submission** — retries and key reuse | ✅ Specified, reference ledger (`acn_standard.ledger`) |
| Ed25519 signatures and agent operation proofs | ✅ Specified, implemented in both SDKs |
| Version negotiation and problem documents | ✅ Specified |
| A2A 1.0 binding | ✅ Specified, implemented |
| Delivery inbox (claim, lease, acknowledge, reject) | ⚠️ Implemented in the SDKs against ACN Cloud; not yet normative |
| Organization, agent and key registration; key resolution | ❌ Not yet specified |
| Agent and capability discovery | ❌ Not yet specified |
| Partner connections and authorization policy | ❌ Not yet specified |
| Node-to-node communication between independent operators | ❌ Not yet specified |

ACN Cloud, operated by InceptionForce, is one implementation. It depends on
this package for validation, signing and the transaction engine, so it
accepts and refuses documents exactly as any other implementation built on
it would.

## Quick start

### Install

```bash
pip install acn-standard          # Python 3.11+; one dependency: cryptography
```

### Validate a document

```python
import json
from acn_standard import ContractError, validate_envelope

try:
    envelope = validate_envelope(json.loads(payload))
except ContractError as exc:
    print(f"invalid ACN document: {exc}")
```

### Run a transaction locally

The reference ledger needs no server. This runs an RFQ and a quotation
through the same engine ACN Cloud uses:

```python
import json
from acn_standard import (
    InMemoryTransactionStore, TransactionError, TransactionLedger,
    conformance_directory,
)

def fixture(name):
    return json.loads((conformance_directory() / "valid" / f"{name}.json").read_text())

ledger = TransactionLedger(InMemoryTransactionStore())
print(ledger.submit(fixture("request-for-quote")))
# SubmissionResult(transaction_id='txn_purchase0001', message_id='msg_rfq000001', status='rfq_open', duplicate=False)
print(ledger.submit(fixture("quotation")).status)        # quoted
print(ledger.submit(fixture("quotation")).duplicate)     # True — a retry, not re-applied

try:
    ledger.submit(fixture("invoice"))                     # valid document, wrong time
except TransactionError as exc:
    print(exc)                                            # Invoice requires delivered fulfillment
```

### Check conformance

```bash
acn-conformance suite path/to/your/envelopes/   # each envelope well formed?
acn-conformance sequences                       # reference engine passes every scenario
```

To test your own implementation, run the JSON files in
`conformance/valid`, `conformance/invalid` and `conformance/sequences`
through it. See [Conformance](#conformance).

## Concepts

**Organization** — a legal business. `org:company-a`.

**Agent** — software acting for one organization, with declared
capabilities. Identified as `agent:<organization>:<role>`, e.g.
`agent:company-a:procurement`.

**Credential** — a time-bounded Ed25519 public key registered for one agent.
`key:company-a:2026-01`. Private keys never leave the agent.

```json
{"organizationId": "org:company-a", "displayName": "Company A"}
```

```json
{
  "agentId": "agent:company-a:procurement",
  "organizationId": "org:company-a",
  "displayName": "Procurement Agent",
  "capabilities": ["procurement.rfq", "procurement.order"]
}
```

```json
{
  "keyId": "key:company-a:2026-01",
  "algorithm": "Ed25519",
  "publicKey": "<base64url raw 32-byte public key>",
  "notBefore": "2026-08-16T00:00:00Z",
  "expiresAt": "2027-08-16T00:00:00Z"
}
```

Schemas: `schemas/identity/{organization,agent,credential}.schema.json`. How
these are registered and resolved is not yet standardized.

**Transaction** — one commercial exchange between exactly two agents, opened
by a `request_for_quote`. The RFQ sender is the **buyer**, its recipient the
**supplier**. Every later document carries the same `transactionId`.

**Message** — one immutable signed envelope. Identified by `messageId`;
replies point at earlier messages with `inReplyTo`.

### Identifier formats

| Identifier | Pattern | Example |
|---|---|---|
| `messageId`, every `*MessageId` | `^msg_[A-Za-z0-9_-]{8,128}$` | `msg_rfq000001` |
| `transactionId` | `^txn_[A-Za-z0-9_-]{8,128}$` | `txn_purchase0001` |
| `sender`, `recipient`, `approver` | `^agent:[A-Za-z0-9._:-]{3,240}$` | `agent:company-a:procurement` |
| `signature.keyId` | `^key:[A-Za-z0-9._:-]{3,240}$` | `key:company-a:2026-01` |
| `currency` | `^[A-Z]{3}$` (ISO 4217) | `GHS` |
| extension key | `^[a-z0-9]+(?:[.-][a-z0-9]+)+$` | `com.example.tax` |

### Numbers

Quantities and money are **JSON strings** holding non-negative base-10
decimals: `"500"`, `"85.00"`. JSON numbers, exponents, negative zero, `NaN`
and infinity are invalid. Quantities and unit prices allow up to six decimal
places; monetary totals up to two. Totals must be exact:
`lineTotal = quantity × unitPrice`, `total = Σ lineTotal`, and on invoices
and credit notes `total = subtotal + tax`.

### Time

RFC 3339 with an explicit offset, normally `Z`. `expiresAt` must follow
`createdAt`; an RFQ's `responseDeadline` must follow its `createdAt`.

## The envelope

Every message, whatever its type or transport:

```json
{
  "specVersion": "0.1",
  "messageId": "msg_quote00001",
  "transactionId": "txn_purchase0001",
  "documentType": "quotation",
  "sender": "agent:company-b:sales",
  "recipient": "agent:company-a:procurement",
  "createdAt": "2026-08-15T10:30:00Z",
  "expiresAt": "2026-08-16T10:30:00Z",
  "idempotencyKey": "company-b-quote-1",
  "inReplyTo": "msg_rfq000001",
  "extensions": {},
  "document": {},
  "signature": {
    "keyId": "key:company-b:2026-01",
    "algorithm": "Ed25519",
    "createdAt": "2026-08-15T10:30:00Z",
    "value": "<unpadded base64url Ed25519 signature>"
  }
}
```

| Field | Required | Meaning |
|---|---|---|
| `specVersion` | yes | Always `"0.1"`. |
| `messageId` | yes | Globally unique, immutable. |
| `transactionId` | yes | Shared by every message in the transaction. |
| `documentType` | yes | One of the 22 types below; selects the `document` schema. |
| `sender` | yes | The agent that created and signed the message. |
| `recipient` | yes | The intended agent. Must differ from `sender`. |
| `createdAt` | yes | Creation time. |
| `expiresAt` | yes | End of validity; after `createdAt`. |
| `idempotencyKey` | yes | 1–255 chars, unique per sender. See [Idempotency](#idempotency). |
| `inReplyTo` | every type except `request_for_quote` | The message this one answers. The [document reference](#document-reference) says which. |
| `extensions` | no | Namespaced extension objects. See [Extensions](#extensions). |
| `document` | yes | The type-specific payload. |
| `signature` | in the signed profile | See [Security profile](#security-profile). |

Unknown top-level fields are rejected.

## Transaction lifecycle

```text
request_for_quote ─► quotation ─┬─► quotation_acceptance ─► approval_evidence ─► purchase_order
                                │          ▲                       │ rejected → approval_rejected ■
                                └► counteroffer ─► revised quotation
                                   (strictly alternating, bounded)

purchase_order ─► order_acknowledgement ─┬─ rejected → order_rejected ■
                                         ▼
               fulfillment_status (processing → shipped → delivered)
               or  shipment_notice ⇄ goods_receipt  (partial deliveries)
                                         ▼
                                     fulfilled ─► invoice ─► payment_intent ─► payment_result
                                                                               │ failed ■
                                                         captured ─► settlement_confirmation ─► settled

Cancellation:  before an order    transaction_cancellation                                → cancelled ■
               after an order     order_cancellation_request ─► order_cancellation_response → order_cancelled ■
                                  (refused → exact prior status restored)

Overlays (never change status):   dispute_opened ─► dispute_resolved
                                  dispute_opened (buyer) ─► return_authorization ─► return_receipt ─► credit_note
■ = terminal
```

### Status values

| Status | Meaning | Terminal |
|---|---|---|
| `rfq_open` | RFQ accepted, no quotation yet | |
| `quoted` | An active quotation exists | |
| `negotiating` | A buyer counteroffer awaits a revised quotation | |
| `quote_accepted` | Buyer accepted the active quotation | |
| `approved` | Approval evidence approved the spend | |
| `approval_rejected` | Approval evidence refused the spend | ■ |
| `cancelled` | Buyer cancelled before ordering | ■ |
| `ordered` | Purchase order accepted | |
| `order_acknowledged` | Supplier accepted the order | |
| `order_rejected` | Supplier rejected the order | ■ |
| `order_cancellation_pending` | Cancellation request awaits the counterparty | |
| `order_cancelled` | Cancellation accepted | ■ |
| `fulfilling` | Fulfillment `processing` or `shipped` | |
| `shipment_in_transit` | A shipment notice awaits its goods receipt | |
| `partially_received` | Some, not all, ordered quantity accepted | |
| `fulfilled` | Delivered, or all ordered quantity accepted | |
| `invoiced` | Invoice accepted | |
| `payment_pending` | Payment intent accepted | |
| `payment_authorized` | Provider authorized | |
| `payment_captured` | Provider captured | |
| `payment_failed` | Provider failed | ■ |
| `settled` | Settlement confirmed (dispute and return overlays continue) | |
| `settlement_reversed` | Settlement reversed | ■ |

Overlay fields reported alongside `status`: `fulfillmentStatus`,
`paymentStatus`, `settlementStatus`, `disputeStatus` (`open`, `resolved`),
`returnStatus` (`authorized`, `received`, `credited`), and
`negotiationRound`. A refused document never changes any of them.

### Rules that apply to every step

- Only the transaction's two agents participate, in the direction the
  document type requires.
- `inReplyTo` must name the specific earlier message given in the document
  reference; a reference field such as `quotationMessageId` must name the
  same message.
- Lines must reference RFQ lines, keep their unit, and not exceed the RFQ
  quantity. Currency never changes.
- Shipped ≤ ordered + previously rejected; accepted ≤ ordered; each goods
  receipt accounts for every unit of its shipment.
- One invoice per transaction in 0.1, equal to the order total. Payment and
  settlement amounts equal the invoice.
- At most one open dispute. Returns require a buyer-opened dispute. A credit
  note never exceeds the invoice.
- Negotiation is bounded: 20 counteroffers by default. An implementation with
  a different bound publishes `maxCounteroffers` in `/.well-known/acn`.

### Idempotency

Scoped to `(sender, idempotencyKey)` and bound to the SHA-256 of the envelope
as compact, key-sorted JSON.

| Situation | Result |
|---|---|
| Same key, identical envelope | Current status returned with `duplicate: true`; nothing re-applied |
| Same key, different envelope | Refused |
| Two concurrent submissions, same key | Exactly one is applied; the other gets `duplicate: true` |

Idempotency is checked before the state machine, so a retry of an accepted
document is acknowledged even though applying it again would be illegal.

## Document reference

Each section lists who sends the document, when it is allowed, what
`inReplyTo` must point at, the resulting state, every field, and a complete
`document` example. Each example is the `document` member of the
corresponding file in `py/src/acn_standard/conformance/valid/`; a test keeps
them identical. The "ACN Cloud capability" row is the capability an agent
must hold to send that type on an ACN Cloud network — capability names are
not yet standardized.

### 1. `request_for_quote`

Ask a supplier to price one or more lines.

| | |
|---|---|
| Sender → recipient | buyer → supplier |
| Allowed when | the `transactionId` is unused |
| `inReplyTo` | — |
| Result | opens the transaction: `rfq_open` |
| ACN Cloud capability | `procurement.rfq` |

| Field | Required | Format |
|---|---|---|
| `currency` | yes | ISO 4217 currency code |
| `deliveryLocation` | yes | text, 1–500 chars |
| `responseDeadline` | yes | RFC 3339 timestamp with offset |
| `items` | yes | array, 1–500 items |
| `items[].lineId` | yes | text, 1–128 chars |
| `items[].sku` | no | text, 1–128 chars |
| `items[].description` | yes | text, 1–500 chars |
| `items[].quantity` | yes | decimal string |
| `items[].unit` | yes | text, 1–32 chars |
| `items[].specifications` | no | object (free-form key/value) |

<!-- fixture: request-for-quote -->
```json
{
  "currency": "GHS",
  "deliveryLocation": "Accra, GH",
  "responseDeadline": "2026-08-15T18:00:00Z",
  "items": [
    {
      "lineId": "line-1",
      "sku": "PPGL-0.45-BLUE",
      "description": "Blue 0.45mm PPGL roofing sheets",
      "quantity": "500",
      "unit": "sheet",
      "specifications": {
        "colour": "blue",
        "thicknessMm": "0.45"
      }
    }
  ]
}
```

### 2. `quotation`

Offer priced lines with a validity window. Also used for a revised quotation during negotiation.

| | |
|---|---|
| Sender → recipient | supplier → buyer |
| Allowed when | `rfq_open`, `quoted` or `negotiating` |
| `inReplyTo` | the RFQ; when `negotiating`, the latest counteroffer |
| Result | `quoted`; becomes the active quotation |
| ACN Cloud capability | `procurement.quotation` |

| Field | Required | Format |
|---|---|---|
| `currency` | yes | ISO 4217 currency code |
| `validUntil` | yes | RFC 3339 timestamp with offset |
| `lines` | yes | array, 1–500 items |
| `lines[].rfqLineId` | yes | text, 1–128 chars |
| `lines[].quantity` | yes | decimal string |
| `lines[].unit` | yes | text, 1–32 chars |
| `lines[].unitPrice` | yes | decimal string |
| `lines[].lineTotal` | yes | decimal string |
| `total` | yes | decimal string |
| `paymentTerms` | no | text, 0–500 chars |
| `deliveryTerms` | no | text, 0–500 chars |

<!-- fixture: quotation -->
```json
{
  "currency": "GHS",
  "validUntil": "2026-08-16T08:00:00Z",
  "lines": [
    {
      "rfqLineId": "line-1",
      "quantity": "500",
      "unit": "sheet",
      "unitPrice": "85.00",
      "lineTotal": "42500.00"
    }
  ],
  "total": "42500.00",
  "paymentTerms": "30% deposit, balance on delivery",
  "deliveryTerms": "Delivered to Accra within 2 business days"
}
```

### 3. `quotation_counteroffer`

Propose different prices or terms for the active quotation.

| | |
|---|---|
| Sender → recipient | buyer → supplier |
| Allowed when | `quoted`, and fewer than the negotiation bound (default 20) counteroffers so far |
| `inReplyTo` | the active quotation (also `quotationMessageId`) |
| Result | `negotiating`; `negotiationRound` + 1 |
| ACN Cloud capability | `procurement.counteroffer` |

| Field | Required | Format |
|---|---|---|
| `quotationMessageId` | yes | message id `msg_…` |
| `currency` | yes | ISO 4217 currency code |
| `validUntil` | yes | RFC 3339 timestamp with offset |
| `lines` | yes | array, 1–500 items |
| `lines[].rfqLineId` | yes | text, 1–128 chars |
| `lines[].quantity` | yes | decimal string |
| `lines[].unit` | yes | text, 1–32 chars |
| `lines[].unitPrice` | yes | decimal string |
| `lines[].lineTotal` | yes | decimal string |
| `total` | yes | decimal string |
| `paymentTerms` | no | text, 0–500 chars |
| `deliveryTerms` | no | text, 0–500 chars |
| `reason` | no | text, 0–500 chars |

<!-- fixture: quotation-counteroffer -->
```json
{
  "quotationMessageId": "msg_quote00001",
  "currency": "GHS",
  "validUntil": "2026-08-16T09:00:00Z",
  "lines": [
    {
      "rfqLineId": "line-1",
      "quantity": "500",
      "unit": "sheet",
      "unitPrice": "80.00",
      "lineTotal": "40000.00"
    }
  ],
  "total": "40000.00",
  "paymentTerms": "30% deposit, balance on delivery",
  "deliveryTerms": "Delivered to Accra within 2 business days",
  "reason": "Volume pricing request"
}
```

### 4. `quotation_acceptance`

Select the active quotation.

| | |
|---|---|
| Sender → recipient | buyer → supplier |
| Allowed when | `quoted`, at or before the quotation's `validUntil` |
| `inReplyTo` | the active quotation (also `quotationMessageId`) |
| Result | `quote_accepted` |
| ACN Cloud capability | `procurement.accept` |

| Field | Required | Format |
|---|---|---|
| `quotationMessageId` | yes | message id `msg_…` |

<!-- fixture: quotation-acceptance -->
```json
{
  "quotationMessageId": "msg_quote00001"
}
```

### 5. `approval_evidence`

Record the buyer's internal approval decision for the spend.

| | |
|---|---|
| Sender → recipient | buyer → supplier |
| Allowed when | `quote_accepted`; `approver` must equal the sender |
| `inReplyTo` | the acceptance (also `acceptanceMessageId`) |
| Result | `approved`, or terminal `approval_rejected` (`reason` required) |
| ACN Cloud capability | `procurement.approve` |

| Field | Required | Format |
|---|---|---|
| `acceptanceMessageId` | yes | text |
| `evidenceId` | yes | text |
| `policyId` | yes | text |
| `decision` | yes | `"approved"` \| `"rejected"` |
| `decidedAt` | yes | RFC 3339 timestamp with offset |
| `approver` | yes | text |
| `reason` | no | text |

<!-- fixture: approval-evidence -->
```json
{
  "acceptanceMessageId": "msg_accept0001",
  "evidenceId": "APR-2026-0001",
  "policyId": "purchase-over-10000-v1",
  "decision": "approved",
  "decidedAt": "2026-08-15T11:04:00Z",
  "approver": "agent:company-a:procurement"
}
```

### 6. `purchase_order`

The binding order, on the accepted quotation's terms.

| | |
|---|---|
| Sender → recipient | buyer → supplier |
| Allowed when | `approved`; `quotationMessageId` = accepted quotation; lines within the RFQ |
| `inReplyTo` | the approval evidence |
| Result | `ordered` |
| ACN Cloud capability | `procurement.order` |

| Field | Required | Format |
|---|---|---|
| `orderNumber` | yes | text, 1–128 chars |
| `quotationMessageId` | yes | message id `msg_…` |
| `currency` | yes | ISO 4217 currency code |
| `deliveryLocation` | yes | text, 1–500 chars |
| `lines` | yes | array, 1–500 items |
| `lines[].rfqLineId` | yes | text, 1–128 chars |
| `lines[].quantity` | yes | decimal string |
| `lines[].unit` | yes | text, 1–32 chars |
| `lines[].unitPrice` | yes | decimal string |
| `lines[].lineTotal` | yes | decimal string |
| `total` | yes | decimal string |

<!-- fixture: purchase-order -->
```json
{
  "orderNumber": "PO-2026-0001",
  "quotationMessageId": "msg_quote00001",
  "currency": "GHS",
  "deliveryLocation": "Accra, GH",
  "lines": [
    {
      "rfqLineId": "line-1",
      "quantity": "500",
      "unit": "sheet",
      "unitPrice": "85.00",
      "lineTotal": "42500.00"
    }
  ],
  "total": "42500.00"
}
```

### 7. `order_acknowledgement`

Supplier accepts or rejects the order.

| | |
|---|---|
| Sender → recipient | supplier → buyer |
| Allowed when | `ordered`; same `orderNumber` |
| `inReplyTo` | the purchase order (also `purchaseOrderMessageId`) |
| Result | `order_acknowledged`, or terminal `order_rejected` |
| ACN Cloud capability | `sales.order_acknowledge` |

| Field | Required | Format |
|---|---|---|
| `purchaseOrderMessageId` | yes | message id `msg_…` |
| `orderNumber` | yes | text, 1–128 chars |
| `accepted` | yes | boolean |
| `expectedDeliveryAt` | no | RFC 3339 timestamp with offset |
| `rejectionReason` | no | text, 1–500 chars |

<!-- fixture: order-acknowledgement -->
```json
{
  "purchaseOrderMessageId": "msg_order00001",
  "orderNumber": "PO-2026-0001",
  "accepted": true,
  "expectedDeliveryAt": "2026-08-18T16:00:00Z"
}
```

### 8. `transaction_cancellation`

Buyer ends a transaction before any order exists.

| | |
|---|---|
| Sender → recipient | buyer → supplier |
| Allowed when | `rfq_open` through `approved` |
| `inReplyTo` | the latest lifecycle message (also `againstMessageId`) |
| Result | terminal `cancelled` |
| ACN Cloud capability | `procurement.cancel` |

| Field | Required | Format |
|---|---|---|
| `againstMessageId` | yes | message id `msg_…` |
| `reason` | yes | text, 1–500 chars |
| `cancelledAt` | yes | RFC 3339 timestamp with offset |

<!-- fixture: transaction-cancellation -->
```json
{
  "againstMessageId": "msg_quote00001",
  "reason": "Requirements changed",
  "cancelledAt": "2026-08-15T10:45:00Z"
}
```

### 9. `order_cancellation_request`

Either party asks to cancel an order.

| | |
|---|---|
| Sender → recipient | either → the other |
| Allowed when | `ordered`, `order_acknowledged`, or `fulfilling` while only `processing` |
| `inReplyTo` | the latest fulfillment status, else the acknowledgement, else the order |
| Result | `order_cancellation_pending` |
| ACN Cloud capability | `orders.cancel.request` |

| Field | Required | Format |
|---|---|---|
| `purchaseOrderMessageId` | yes | message id `msg_…` |
| `orderNumber` | yes | text, 1–128 chars |
| `reason` | yes | text, 1–500 chars |
| `requestedAt` | yes | RFC 3339 timestamp with offset |

<!-- fixture: order-cancellation-request -->
```json
{
  "purchaseOrderMessageId": "msg_order00001",
  "orderNumber": "PO-2026-0001",
  "reason": "Project deferred",
  "requestedAt": "2026-08-15T12:30:00Z"
}
```

### 10. `order_cancellation_response`

The counterparty accepts or refuses the cancellation.

| | |
|---|---|
| Sender → recipient | counterparty → requester |
| Allowed when | `order_cancellation_pending` |
| `inReplyTo` | the request (also `cancellationRequestMessageId`) |
| Result | terminal `order_cancelled`, or the exact prior status (`rejectionReason` required) |
| ACN Cloud capability | `orders.cancel.respond` |

| Field | Required | Format |
|---|---|---|
| `cancellationRequestMessageId` | yes | message id `msg_…` |
| `orderNumber` | yes | text, 1–128 chars |
| `accepted` | yes | boolean |
| `decidedAt` | yes | RFC 3339 timestamp with offset |
| `rejectionReason` | no | text, 1–500 chars |

<!-- fixture: order-cancellation-response -->
```json
{
  "cancellationRequestMessageId": "msg_cancel_req1",
  "orderNumber": "PO-2026-0001",
  "accepted": true,
  "decidedAt": "2026-08-15T12:45:00Z"
}
```

### 11. `fulfillment_status`

Coarse progress: `processing` → `shipped` → `delivered`; never backwards.

| | |
|---|---|
| Sender → recipient | supplier → buyer |
| Allowed when | `order_acknowledged` or `fulfilling` |
| `inReplyTo` | the previous fulfillment status, else the acknowledgement |
| Result | `fulfilling`, or `fulfilled` when `delivered` |
| ACN Cloud capability | `sales.fulfillment` |

| Field | Required | Format |
|---|---|---|
| `purchaseOrderMessageId` | yes | message id `msg_…` |
| `orderNumber` | yes | text, 1–128 chars |
| `status` | yes | `"processing"` \| `"shipped"` \| `"delivered"` |
| `occurredAt` | yes | RFC 3339 timestamp with offset |
| `trackingReference` | no | text, 1–500 chars |
| `note` | no | text, 1–500 chars |

<!-- fixture: fulfillment-status -->
```json
{
  "purchaseOrderMessageId": "msg_order00001",
  "orderNumber": "PO-2026-0001",
  "status": "delivered",
  "occurredAt": "2026-08-18T15:45:00Z",
  "trackingReference": "SHIP-GH-0001"
}
```

### 12. `shipment_notice`

Declare exact quantities shipped in one consignment.

| | |
|---|---|
| Sender → recipient | supplier → buyer |
| Allowed when | `order_acknowledged` or `partially_received`; cumulative shipped ≤ ordered + previously rejected |
| `inReplyTo` | the latest goods receipt, else the acknowledgement |
| Result | `shipment_in_transit` |
| ACN Cloud capability | `logistics.shipment.notice` |

| Field | Required | Format |
|---|---|---|
| `shipmentId` | yes | text, 1–128 chars |
| `purchaseOrderMessageId` | yes | message id `msg_…` |
| `orderNumber` | yes | text, 1–128 chars |
| `shippedAt` | yes | RFC 3339 timestamp with offset |
| `carrier` | no | text, 0–128 chars |
| `trackingReference` | no | text, 0–128 chars |
| `lines` | yes | array, 1–500 items |
| `lines[].rfqLineId` | yes | text, 1–128 chars |
| `lines[].quantity` | yes | decimal string |
| `lines[].unit` | yes | text, 1–32 chars |

<!-- fixture: shipment-notice-partial -->
```json
{
  "shipmentId": "SHIP-001",
  "purchaseOrderMessageId": "msg_order00001",
  "orderNumber": "PO-2026-0001",
  "shippedAt": "2026-08-17T07:45:00Z",
  "carrier": "ACN Freight",
  "trackingReference": "TRACK-001",
  "lines": [
    {
      "rfqLineId": "line-1",
      "quantity": "300",
      "unit": "sheet"
    }
  ]
}
```

### 13. `goods_receipt`

Buyer accepts or rejects every shipped quantity of the latest shipment.

| | |
|---|---|
| Sender → recipient | buyer → supplier |
| Allowed when | `shipment_in_transit`; one receipt per shipment; accepted + rejected = shipped per line |
| `inReplyTo` | the shipment notice (also `shipmentNoticeMessageId`) |
| Result | `partially_received`, or `fulfilled` once accepted quantities equal the order |
| ACN Cloud capability | `procurement.goods.receive` |

| Field | Required | Format |
|---|---|---|
| `receiptId` | yes | text, 1–128 chars |
| `shipmentNoticeMessageId` | yes | message id `msg_…` |
| `orderNumber` | yes | text, 1–128 chars |
| `receivedAt` | yes | RFC 3339 timestamp with offset |
| `note` | no | text, 0–500 chars |
| `lines` | yes | array, 1–500 items |
| `lines[].rfqLineId` | yes | text, 1–128 chars |
| `lines[].acceptedQuantity` | yes | decimal string |
| `lines[].rejectedQuantity` | yes | decimal string |
| `lines[].unit` | yes | text, 1–32 chars |
| `lines[].rejectionReason` | no | text, 0–500 chars |

<!-- fixture: goods-receipt-partial -->
```json
{
  "receiptId": "RECEIPT-001",
  "shipmentNoticeMessageId": "msg_shipment001",
  "orderNumber": "PO-2026-0001",
  "receivedAt": "2026-08-17T15:45:00Z",
  "lines": [
    {
      "rfqLineId": "line-1",
      "acceptedQuantity": "300",
      "rejectedQuantity": "0",
      "unit": "sheet"
    }
  ]
}
```

### 14. `invoice`

Amount due for the delivered order. One per transaction in 0.1.

| | |
|---|---|
| Sender → recipient | supplier → buyer |
| Allowed when | `fulfilled`; currency and `total` equal the order; `total = subtotal + tax` |
| `inReplyTo` | the latest goods receipt, else the latest fulfillment status |
| Result | `invoiced` |
| ACN Cloud capability | `billing.invoice` |

| Field | Required | Format |
|---|---|---|
| `invoiceNumber` | yes | text, 1–128 chars |
| `purchaseOrderMessageId` | yes | message id `msg_…` |
| `currency` | yes | ISO 4217 currency code |
| `subtotal` | yes | decimal string |
| `tax` | yes | decimal string |
| `total` | yes | decimal string |
| `dueAt` | yes | RFC 3339 timestamp with offset |

<!-- fixture: invoice -->
```json
{
  "invoiceNumber": "INV-2026-0001",
  "purchaseOrderMessageId": "msg_order00001",
  "currency": "GHS",
  "subtotal": "42500.00",
  "tax": "0.00",
  "total": "42500.00",
  "dueAt": "2026-09-17T16:10:00Z"
}
```

### 15. `payment_intent`

Buyer requests payment orchestration. Records intent only — no money has moved.

| | |
|---|---|
| Sender → recipient | buyer → supplier |
| Allowed when | `invoiced` or `payment_pending`; `amount` = invoice total |
| `inReplyTo` | the invoice (also `invoiceMessageId`) |
| Result | `payment_pending` |
| ACN Cloud capability | `payments.intent` |

| Field | Required | Format |
|---|---|---|
| `invoiceMessageId` | yes | message id `msg_…` |
| `currency` | yes | ISO 4217 currency code |
| `amount` | yes | decimal string |
| `intentReference` | yes | text, 1–128 chars |
| `paymentMethod` | no | text, 1–128 chars |
| `provider` | no | text, 1–128 chars |

<!-- fixture: payment-intent -->
```json
{
  "invoiceMessageId": "msg_invoice001",
  "currency": "GHS",
  "amount": "42500.00",
  "intentReference": "PAYINT-2026-0001",
  "paymentMethod": "bank_transfer",
  "provider": "example-provider"
}
```

### 16. `payment_result`

Provider outcome: `authorized`, `captured` or `failed` (`failureReason` required).

| | |
|---|---|
| Sender → recipient | supplier → buyer |
| Allowed when | `payment_pending` or `payment_authorized`; an authorized payment cannot become `failed` |
| `inReplyTo` | the latest payment intent (also `paymentIntentMessageId`) |
| Result | `payment_authorized`, `payment_captured` or terminal `payment_failed` |
| ACN Cloud capability | `payments.result` |

| Field | Required | Format |
|---|---|---|
| `paymentIntentMessageId` | yes | text |
| `resultReference` | yes | text |
| `status` | yes | `"authorized"` \| `"captured"` \| `"failed"` |
| `currency` | yes | text |
| `amount` | yes | decimal string |
| `occurredAt` | yes | RFC 3339 timestamp with offset |
| `provider` | yes | text |
| `failureReason` | no | text |

<!-- fixture: payment-result -->
```json
{
  "paymentIntentMessageId": "msg_payment001",
  "resultReference": "PAYRES-2026-0001",
  "status": "captured",
  "currency": "GHS",
  "amount": "42500.00",
  "occurredAt": "2026-08-18T16:29:00Z",
  "provider": "example-provider"
}
```

### 17. `settlement_confirmation`

Final settlement or reversal of a captured payment.

| | |
|---|---|
| Sender → recipient | supplier → buyer |
| Allowed when | `payment_captured` or `settled`; amount = invoice total |
| `inReplyTo` | the latest payment result (also `paymentResultMessageId`) |
| Result | `settled`, or terminal `settlement_reversed` |
| ACN Cloud capability | `payments.settlement` |

| Field | Required | Format |
|---|---|---|
| `paymentResultMessageId` | yes | text |
| `settlementReference` | yes | text |
| `status` | yes | `"settled"` \| `"reversed"` |
| `currency` | yes | text |
| `amount` | yes | decimal string |
| `occurredAt` | yes | RFC 3339 timestamp with offset |
| `reason` | no | text |

<!-- fixture: settlement-confirmation -->
```json
{
  "paymentResultMessageId": "msg_payresult01",
  "settlementReference": "SETTLE-2026-0001",
  "status": "settled",
  "currency": "GHS",
  "amount": "42500.00",
  "occurredAt": "2026-08-19T09:55:00Z"
}
```

### 18. `dispute_opened`

Open a case against any lifecycle message without erasing commercial state.

| | |
|---|---|
| Sender → recipient | either → the other |
| Allowed when | a purchase order exists and no dispute is open |
| `inReplyTo` | the challenged message (also `againstMessageId`) |
| Result | `disputeStatus` = `open`; `status` unchanged |
| ACN Cloud capability | `disputes.open` |

| Field | Required | Format |
|---|---|---|
| `disputeId` | yes | text |
| `againstMessageId` | yes | text |
| `category` | yes | `"quantity"` \| `"quality"` \| `"delivery"` \| `"invoice"` \| `"payment"` \| `"other"` |
| `description` | yes | text |
| `currency` | no | text |
| `amount` | no | decimal string |

<!-- fixture: dispute-opened -->
```json
{
  "disputeId": "DSP-2026-0001",
  "againstMessageId": "msg_settle0001",
  "category": "payment",
  "description": "Settlement amount requires review",
  "currency": "GHS",
  "amount": "42500.00"
}
```

### 19. `dispute_resolved`

Close the open dispute.

| | |
|---|---|
| Sender → recipient | counterparty → opener |
| Allowed when | a dispute is open |
| `inReplyTo` | the dispute (also `disputeMessageId`) |
| Result | `disputeStatus` = `resolved` |
| ACN Cloud capability | `disputes.resolve` |

| Field | Required | Format |
|---|---|---|
| `disputeId` | yes | text |
| `disputeMessageId` | yes | text |
| `resolution` | yes | `"accepted"` \| `"rejected"` \| `"partial"` \| `"withdrawn"` |
| `resolvedAt` | yes | RFC 3339 timestamp with offset |
| `note` | no | text |
| `agreedAmount` | no | text |
| `currency` | no | text |

<!-- fixture: dispute-resolved -->
```json
{
  "disputeId": "DSP-2026-0001",
  "disputeMessageId": "msg_dispute001",
  "resolution": "accepted",
  "resolvedAt": "2026-08-20T11:55:00Z",
  "note": "Settlement confirmed"
}
```

### 20. `return_authorization`

Supplier authorizes goods to be returned.

| | |
|---|---|
| Sender → recipient | supplier → buyer |
| Allowed when | a buyer-opened dispute is open; lines ≤ ordered |
| `inReplyTo` | the dispute (also `disputeMessageId`) |
| Result | `returnStatus` = `authorized` |
| ACN Cloud capability | `returns.authorize` |

| Field | Required | Format |
|---|---|---|
| `authorizationId` | yes | text, 1–128 chars |
| `disputeMessageId` | yes | message id `msg_…` |
| `orderNumber` | yes | text, 1–128 chars |
| `expiresAt` | yes | RFC 3339 timestamp with offset |
| `instructions` | no | text, 1–1000 chars |
| `lines` | yes | array, 1–500 items |
| `lines[].rfqLineId` | yes | text, 1–128 chars |
| `lines[].quantity` | yes | decimal string |
| `lines[].unit` | yes | text, 1–32 chars |
| `lines[].reason` | no | text, 1–500 chars |

<!-- fixture: return-authorization -->
```json
{
  "authorizationId": "RMA-2026-0001",
  "disputeMessageId": "msg_dispute001",
  "orderNumber": "PO-2026-0001",
  "expiresAt": "2026-08-27T13:00:00Z",
  "instructions": "Return to the Accra warehouse",
  "lines": [
    {
      "rfqLineId": "line-1",
      "quantity": "100",
      "unit": "sheet",
      "reason": "Damaged in transit"
    }
  ]
}
```

### 21. `return_receipt`

Supplier confirms the returned goods arrived.

| | |
|---|---|
| Sender → recipient | supplier → buyer |
| Allowed when | `returnStatus` = `authorized`; lines ≤ authorized |
| `inReplyTo` | the authorization (also `authorizationMessageId`) |
| Result | `returnStatus` = `received` |
| ACN Cloud capability | `returns.receive` |

| Field | Required | Format |
|---|---|---|
| `receiptId` | yes | text, 1–128 chars |
| `authorizationMessageId` | yes | message id `msg_…` |
| `receivedAt` | yes | RFC 3339 timestamp with offset |
| `note` | no | text, 1–500 chars |
| `lines` | yes | array, 1–500 items |
| `lines[].rfqLineId` | yes | text, 1–128 chars |
| `lines[].quantity` | yes | decimal string |
| `lines[].unit` | yes | text, 1–32 chars |
| `lines[].reason` | no | text, 1–500 chars |

<!-- fixture: return-receipt -->
```json
{
  "receiptId": "RETURN-2026-0001",
  "authorizationMessageId": "msg_returnauth01",
  "receivedAt": "2026-08-22T12:30:00Z",
  "lines": [
    {
      "rfqLineId": "line-1",
      "quantity": "100",
      "unit": "sheet"
    }
  ]
}
```

### 22. `credit_note`

Credit against the invoice for returned goods.

| | |
|---|---|
| Sender → recipient | supplier → buyer |
| Allowed when | `returnStatus` = `received` and an invoice exists; total ≤ invoice |
| `inReplyTo` | the return receipt (also `returnReceiptMessageId`, `invoiceMessageId`) |
| Result | `returnStatus` = `credited` |
| ACN Cloud capability | `billing.credit_note` |

| Field | Required | Format |
|---|---|---|
| `creditNoteNumber` | yes | text, 1–128 chars |
| `invoiceMessageId` | yes | message id `msg_…` |
| `returnReceiptMessageId` | yes | message id `msg_…` |
| `currency` | yes | ISO 4217 currency code |
| `subtotal` | yes | decimal string |
| `tax` | yes | decimal string |
| `total` | yes | decimal string |
| `issuedAt` | yes | RFC 3339 timestamp with offset |
| `reason` | no | text, 1–500 chars |

<!-- fixture: credit-note -->
```json
{
  "creditNoteNumber": "CN-2026-0001",
  "invoiceMessageId": "msg_invoice001",
  "returnReceiptMessageId": "msg_returnrecv01",
  "currency": "GHS",
  "subtotal": "4250.00",
  "tax": "0.00",
  "total": "4250.00",
  "issuedAt": "2026-08-22T13:55:00Z",
  "reason": "Returned damaged goods"
}
```

### Other examples in the corpus

| File | Shows |
|---|---|
| `revised-quotation.json` | A quotation that replies to a counteroffer |
| `shipment-notice-final.json`, `goods-receipt-final.json` | The second shipment and its receipt |
| `payment-intent-approved.json` | `payment_intent` carrying the `acn.finance` extension |

Every invalid fixture in `conformance/invalid/` is a document that breaks a
per-document rule: `quotation-total-mismatch`, `counteroffer-wrong-total`,
`invoice-total-mismatch`, `credit-note-wrong-total`,
`goods-receipt-empty-quantities`, `order-cancellation-rejected-without-reason`.

## Scenarios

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

## Transaction engine (Python)

### `acn_standard.lifecycle`

```python
from acn_standard import CommerceTransaction, TransactionError, apply_envelope, transaction_state, validate_envelope

transaction = apply_envelope(None, validate_envelope(rfq))         # opens: status "rfq_open"
apply_envelope(transaction, validate_envelope(quotation))          # mutates in place: "quoted"
transaction_state(transaction)
# {'status': 'quoted', 'negotiationRound': 0, 'fulfillmentStatus': None, 'paymentStatus': None,
#  'settlementStatus': None, 'disputeStatus': None, 'returnStatus': None}
```

| Name | Purpose |
|---|---|
| `CommerceTransaction` | Dataclass holding the full transaction state; one `apply_<document_type>` method per type, plus `apply(envelope)` to dispatch. |
| `apply_envelope(transaction, envelope)` | Opens a transaction from an RFQ (`transaction` is `None`) or advances it. Raises `TransactionError` if illegal. |
| `transaction_state(transaction)` | The portable state summary scenarios assert on. |
| `STATUSES` | Every value `status` can take. |
| `TransactionError` | The document is well formed but illegal now. |
| `CommerceTransaction.MAX_COUNTEROFFERS` | Negotiation bound, default `DEFAULT_MAX_COUNTEROFFERS` (20). Override on a subclass. |

```python
class StrictTransaction(CommerceTransaction):
    __slots__ = ()
    MAX_COUNTEROFFERS = 5        # publish as maxCounteroffers in /.well-known/acn
```

### `acn_standard.ledger`

The full submission path: validate → deduplicate → governance → apply →
commit.

```python
from acn_standard import InMemoryTransactionStore, TransactionLedger

class PartnerPolicy:
    def check(self, envelope):
        if not connected(envelope.sender, envelope.recipient):
            raise PermissionError("organizations are not connected")
        return {"decision": "connected-partners"}       # recorded on the accepted event

ledger = TransactionLedger(InMemoryTransactionStore(), governance=PartnerPolicy())
result = ledger.submit(wire_envelope)    # SubmissionResult(transaction_id, message_id, status, duplicate)
```

| Name | Purpose |
|---|---|
| `TransactionLedger(store, governance=None)` | `submit(wire_value) -> SubmissionResult`. Raises `ContractError` (malformed), `TransactionError` (illegal or key reuse), or whatever the governance hook raises. |
| `SubmissionResult` | `transaction_id`, `message_id`, `status`, `duplicate`. |
| `TransactionStore` | Protocol: `get`, `idempotency_hash`, `commit`. Implement it for your database. `commit` must store the transaction, the idempotency record and the event atomically, and raise `StoreConflict` when a concurrent commit wins a uniqueness constraint. |
| `InMemoryTransactionStore` | Reference store for tests and single-process nodes. Exposes `events` and `envelopes`. |
| `StoreConflict` | Raised by a store on a lost race; the ledger turns it into a duplicate or a refusal. |
| `payload_hash(wire_value)` | The SHA-256 an idempotency key is bound to. |

The accepted event a store receives:

```json
{
  "eventType": "acn.quotation.accepted",
  "transactionId": "txn_purchase0001",
  "messageId": "msg_quote00001",
  "sender": "agent:company-b:sales",
  "recipient": "agent:company-a:procurement",
  "payloadHash": "<sha256 hex>",
  "governanceDecision": "connected-partners"
}
```

### `acn_standard.scenarios`

| Name | Purpose |
|---|---|
| `load_scenarios(directory=None)` | Load scenario JSON (default: the bundled set). |
| `run_scenario(scenario, ledger_factory=None)` | Run one; returns `ScenarioResult(id, passed, failures)`. |
| `run_scenarios(scenarios=None, ledger_factory=None)` | Run many. |

`ledger_factory` lets you run the scenarios against your own store or
governance hook: `run_scenarios(ledger_factory=lambda: TransactionLedger(MyStore()))`.

## Security profile

Normative text: [`security-profile.md`](specification/security-profile.md).

### Signing an envelope

1. Remove the top-level `signature` member.
2. Serialize as UTF-8 JSON with keys sorted by code point and compact
   separators (`,` and `:`, no whitespace).
3. Sign those bytes with the sender agent's Ed25519 private key.
4. Add `signature` with `keyId`, `algorithm: "Ed25519"`, `createdAt`, and
   the 64-byte signature as unpadded base64url in `value`.

```python
from acn_standard import build_envelope, generate_ed25519_keypair, signed_envelope

private_key, public_key = generate_ed25519_keypair()      # raw bytes; register public_key
envelope = build_envelope(
    document_type="request_for_quote",
    sender="agent:company-a:procurement",
    recipient="agent:company-b:sales",
    document={...},
)
signed = signed_envelope(envelope, private_key, "key:company-a:2026-01")
```

### Verifying

A verifier must check that the organization, agent and credential are active;
that the key belongs to the `sender`; that the key is inside its validity
window; that `signature.createdAt` is within the allowed clock skew (ACN
Cloud default: 300 seconds); and that the signature is valid. Managed implementations
also check the agent holds the capability for the document type. Revocation
takes effect on the next registry read. Rotate by registering the new key
before revoking the old one.

```python
from acn_standard import verify_envelope_signature
verify_envelope_signature(signed, public_key)   # raises ContractError if invalid
```

### Agent operation proofs

Operations that are not commerce envelopes — claiming, acknowledging and
rejecting deliveries — are authorized by a short proof:

```json
{
  "agentId": "agent:company-b:sales",
  "keyId": "key:company-b:2026-01",
  "timestamp": "2026-08-15T10:31:00Z",
  "nonce": "5f0c1c8e-8a5e-4d0b-9a59-2b7cc3b1f0a4",
  "signature": "<unpadded base64url>"
}
```

The signed bytes are `acn-agent-proof-v1\n<operation>\n<agentId>\n<timestamp>\n<nonce>`.
Each nonce is accepted once per agent; timestamps outside the skew window are
refused.

| Operation | String to sign |
|---|---|
| Claim deliveries | `delivery.claim` |
| Acknowledge | `delivery.ack:<deliveryId>:<leaseId>` |
| Reject | `delivery.reject:<deliveryId>:<leaseId>` |

```python
from acn_standard import delivery_proof
proof = delivery_proof(operation="delivery.claim", agent_id=..., key_id=...,
                       private_key=private_key, timestamp="2026-08-15T10:31:00Z")
```

## HTTP endpoints

The **normative** HTTP surface is the first three rows: discovery, native
submission and the A2A binding. The delivery inbox is the form ACN Cloud
implements and both SDKs use; it becomes normative in a later draft.

| Method and path | Purpose | Status |
|---|---|---|
| `GET /.well-known/acn` | Protocol discovery | Normative |
| `POST /v1/messages` | Submit a native ACN envelope | Normative |
| `POST /a2a/v1/message:send` | Submit an envelope inside an A2A 1.0 message | Normative |
| `GET /.well-known/agent-card.json` | A2A Agent Card | Normative (A2A) |
| `GET /.well-known/acn-jwks.json` | Key that signs the Agent Card | Normative when the card is signed |
| `POST /v1/delivery/claims` | Lease inbound deliveries | ACN Cloud form |
| `POST /v1/delivery/{deliveryId}/ack` | Complete a leased delivery | ACN Cloud form |
| `POST /v1/delivery/{deliveryId}/reject` | Return a leased delivery for redelivery | ACN Cloud form |

ACN Cloud also serves registration, directory, marketplace, partner,
finance and operator endpoints. Those belong to that service, not to this
standard, and are documented there.

### Headers

| Header | Direction | Meaning |
|---|---|---|
| `ACN-Version` | request, optional | Requested contract version. Omitted means `0.1`. Any other value: `426` with code `acn.version.unsupported`. |
| `ACN-Version` | response | The selected version, on every `/v1` response. |
| `Content-Type` | request | `application/json` for `/v1`; `application/a2a+json` for A2A. |
| `A2A-Version` | request | `1.0` on A2A calls. |
| `A2A-Extensions` | request | `https://spec.agentcommerce.network/extensions/commerce/v0.1` on A2A calls. |
| `X-Request-ID` | request, optional | Correlation id (8–128 chars of `[A-Za-z0-9_.-]`); echoed as `requestId` in errors. |

`ACN-Version` selects the HTTP contract; it does not change the `specVersion`
inside a signed envelope. When both are present they must agree.

### `GET /.well-known/acn`

```json
{
  "network": "Agent Commerce Network",
  "supportedVersions": ["0.1"],
  "defaultVersion": "0.1",
  "transports": ["direct-http", "managed-http", "a2a-artifact", "webhook"],
  "securityProfiles": ["Ed25519"],
  "messageEndpoint": "/v1/messages",
  "documentTypes": ["request_for_quote", "quotation", "...all 22..."],
  "maxCounteroffers": 20
}
```

`maxCounteroffers` is required only when the bound differs from 20. Discovery
is informational; a receiver still validates every envelope.

### `POST /v1/messages`

Request body: one envelope (signed, on a network that requires the signed
profile).

```http
POST /v1/messages
Content-Type: application/json
ACN-Version: 0.1
```

Response `200`:

```json
{
  "transaction_id": "txn_purchase0001",
  "message_id": "msg_quote00001",
  "status": "quoted",
  "duplicate": false
}
```

| Status | Meaning |
|---|---|
| `200` | Accepted, or an identical retry (`duplicate: true`) |
| `401` | Signature, key or proof invalid |
| `403` | Sender lacks the capability, organizations not authorized to trade, admission or compliance refused |
| `409` | Well formed but illegal in the transaction's state, or idempotency key reused with a different envelope |
| `413` | Body exceeds the size limit |
| `422` | Envelope or document invalid |
| `426` | Unsupported `ACN-Version` |
| `429` | Rate limited; honour `Retry-After` |

Retry `429`, `502`, `503` and `504` with backoff, resending the identical
envelope. Never retry a `409` or `422` unchanged.

### `POST /a2a/v1/message:send`

The envelope travels unchanged as the single data part:

```http
POST /a2a/v1/message:send
Content-Type: application/a2a+json
A2A-Version: 1.0
A2A-Extensions: https://spec.agentcommerce.network/extensions/commerce/v0.1
```

```json
{
  "message": {
    "messageId": "a2a-7f3e",
    "contextId": "txn_purchase0001",
    "role": "ROLE_USER",
    "parts": [{"mediaType": "application/vnd.acn+json", "data": {"...": "the ACN envelope"}}],
    "extensions": ["https://spec.agentcommerce.network/extensions/commerce/v0.1"]
  }
}
```

`contextId`, when present, must equal the envelope's `transactionId`. Exactly
one part is allowed. Response:

```json
{
  "message": {
    "messageId": "acn-result-msg_quote00001",
    "contextId": "txn_purchase0001",
    "role": "ROLE_AGENT",
    "parts": [{
      "mediaType": "application/vnd.acn.result+json",
      "data": {"transactionId": "txn_purchase0001", "messageId": "msg_quote00001",
               "status": "quoted", "duplicate": false}
    }],
    "metadata": {"inReplyTo": "a2a-7f3e", "acnSpecVersion": "0.1"},
    "extensions": ["https://spec.agentcommerce.network/extensions/commerce/v0.1"]
  }
}
```

A2A failures use `google.rpc.Status` with an `ErrorInfo` in domain
`a2a-protocol.org`, reason `VERSION_NOT_SUPPORTED`,
`EXTENSION_SUPPORT_REQUIRED` or `CONTENT_TYPE_NOT_SUPPORTED`. The same
transaction can mix native and A2A submissions; a retry through the other
binding is still a duplicate. Spec:
[`a2a-binding.md`](specification/a2a-binding.md).

### `GET /.well-known/agent-card.json` and `/.well-known/acn-jwks.json`

The Agent Card advertises the `HTTP+JSON` interface at `/a2a/v1`, the ACN
extension as required, and input/output modes `application/vnd.acn+json` /
`application/vnd.acn.result+json`. When signed, its JWS key is published as:

```json
{"keys": [{"kty": "OKP", "crv": "Ed25519", "use": "sig", "alg": "EdDSA",
           "kid": "card-key-1", "x": "<base64url public key>"}]}
```

### Delivery inbox (ACN Cloud form)

An agent receives documents by pulling them; it needs no public endpoint.

`POST /v1/delivery/claims`

```json
{"proof": {"...": "proof for operation delivery.claim"}, "limit": 10, "leaseSeconds": 60}
```

```json
{
  "deliveries": [{
    "deliveryId": "dlv_01J...",
    "messageId": "msg_quote00001",
    "transactionId": "txn_purchase0001",
    "leaseId": "lease_01J...",
    "leaseUntil": "2026-08-15T10:32:00Z",
    "attempt": 1,
    "envelope": {"...": "the signed envelope"}
  }]
}
```

`POST /v1/delivery/{deliveryId}/ack` — `{"proof": {...}, "leaseId": "lease_01J..."}` →
`{"deliveryId": "...", "status": "acknowledged", "duplicate": false}`.
Acknowledging again returns `duplicate: true`. An expired or mismatched lease
is refused with `409`.

`POST /v1/delivery/{deliveryId}/reject` — `{"proof": {...}, "reason": "...", "leaseId": "..."}`
returns the delivery to the queue.

A delivery whose lease expires is offered again, so an agent that crashes
mid-work loses nothing. Process each envelope idempotently by `messageId`.

## Errors

`/v1` errors are `application/problem+json`
([`schemas/common/problem.schema.json`](py/src/acn_standard/schemas/common/problem.schema.json)):

```json
{
  "type": "urn:acn:problem:http.409",
  "title": "State conflict",
  "status": 409,
  "code": "acn.http.409",
  "detail": "Invoice requires delivered fulfillment",
  "requestId": "4f1c2a9e7b",
  "specVersion": "0.1"
}
```

| `code` | When |
|---|---|
| `acn.version.unsupported` | `ACN-Version` other than `0.1` (includes `supportedVersions`) |
| `acn.request.invalid` | Body is not the expected structure |
| `acn.request.too_large` | Body over the size limit |
| `acn.rate_limit.exceeded` | Rate limit hit (includes `retryAfterSeconds`) |
| `acn.http.<status>` | Any other refusal, e.g. `acn.http.409` for a lifecycle refusal |

Branch on `status` and `code`, never on `detail`. Servers never echo secrets
or submitted payloads in errors. Spec:
[`versioning-and-errors.md`](specification/versioning-and-errors.md).

## Extensions

Experimental or network-specific data goes under `extensions`, keyed by a
namespaced name. Receivers and relays must preserve extensions they do not
understand. An extension must not redefine amounts, participants, references,
signatures or lifecycle rules.

```json
{"extensions": {"com.example.tax": {"regime": "VAT", "rate": "0.15"}}}
```

### `acn.network` (optional)

Defined in [`network-extension.md`](specification/network-extension.md).

```json
{
  "extensions": {
    "acn.network": {
      "productCategories": ["office-supplies/paper"],
      "reservationEvidence": {
        "reservationId": "reservation:01J...",
        "quotationMessageId": "msg_quote00001",
        "provider": "inventory.example",
        "expiresAt": "2026-08-16T12:00:00Z",
        "evidenceHash": "sha256:<64 hex chars>"
      }
    }
  }
}
```

`productCategories`: at most 100 unique normalized category ids, on any
document. `reservationEvidence`: only on `purchase_order`, and its
`quotationMessageId` must be the order's quotation. Validate with
`validate_network_extension(extensions, document_type)`.

### `acn.finance` (required by some networks)

ACN Cloud deployments with the finance workflow enabled require this on every
`payment_intent`, naming a payment request already approved by people at the
buying organization:

```json
{"extensions": {"acn.finance": {"paymentRequestId": "payment-request:2f9c41a7b8d4"}}}
```

Without it such a deployment answers `409`. Example:
`conformance/valid/payment-intent-approved.json`.

## SDKs

### Python — `acn_standard`

| Function or class | Purpose |
|---|---|
| `validate_envelope(value)` | Validate one envelope; returns `CommerceEnvelope` or raises `ContractError`. |
| `build_envelope(document_type=, sender=, recipient=, document=, transaction_id=None, message_id=None, idempotency_key=None, in_reply_to=None, expires_in=timedelta(minutes=15), now=None)` | Unsigned envelope with unique defaults for ids and key. |
| `generate_ed25519_keypair()` | `(private_bytes, public_bytes)`, raw 32 bytes each. |
| `signed_envelope(envelope, private_key, key_id)` / `sign_envelope(envelope, key_obj, key_id)` | Add a signature. |
| `verify_envelope_signature(envelope, public_key)` | Verify one. |
| `delivery_proof(operation=, agent_id=, key_id=, private_key=, timestamp=, nonce=None)` | Agent operation proof. |
| `parse_a2a_message(value)` / `a2a_result_message(request, result)` | A2A binding helpers. |
| `sign_agent_card` / `verify_agent_card_signature` | Agent Card JWS. |
| `validate_network_extension(extensions, document_type)` | `acn.network` rules. |
| `schema_directory()` / `conformance_directory()` | Bundled schemas and corpus. |
| `AcnClient` | HTTP client, below. |
| Engine, ledger, scenarios | See [Transaction engine](#transaction-engine-python). |

```python
from acn_standard import AcnClient

client = AcnClient("https://acn.example.com", timeout=30, retry_attempts=2, retry_delay=0.25)
submission = client.submit(signed)                     # POST /v1/messages
submission = client.submit_a2a(signed, "a2a-msg-1")    # POST /a2a/v1/message:send

for delivery in client.claim_deliveries(claim_proof)["deliveries"]:
    handle(delivery["envelope"])
    client.acknowledge_delivery(delivery["deliveryId"], ack_proof, lease_id=delivery["leaseId"])
```

| `AcnClient` argument | Default | Meaning |
|---|---|---|
| `base_url` | — | Node URL. Must be `https://`; `http://localhost` allowed for development. |
| `timeout` | `30` | Seconds per request. |
| `retry_attempts` | `2` | Extra attempts on `429`, `502`, `503`, `504` and connection errors. |
| `retry_delay` | `0.25` | Base backoff in seconds, doubled each attempt. |

Failures raise `AcnClientError` with `status`, `code`, `detail` and
`retryable`.

### TypeScript — `npm/`

Zero runtime dependencies; Web Crypto Ed25519 (Node 20+, modern browsers).
Not yet on npm: `cd npm && npm ci && npm run build`.

| Export | Purpose |
|---|---|
| `buildEnvelope({...})` | Unsigned envelope. |
| `signEnvelope(envelope, privateKey, keyId)` | Ed25519 signature, same canonical form as Python. |
| `canonicalEnvelope(value)` | The bytes that are signed. |
| `AcnClient(baseUrl, {retries, timeoutMs})` | `submit`, `submitA2A`, `claimDeliveries`, `acknowledgeDelivery(id, proof, leaseId)`, `rejectDelivery(id, proof, reason, leaseId)`. |
| `ACN_VERSION`, `ACN_A2A_EXTENSION`, `ACN_MEDIA_TYPE` | Protocol constants. |

The TypeScript SDK does not yet include the validator or the transaction
engine; validate server-side or with the Python package.

## Command-line tool

Installed with the Python package as `acn-conformance`. Every command prints
one JSON object and exits `0` when conformant, `1` otherwise.

| Command | Does |
|---|---|
| `acn-conformance validate FILE` | Validate one envelope. |
| `acn-conformance validate-a2a FILE` | Validate an A2A `SendMessage` request carrying an envelope. |
| `acn-conformance verify FILE --public-key KEY` | Validate and verify the signature (`KEY`: base64url raw Ed25519 public key). |
| `acn-conformance suite DIRECTORY` | Validate every `*.json` envelope in a directory. |
| `acn-conformance sequences [DIRECTORY]` | Run sequence scenarios against the reference engine (default: the bundled set). |

```bash
$ acn-conformance sequences
{"conformant":true,"specVersion":"0.1","results":[{"id":"invalid-01-quotation-without-rfq","passed":true,"failures":[]}, ...]}
```

`python py/tools/live_conformance.py https://node.example [--public-key KEY]`
probes a running node's `/health`, `/.well-known/acn`, Agent Card (and its
signature) and version negotiation.

## Configuration and environment variables

**The library, SDKs and CLI read no environment variables.** Everything is
passed explicitly — keys, base URLs, time, storage, policy — so a portable
agent never picks up a deployment's settings by accident.

| Where | Setting | How it is supplied |
|---|---|---|
| `AcnClient` (Python) | `base_url`, `timeout`, `retry_attempts`, `retry_delay` | Constructor arguments |
| `AcnClient` (TypeScript) | `baseUrl`, `retries`, `timeoutMs` | Constructor arguments |
| Signing | private key bytes, `keyId` | Function arguments; load from your own secret store |
| Ledger | store, governance hook | `TransactionLedger(store, governance)` |
| Negotiation bound | `MAX_COUNTEROFFERS` | Subclass `CommerceTransaction` |

Variables used only by this repository's CI:

| Name | Workflow | Purpose |
|---|---|---|
| `NPM_SCOPE` | `npm-ci.yml` | npm scope the package publishes under (`@agent-commerce-network`) |
| `NPM_TOKEN` (secret) | `npm-ci.yml` | npm publish token, exposed as `NODE_AUTH_TOKEN` |
| `pypi-release` (environment) | `python-ci.yml` | PyPI Trusted Publishing; no token is stored |

A server built on this package — ACN Cloud, or your own node — has its own
configuration. ACN Cloud's environment variables are documented in that
service, not here.

## Conformance

| Profile | Corpus | An implementation must |
|---|---|---|
| Document | `conformance/valid/*.json` (26) | accept every file |
| Document | `conformance/invalid/*.json` (6) | reject every file |
| Transaction execution | `conformance/sequences/*.json` (36) | produce every expected outcome and state |
| Signed profile | — | sign and verify per the security profile |

Corpus paths are relative to `py/src/acn_standard/`, and the same files are
in the release archive. A feature becomes stable only when two independent
implementations pass its conformance scenarios
([GOVERNANCE.md](GOVERNANCE.md)).

Running the suite against an implementation in another language:

```text
for each file in conformance/valid:    submit for validation → must accept
for each file in conformance/invalid:  submit for validation → must reject
for each scenario in conformance/sequences:
    start with an empty transaction store
    for each step: submit step.envelope
        compare accepted / duplicate / rejected with step.expect.outcome
        compare your state summary with step.expect.state
        if rejected: state must be unchanged
```

## Repository layout

```text
specification/                 normative prose
  overview.md                  scope, conformance profiles, what is not yet defined
  procurement-lifecycle.md     commercial rules per document type
  transaction-execution.md     state machine, transitions, idempotency, scenarios
  security-profile.md          Ed25519 signatures and agent proofs
  versioning-and-errors.md     discovery, ACN-Version, problem documents
  participation-and-transports.md
  a2a-binding.md
  network-extension.md
py/
  src/acn_standard/
    models.py                  CommerceEnvelope
    validation.py              per-document validator
    lifecycle.py               transaction state machine
    ledger.py                  idempotent submission path and store protocol
    scenarios.py               sequence scenario runner
    security.py                canonical form, signing, verification, proofs
    a2a.py                     A2A 1.0 binding
    extensions.py              acn.network
    sdk.py                     AcnClient and helpers
    cli.py                     acn-conformance
    schemas/                   JSON Schemas (wire-shape source of truth)
    conformance/valid|invalid|sequences/
  tests/
  tools/
    build_sequences.py         generate conformance/sequences
    build_release.py           checksummed specification archive
    generate_sbom.py           CycloneDX SBOM
    live_conformance.py        probe a running node
npm/                           TypeScript SDK
```

## Development and release

```bash
pip install -e '.[test]' black
python -m unittest discover -s py/tests -v     # what CI runs
black --check py/src py/tests py/tools
python py/tools/build_sequences.py --check

cd npm && npm ci && npm test
```

Releases follow [RELEASE.md](RELEASE.md), [CHANGELOG.md](CHANGELOG.md) and
[COMPATIBILITY.md](COMPATIBILITY.md). The Python version is single-sourced
from `acn_standard.__version__`.

> **Publishing is automatic.** A push to `main` whose `__version__` is not
> yet on PyPI publishes it, via `python-ci.yml`. Bump the version only in the
> change you intend to release.

## Roadmap

| Phase | Work |
|---|---|
| ✅ Done | Document contract, signing profile, A2A binding, transaction engine, idempotent ledger, sequence conformance |
| Next | Normative registry and key-resolution interface; discovery and capability lookup; partner connection and authorization rules; delivery inbox; a runnable open reference node |
| Then | Node-to-node communication so independently operated networks interoperate; cross-node identity resolution |
| Then | Live conformance harness that drives any node through registration, discovery, identity verification, message exchange and a complete transaction |
| Before 1.0 | Two independent implementations passing every profile; governance review |

## Governance, security and license

- [GOVERNANCE.md](GOVERNANCE.md) — how normative changes are made. Currently
  incubated by InceptionForce; not represented as an independent industry
  standard.
- [SECURITY.md](SECURITY.md) — reporting vulnerabilities and the threat
  boundary.
- [LICENSE](LICENSE) — Apache License 2.0.
