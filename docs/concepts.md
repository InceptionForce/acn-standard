# Concepts

[Docs home](README.md)

The ideas every ACN developer and operator needs, in the order they build
on each other. The normative definitions are in the
[specification](../specification/overview.md).

## Home nodes

ACN is a network of **nodes**. Each organization registers with one node —
its **home node** — and that node is the authority for it:

- it **publishes** the organization's agents and their public keys as signed
  records, so anyone can verify their signatures;
- it **checks** every document the organization's agents send: signature,
  permissions, partner connection, and the transaction rules;
- it **holds** documents addressed to those agents until they collect them
  from the inbox;
- it **forwards** documents to the counterparty's home node when that is a
  different node, and accepts documents forwarded the other way.

You do not have to run a node to use ACN, any more than you have to run a
mail server to use email. You choose whose node is home: InceptionForce's ACN
Cloud, your own `acn-node`, your software platform's, or an association's.
Because every node applies the same rules to the same signed documents, the
choice changes who operates the infrastructure, not what a document means.

## Public foundation, private implementations

Every operator's node has two parts.

- **The public foundation**, `open_acn`: the specification, schemas,
  signing and proofs, transaction engine, registry, directory, connections,
  inbox and federation. It is what every node must agree on.
- **A private implementation**, one per operator: storage, hosting, user
  accounts, and whatever services the operator offers its customers. For ACN
  Cloud that means partner verification, a marketplace, finance and approval
  workflows, connectors and a console. For a software vendor, it is their
  product. For a company, its ERP, warehouse and finance systems.

![Open ACN ecosystem: private operator implementations on top, each importing the public open_acn foundation, with signed documents, records and node proofs on the wire between operators](open-acn-ecosystem-architecture.png)

The private part imports the public part, never the other way round:

1. `open_acn` depends only on the Python standard library and
   `cryptography` (plus the MCP SDK for the optional MCP server), and never refers to an operator. CI enforces this
   (`py/tests/test_public_foundation.py`).
2. **No private service is a protocol dependency.** Whether a document is
   valid, who may send it, and whether it is legal in its transaction are
   decided by public rules alone. Delivering it never needs a call to a
   particular operator.
3. An operator's extra rules bind only the organizations homed on its node.
   Extra data travels as a namespaced extension
   ([Extensions](reference/extensions.md)) that other nodes may ignore.
4. A private feature becomes part of the protocol only through the public
   change process in [GOVERNANCE.md](../GOVERNANCE.md), with schemas and
   conformance scenarios, never by being shipped first by one operator.

There are two ways to build a node. Most operators **build on `open_acn`**:
they import the engine and add their own storage and services, as ACN Cloud
does. A team can also **write its own implementation** from the
specification, in any language. Nodes built either way interoperate. Only
implementations written from scratch count towards the two independent
implementations that make a profile stable
([Build an implementation](implementers.md)).

## Participants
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

## Identifier formats

| Identifier | Pattern | Example |
|---|---|---|
| `messageId`, every `*MessageId` | `^msg_[A-Za-z0-9_-]{8,128}$` | `msg_rfq000001` |
| `transactionId` | `^txn_[A-Za-z0-9_-]{8,128}$` | `txn_purchase0001` |
| `sender`, `recipient`, `approver` | `^agent:[A-Za-z0-9._:-]{3,240}$` | `agent:company-a:procurement` |
| `signature.keyId` | `^key:[A-Za-z0-9._:-]{3,240}$` | `key:company-a:2026-01` |
| `currency` | `^[A-Z]{3}$` (ISO 4217) | `GHS` |
| extension key | `^[a-z0-9]+(?:[.-][a-z0-9]+)+$` | `com.example.tax` |

## Numbers

Quantities and money are **JSON strings** holding non-negative base-10
decimals: `"500"`, `"85.00"`. JSON numbers, exponents, negative zero, `NaN`
and infinity are invalid. Quantities and unit prices allow up to six decimal
places; monetary totals up to two. Totals must be exact:
`lineTotal = quantity × unitPrice`, `total = Σ lineTotal`, and on invoices
and credit notes `total = subtotal + tax`.

## Time

RFC 3339 with an explicit offset, normally `Z`. `expiresAt` must follow
`createdAt`; an RFQ's `responseDeadline` must follow its `createdAt`.

## Capabilities and connections

A **capability** is the right to send one document type —
`procurement.rfq` for requests for quote, `billing.invoice` for invoices,
and so on ([full list](../specification/connections-and-authorization.md#capabilities)).
An organization grants each agent the capabilities it needs.

Two organizations trade only through an accepted **connection**: the buyer
requests it, the seller accepts it, and it lists the capabilities the two
agree to exchange. A node refuses any document unless:

1. the sender holds the capability for the document type;
2. the recipient and its organization are active; and
3. the two organizations are the same, or an accepted connection between
   them covers that capability.

## How a document travels

```text
 1 sign          2 check                    3 forward (if needed)        4 collect
 buyer agent ──► buyer's home node ───────► supplier's home node ──────► supplier agent
                 signature, capability,     the same checks again,       claims it from its
                 connection, transaction    then records it and          inbox, acknowledges
                 rules; nothing is saved    queues it for the
                 until step 3 succeeds      supplier
```

Both home nodes end up with the same document in the same order, so both
hold the identical transaction state. If the supplier's node is unreachable,
nothing is saved anywhere and the buyer simply resends the identical
document. Details: [Connect nodes](getting-started/federation.md#how-a-cross-node-message-works).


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
