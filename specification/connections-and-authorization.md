# Connections and authorization 0.1

This document is normative for the **connections profile**: the capability
vocabulary, partner connections, and the rule that decides whether one agent
may send a document to another. Reference implementation:
`acn_standard.capabilities`, `acn_standard.node.connections`.

## Capabilities

A capability names the right to send one document type. An organization
grants capabilities to its agents (agent record `capabilities`), and a
connection lists the capabilities two organizations agree to exchange.

| Document type | Capability |
|---|---|
| `request_for_quote` | `procurement.rfq` |
| `quotation` | `procurement.quotation` |
| `quotation_counteroffer` | `procurement.counteroffer` |
| `quotation_acceptance` | `procurement.accept` |
| `approval_evidence` | `procurement.approve` |
| `purchase_order` | `procurement.order` |
| `transaction_cancellation` | `procurement.cancel` |
| `order_cancellation_request` | `orders.cancel.request` |
| `order_cancellation_response` | `orders.cancel.respond` |
| `order_acknowledgement` | `sales.order_acknowledge` |
| `fulfillment_status` | `sales.fulfillment` |
| `shipment_notice` | `logistics.shipment.notice` |
| `goods_receipt` | `procurement.goods.receive` |
| `invoice` | `billing.invoice` |
| `payment_intent` | `payments.intent` |
| `payment_result` | `payments.result` |
| `settlement_confirmation` | `payments.settlement` |
| `dispute_opened` | `disputes.open` |
| `dispute_resolved` | `disputes.resolve` |
| `return_authorization` | `returns.authorize` |
| `return_receipt` | `returns.receive` |
| `credit_note` | `billing.credit_note` |

Implementations MAY define additional capabilities for their own
operations. They MUST NOT give these names a different meaning.

## Connections

A connection is a standing agreement between a **buyer** organization and a
**seller** organization.

```json
{
  "connectionId": "connection:9f3c2a7b1e5d4c6a8b0f2e4d6c8a0b1c",
  "buyer": "org:company-a",
  "seller": "org:company-b",
  "buyerNode": "node:accra-1",
  "sellerNode": "node:lagos-1",
  "capabilities": ["procurement.rfq", "procurement.quotation", "..."],
  "productCategories": ["construction/roofing"],
  "status": "pending",
  "createdAt": "2026-12-08T10:00:00Z",
  "expiresAt": "2027-01-07T10:00:00Z"
}
```

| Status | Meaning |
|---|---|
| `pending` | Requested; expires at `expiresAt` (1–30 days, default 30) |
| `accepted` | In force |
| `rejected` | Seller declined; terminal |
| `revoked` | Ended by either party; terminal |
| `expired` | Not decided in time; terminal |

Rules:

- Only the buyer requests. Only the seller accepts or rejects, and only while
  `pending`. Either party may revoke while `pending` or `accepted`.
- A decision MAY carry a `reason` (1–1000 characters). The record then holds
  `decidedBy`, `updatedAt` and `reason`.
- When buyer and seller are homed on different nodes, both nodes hold the
  record. Creation and every decision are forwarded to the other node
  (`federation.md`) and take effect only once that node has accepted them, so
  the two copies never disagree.

### Endpoints

| Method and path | Auth | Body | Result |
|---|---|---|---|
| `POST /v1/connections` | buyer organization bearer | `buyer`, `seller`, `capabilities`, optional `productCategories`, `expiresInDays` | `201` connection |
| `GET /v1/connections` | organization bearer | — | `200` `{connections}` for that organization |
| `POST /v1/connections/{connectionId}/decision` | party organization bearer | `decision` (`accepted`, `rejected`, `revoked`), optional `reason` | `200` connection |

`409` for a decision the rules do not allow or an expired request; `403` when
the token's organization is not a party, or the seller is not active; `422`
for invalid fields or an unknown seller.

## The authorization rule

A node MUST refuse (`403`) a document unless every condition holds. The
sender's identity and signature are checked first (`registry.md`).

1. The sender agent holds `capability(documentType)`.
2. The recipient agent and its organization are active.
3. Either the sender and recipient belong to the same organization, or there
   is an `accepted` connection between their two organizations, in either
   direction, whose `capabilities` include `capability(documentType)`.
4. If the envelope declares `extensions["acn.network"].productCategories` and
   the connection lists any `productCategories`, every declared category is
   in the connection's list.

The rule is the same on every node. In a federated exchange it is evaluated
by both the sender's and the recipient's home node, each against its own copy
of the connection.

Local policy — spend approvals, admission review, sanctions screening — MAY
refuse more. It MUST NOT permit a document this rule refuses.
