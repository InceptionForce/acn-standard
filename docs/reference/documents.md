# Envelope and documents

[Docs home](../README.md) · [Reference](README.md)

Every ACN message is an envelope carrying one of 22 document types. This page defines the envelope, then each document: who sends it, when it is allowed, what it replies to, every field, and a complete example taken from the conformance corpus.

# The envelope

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
| `idempotencyKey` | yes | 1–255 chars, unique per sender. See [Idempotency](../concepts.md#idempotency). |
| `inReplyTo` | every type except `request_for_quote` | The message this one answers. The [document reference](#document-reference) says which. |
| `extensions` | no | Namespaced extension objects. See [Extensions](extensions.md#extensions). |
| `document` | yes | The type-specific payload. |
| `signature` | in the signed profile | See [Security profile](security.md#security-profile). |

Unknown top-level fields are rejected.

# Document reference

Each section lists who sends the document, when it is allowed, what
`inReplyTo` must point at, the resulting state, every field, and a complete
`document` example. Each example is the `document` member of the
corresponding file in `py/src/acn_standard/conformance/valid/`; a test keeps
them identical. The "Capability" row is what the sending agent must hold, and
what a partner connection must cover, for the document to be authorized
([`connections-and-authorization.md`](../../specification/connections-and-authorization.md)).

## 1. `request_for_quote`

Ask a supplier to price one or more lines.

| | |
|---|---|
| Sender → recipient | buyer → supplier |
| Allowed when | the `transactionId` is unused |
| `inReplyTo` | — |
| Result | opens the transaction: `rfq_open` |
| Capability | `procurement.rfq` |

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

## 2. `quotation`

Offer priced lines with a validity window. Also used for a revised quotation during negotiation.

| | |
|---|---|
| Sender → recipient | supplier → buyer |
| Allowed when | `rfq_open`, `quoted` or `negotiating` |
| `inReplyTo` | the RFQ; when `negotiating`, the latest counteroffer |
| Result | `quoted`; becomes the active quotation |
| Capability | `procurement.quotation` |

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

## 3. `quotation_counteroffer`

Propose different prices or terms for the active quotation.

| | |
|---|---|
| Sender → recipient | buyer → supplier |
| Allowed when | `quoted`, and fewer than the negotiation bound (default 20) counteroffers so far |
| `inReplyTo` | the active quotation (also `quotationMessageId`) |
| Result | `negotiating`; `negotiationRound` + 1 |
| Capability | `procurement.counteroffer` |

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

## 4. `quotation_acceptance`

Select the active quotation.

| | |
|---|---|
| Sender → recipient | buyer → supplier |
| Allowed when | `quoted`, at or before the quotation's `validUntil` |
| `inReplyTo` | the active quotation (also `quotationMessageId`) |
| Result | `quote_accepted` |
| Capability | `procurement.accept` |

| Field | Required | Format |
|---|---|---|
| `quotationMessageId` | yes | message id `msg_…` |

<!-- fixture: quotation-acceptance -->
```json
{
  "quotationMessageId": "msg_quote00001"
}
```

## 5. `approval_evidence`

Record the buyer's internal approval decision for the spend.

| | |
|---|---|
| Sender → recipient | buyer → supplier |
| Allowed when | `quote_accepted`; `approver` must equal the sender |
| `inReplyTo` | the acceptance (also `acceptanceMessageId`) |
| Result | `approved`, or terminal `approval_rejected` (`reason` required) |
| Capability | `procurement.approve` |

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

## 6. `purchase_order`

The binding order, on the accepted quotation's terms.

| | |
|---|---|
| Sender → recipient | buyer → supplier |
| Allowed when | `approved`; `quotationMessageId` = accepted quotation; lines within the RFQ |
| `inReplyTo` | the approval evidence |
| Result | `ordered` |
| Capability | `procurement.order` |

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

## 7. `order_acknowledgement`

Supplier accepts or rejects the order.

| | |
|---|---|
| Sender → recipient | supplier → buyer |
| Allowed when | `ordered`; same `orderNumber` |
| `inReplyTo` | the purchase order (also `purchaseOrderMessageId`) |
| Result | `order_acknowledged`, or terminal `order_rejected` |
| Capability | `sales.order_acknowledge` |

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

## 8. `transaction_cancellation`

Buyer ends a transaction before any order exists.

| | |
|---|---|
| Sender → recipient | buyer → supplier |
| Allowed when | `rfq_open` through `approved` |
| `inReplyTo` | the latest lifecycle message (also `againstMessageId`) |
| Result | terminal `cancelled` |
| Capability | `procurement.cancel` |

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

## 9. `order_cancellation_request`

Either party asks to cancel an order.

| | |
|---|---|
| Sender → recipient | either → the other |
| Allowed when | `ordered`, `order_acknowledged`, or `fulfilling` while only `processing` |
| `inReplyTo` | the latest fulfillment status, else the acknowledgement, else the order |
| Result | `order_cancellation_pending` |
| Capability | `orders.cancel.request` |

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

## 10. `order_cancellation_response`

The counterparty accepts or refuses the cancellation.

| | |
|---|---|
| Sender → recipient | counterparty → requester |
| Allowed when | `order_cancellation_pending` |
| `inReplyTo` | the request (also `cancellationRequestMessageId`) |
| Result | terminal `order_cancelled`, or the exact prior status (`rejectionReason` required) |
| Capability | `orders.cancel.respond` |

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

## 11. `fulfillment_status`

Coarse progress: `processing` → `shipped` → `delivered`; never backwards.

| | |
|---|---|
| Sender → recipient | supplier → buyer |
| Allowed when | `order_acknowledged` or `fulfilling` |
| `inReplyTo` | the previous fulfillment status, else the acknowledgement |
| Result | `fulfilling`, or `fulfilled` when `delivered` |
| Capability | `sales.fulfillment` |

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

## 12. `shipment_notice`

Declare exact quantities shipped in one consignment.

| | |
|---|---|
| Sender → recipient | supplier → buyer |
| Allowed when | `order_acknowledged` or `partially_received`; cumulative shipped ≤ ordered + previously rejected |
| `inReplyTo` | the latest goods receipt, else the acknowledgement |
| Result | `shipment_in_transit` |
| Capability | `logistics.shipment.notice` |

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

## 13. `goods_receipt`

Buyer accepts or rejects every shipped quantity of the latest shipment.

| | |
|---|---|
| Sender → recipient | buyer → supplier |
| Allowed when | `shipment_in_transit`; one receipt per shipment; accepted + rejected = shipped per line |
| `inReplyTo` | the shipment notice (also `shipmentNoticeMessageId`) |
| Result | `partially_received`, or `fulfilled` once accepted quantities equal the order |
| Capability | `procurement.goods.receive` |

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

## 14. `invoice`

Amount due for the delivered order. One per transaction in 0.1.

| | |
|---|---|
| Sender → recipient | supplier → buyer |
| Allowed when | `fulfilled`; currency and `total` equal the order; `total = subtotal + tax` |
| `inReplyTo` | the latest goods receipt, else the latest fulfillment status |
| Result | `invoiced` |
| Capability | `billing.invoice` |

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

## 15. `payment_intent`

Buyer requests payment orchestration. Records intent only — no money has moved.

| | |
|---|---|
| Sender → recipient | buyer → supplier |
| Allowed when | `invoiced` or `payment_pending`; `amount` = invoice total |
| `inReplyTo` | the invoice (also `invoiceMessageId`) |
| Result | `payment_pending` |
| Capability | `payments.intent` |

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

## 16. `payment_result`

Provider outcome: `authorized`, `captured` or `failed` (`failureReason` required).

| | |
|---|---|
| Sender → recipient | supplier → buyer |
| Allowed when | `payment_pending` or `payment_authorized`; an authorized payment cannot become `failed` |
| `inReplyTo` | the latest payment intent (also `paymentIntentMessageId`) |
| Result | `payment_authorized`, `payment_captured` or terminal `payment_failed` |
| Capability | `payments.result` |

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

## 17. `settlement_confirmation`

Final settlement or reversal of a captured payment.

| | |
|---|---|
| Sender → recipient | supplier → buyer |
| Allowed when | `payment_captured` or `settled`; amount = invoice total |
| `inReplyTo` | the latest payment result (also `paymentResultMessageId`) |
| Result | `settled`, or terminal `settlement_reversed` |
| Capability | `payments.settlement` |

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

## 18. `dispute_opened`

Open a case against any lifecycle message without erasing commercial state.

| | |
|---|---|
| Sender → recipient | either → the other |
| Allowed when | a purchase order exists and no dispute is open |
| `inReplyTo` | the challenged message (also `againstMessageId`) |
| Result | `disputeStatus` = `open`; `status` unchanged |
| Capability | `disputes.open` |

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

## 19. `dispute_resolved`

Close the open dispute.

| | |
|---|---|
| Sender → recipient | counterparty → opener |
| Allowed when | a dispute is open |
| `inReplyTo` | the dispute (also `disputeMessageId`) |
| Result | `disputeStatus` = `resolved` |
| Capability | `disputes.resolve` |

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

## 20. `return_authorization`

Supplier authorizes goods to be returned.

| | |
|---|---|
| Sender → recipient | supplier → buyer |
| Allowed when | a buyer-opened dispute is open; lines ≤ ordered |
| `inReplyTo` | the dispute (also `disputeMessageId`) |
| Result | `returnStatus` = `authorized` |
| Capability | `returns.authorize` |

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

## 21. `return_receipt`

Supplier confirms the returned goods arrived.

| | |
|---|---|
| Sender → recipient | supplier → buyer |
| Allowed when | `returnStatus` = `authorized`; lines ≤ authorized |
| `inReplyTo` | the authorization (also `authorizationMessageId`) |
| Result | `returnStatus` = `received` |
| Capability | `returns.receive` |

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

## 22. `credit_note`

Credit against the invoice for returned goods.

| | |
|---|---|
| Sender → recipient | supplier → buyer |
| Allowed when | `returnStatus` = `received` and an invoice exists; total ≤ invoice |
| `inReplyTo` | the return receipt (also `returnReceiptMessageId`, `invoiceMessageId`) |
| Result | `returnStatus` = `credited` |
| Capability | `billing.credit_note` |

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

## Other examples in the corpus

| File | Shows |
|---|---|
| `revised-quotation.json` | A quotation that replies to a counteroffer |
| `shipment-notice-final.json`, `goods-receipt-final.json` | The second shipment and its receipt |
| `payment-intent-approved.json` | `payment_intent` carrying the `acn.finance` extension |

Every invalid fixture in `conformance/invalid/` is a document that breaks a
per-document rule: `quotation-total-mismatch`, `counteroffer-wrong-total`,
`invoice-total-mismatch`, `credit-note-wrong-total`,
`goods-receipt-empty-quantities`, `order-cancellation-rejected-without-reason`.
