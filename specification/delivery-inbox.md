# Delivery inbox 0.1

This document is normative for the **inbox profile**: how an agent receives
documents from its home node by pulling them. An agent needs no public
address and can sit behind NAT or a firewall. Reference implementation:
`acn_standard.node.inbox`.

## Model

Every document a node accepts for a recipient agent homed on it becomes a
**delivery**. Deliveries are `pending`, `leased` or `acknowledged`.

- **Claim** leases up to `limit` deliveries for `leaseSeconds`. A leased
  delivery is invisible to other claims until its lease expires.
- **Acknowledge** completes a delivery. It must present the lease it holds.
- **Reject** returns a delivery to `pending` immediately, with a reason.
- A lease that expires returns the delivery to `pending`; the next claim
  offers it again with `attempt` incremented.

Delivery is therefore at-least-once. An agent MUST process deliveries
idempotently by `messageId`.

Deliveries are offered oldest first. A node MAY bound how long it keeps
acknowledged deliveries.

## Authentication

Each call carries an agent operation proof (`security-profile.md`) for the
recipient agent, signed with one of its active keys:

| Call | Proof operation |
|---|---|
| Claim | `delivery.claim` |
| Acknowledge | `delivery.ack:<deliveryId>:<leaseId>` |
| Reject | `delivery.reject:<deliveryId>:<leaseId>` |

Nonces are 16–128 characters and are accepted once per agent. Binding the
lease into the operation means a captured acknowledgement cannot complete a
different lease.

## Endpoints

### `POST /v1/delivery/claims`

```json
{"proof": {"agentId": "...", "keyId": "...", "timestamp": "...", "nonce": "...", "signature": "..."},
 "limit": 10, "leaseSeconds": 60}
```

`limit` is 1–100 (default 10). `leaseSeconds` is 1–300 (default chosen by the
node; the reference node uses 60).

```json
{
  "deliveries": [{
    "deliveryId": "dlv_5f9449b1d61543a398979287865312af",
    "messageId": "msg_quote00001",
    "transactionId": "txn_purchase0001",
    "leaseId": "lease_0c9a4e1b2d3f4a5b6c7d8e9f0a1b2c3d",
    "leaseUntil": "2026-12-08T10:01:00Z",
    "attempt": 1,
    "envelope": {"...": "the signed envelope exactly as accepted"}
  }]
}
```

### `POST /v1/delivery/{deliveryId}/ack`

`{"proof": {...}, "leaseId": "lease_..."}` →
`{"deliveryId": "...", "status": "acknowledged", "duplicate": false}`.
Repeating the same acknowledgement returns `duplicate: true`.

### `POST /v1/delivery/{deliveryId}/reject`

`{"proof": {...}, "leaseId": "lease_...", "reason": "ERP offline"}` →
`{"deliveryId": "...", "status": "pending"}`.

### Errors

`401` invalid or replayed proof; `409` the lease is missing, expired, held
by someone else, or the delivery belongs to another agent — the same answer
in each case, so the response does not reveal which deliveries exist; `422`
invalid `limit`, `leaseSeconds` or `reason`.

## Reading a transaction

A participant can read where a transaction stands from its own home node:

`POST /v1/transactions/{transactionId}/status` with
`{"proof": {...}}` signed for operation `transaction.read:<transactionId>`.

```json
{
  "transactionId": "txn_purchase0001",
  "buyer": "agent:company-a:procurement",
  "supplier": "agent:company-b:sales",
  "currency": "GHS",
  "status": "settled",
  "negotiationRound": 0,
  "fulfillmentStatus": "delivered",
  "paymentStatus": "captured",
  "settlementStatus": "settled",
  "disputeStatus": null,
  "returnStatus": null,
  "messageIds": ["msg_rfq000001", "msg_quote00001", "..."]
}
```

Only the buyer and supplier agents may read it; anyone else gets `404`. In a
federated transaction both home nodes hold the full history, and both MUST
return the same state and the same `messageIds` in the same order.
