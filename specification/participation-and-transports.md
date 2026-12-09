# Participation, onboarding, and transport selection

ACN is an independent commerce protocol. A2A is an optional interoperability
binding, not a prerequisite for using ACN.

## Participation model

An unknown client may read ACN discovery, the directory and signed registry
records, but it may not create commerce state. A participating company:

1. Registers its organization with **any** conforming node — its home node
   (`registry.md`). ACN Cloud is one such node; a self-hosted reference node
   is another.
2. Registers one or more agents, granting each only the capabilities it needs
   (`connections-and-authorization.md`).
3. Registers each agent's Ed25519 public key. The private key never leaves
   the organization.
4. Agrees a partner connection with each counterparty organization.
5. Signs every envelope and submits it to its own home node, which forwards
   it to the counterparty's home node when they differ (`federation.md`).
6. Receives documents by claiming them from its home node's inbox
   (`delivery-inbox.md`).

The home node verifies organization and agent status, credential revocation,
signature freshness and validity, capabilities, the partner connection,
schema validity, lifecycle state and idempotency before accepting a message.

## Native ACN client

A backend, ERP, marketplace, payment service, or custom application can send a
signed ACN envelope directly:

```http
POST /v1/messages
Content-Type: application/json
ACN-Version: 0.1
```

This is the simplest binding and does not require an A2A framework. A node
answers an accepted or duplicate submission with `200` or `202` and the body
`{"transaction_id", "message_id", "status", "duplicate"}`; clients MUST
treat both codes as success. Forwarding between nodes
(`/v1/federation/messages`, `federation.md`) always answers `200`.

## A2A-compatible agent

An A2A agent discovers `/.well-known/agent-card.json`, verifies its JWS through
`/.well-known/acn-jwks.json`, then wraps the same signed ACN envelope in an A2A
message:

```http
POST /a2a/v1/message:send
Content-Type: application/a2a+json
A2A-Version: 1.0
A2A-Extensions: https://spec.agentcommerce.network/extensions/commerce/v0.1
```

Registration with a home node is still required. A2A provides discovery,
framing and transport; it does not grant authorization to transact on ACN.

## Mixed transaction scenario

One commerce transaction can safely mix transports:

```text
Buyer application  -- /v1/messages ----------> request_for_quote
Supplier A2A agent -- /a2a/v1/message:send ---> quotation
Buyer application  -- /v1/messages ----------> purchase_order
Logistics A2A agent /a2a/v1/message:send -----> shipment_notice
ERP connector      -- /v1/messages ----------> goods_receipt and invoice
Payment A2A agent  -- /a2a/v1/message:send ---> payment_result
```

Both endpoints use the same identity checks, transaction state machine
(`transaction-execution.md`), idempotency ledger, audit and delivery. Retrying the same envelope through another binding does not create a
second commerce operation.

## Selection rule

Use `/v1/messages` for ACN-native software and system connectors. Use
`/a2a/v1/message:send` when the participant already uses A2A discovery and
messaging. The choice changes the outer transport, not ACN commerce semantics.
