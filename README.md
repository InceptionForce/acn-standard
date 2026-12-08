# ACN Standard

ACN Standard is the open contract and reference infrastructure for the
**Agent Commerce Network**: the documents independent business agents
exchange, the rules that decide which of those documents are legal at each
point in a transaction, how businesses and their agents are registered and
found, how two independently operated nodes carry a transaction between
them, and the conformance suites that let implementations prove they agree.
It does not require ACN Cloud, InceptionForce, a particular agent framework
or a particular transport.

| | |
|---|---|
| Wire version | `0.1` (development draft) |
| Python package | [`acn-standard`](https://pypi.org/project/acn-standard/) `0.1.2` — library, reference node (`acn-node`), conformance tools |
| TypeScript SDK | `npm/` (not yet published) |
| License | Apache 2.0 |
| Status | Every profile — documents, transaction execution, registry, directory, connections, inbox, federation — is specified, implemented in the reference node, and covered by conformance tests. Draft until two independent implementations pass ([GOVERNANCE.md](GOVERNANCE.md)). |

This README is the complete reference. The [`specification/`](specification/)
documents are the normative text it summarizes; where they differ, the
specification wins and this README is a bug.

## Contents

1. [What is open](#what-is-open)
2. [Quick start](#quick-start)
3. [Running a node](#running-a-node)
4. [Concepts](#concepts)
5. [The envelope](#the-envelope)
6. [Transaction lifecycle](#transaction-lifecycle)
7. [Document reference](#document-reference) — all 22 document types
8. [Scenarios](#scenarios) — the 36 sequence conformance scenarios
9. [Transaction engine (Python)](#transaction-engine-python)
10. [Security profile](#security-profile)
11. [HTTP endpoints](#http-endpoints) — every endpoint a node serves
12. [Errors](#errors)
13. [Extensions](#extensions)
14. [SDKs](#sdks)
15. [Command-line tools](#command-line-tools)
16. [Configuration and environment variables](#configuration-and-environment-variables)
17. [Conformance](#conformance)
18. [Repository layout](#repository-layout)
19. [Development and release](#development-and-release)
20. [Roadmap](#roadmap)
21. [Governance, security and license](#governance-security-and-license)

## What is open

The test this repository is built to pass: *can anyone use the public code
to run a node that registers businesses, discovers another node, verifies
identities, exchanges messages and executes a valid transaction — without
any private infrastructure?* Yes; `acn-conformance node` demonstrates it
between two independently run nodes.

| Layer | Specification | Reference implementation | Conformance |
|---|---|---|---|
| Envelope, 22 document types, decimal and time rules | [`overview.md`](specification/overview.md), [`procurement-lifecycle.md`](specification/procurement-lifecycle.md), JSON Schemas | `validate_envelope` | 26 valid + 6 invalid fixtures |
| Transaction state machine and idempotent submission | [`transaction-execution.md`](specification/transaction-execution.md) | `acn_standard.lifecycle`, `acn_standard.ledger` | 36 sequence scenarios |
| Ed25519 signatures and agent proofs | [`security-profile.md`](specification/security-profile.md) | `acn_standard.security`, both SDKs | unit tests |
| Registration, signed records, key resolution | [`registry.md`](specification/registry.md) | `acn-node` | live run |
| Agent and organization discovery | [`directory.md`](specification/directory.md) | `acn-node` | live run |
| Capabilities, partner connections, authorization | [`connections-and-authorization.md`](specification/connections-and-authorization.md) | `acn_standard.capabilities`, `acn-node` | live run |
| Delivery inbox and transaction reads | [`delivery-inbox.md`](specification/delivery-inbox.md) | `acn-node`, both SDKs | live run |
| Node-to-node federation | [`federation.md`](specification/federation.md) | `acn-node` | live run across two nodes, adversarial tests |
| Versioning, errors, A2A 1.0 | [`versioning-and-errors.md`](specification/versioning-and-errors.md), [`a2a-binding.md`](specification/a2a-binding.md) | `acn-node`, both SDKs | live run |

What stays outside the standard by design: how a node verifies a business
legally (records say only which node vouches for it), how results are
ranked, how money moves, and how a node stores data. ACN Cloud, operated by
InceptionForce, is one implementation and imports this package for
validation, signing and the transaction engine; adopting the network
profiles in ACN Cloud is tracked in the [Roadmap](#roadmap).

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

To check a running node, or two federated nodes, end to end see
[Running a node](#running-a-node). To test your own implementation, run the JSON files in
`conformance/valid`, `conformance/invalid` and `conformance/sequences`
through it. See [Conformance](#conformance).

## Running a node

`acn-node` is a complete node: registry, directory, connections, inbox,
transaction ledger and federation. It needs nothing beyond this package — the
HTTP server is the standard library's and storage is SQLite — so it runs
anywhere Python 3.11 runs. Put a TLS-terminating reverse proxy in front of it
for anything public.

### One node

```bash
pip install acn-standard
export ACN_NODE_ID=node:accra-1
export ACN_NODE_ADMIN_TOKEN="$(python -c 'import secrets;print(secrets.token_urlsafe(32))')"
export ACN_NODE_DATABASE=./accra.db          # omit to keep everything in memory
export ACN_NODE_KEY_FILE=./accra.key         # created on first start, mode 0600
acn-node                                     # or: python -m acn_standard.node
# acn-node node:accra-1 listening on 127.0.0.1:8700 (...)
```

### Two federated nodes on one machine

```bash
# terminal 1
ACN_NODE_ID=node:accra ACN_NODE_PORT=8701 ACN_NODE_ADMIN_TOKEN=accra-admin-token-0001 \
ACN_NODE_DATABASE=accra.db ACN_NODE_KEY_FILE=accra.key \
ACN_NODE_PEERS=http://127.0.0.1:8702 acn-node

# terminal 2
ACN_NODE_ID=node:lagos ACN_NODE_PORT=8702 ACN_NODE_ADMIN_TOKEN=lagos-admin-token-0002 \
ACN_NODE_DATABASE=lagos.db ACN_NODE_KEY_FILE=lagos.key \
ACN_NODE_PEERS=http://127.0.0.1:8701 acn-node

# terminal 3: buyer on Accra, supplier on Lagos, full transaction between them
acn-conformance node http://127.0.0.1:8701 --admin-token accra-admin-token-0001 \
    --peer http://127.0.0.1:8702 --peer-admin-token lagos-admin-token-0002
# {"conformant":true,"specVersion":"0.1","checks":[...64 checks...]}
```

### Onboarding a business by hand

Every step below is plain HTTP; the [HTTP endpoints](#http-endpoints) section
has every request and response.

```bash
NODE=http://127.0.0.1:8701

# 1. Node operator registers the organization; keep the returned token secret.
curl -s -X POST $NODE/v1/registry/organizations \
  -H "Authorization: Bearer $ADMIN" -H 'Content-Type: application/json' \
  -d '{"organizationId":"org:company-a","displayName":"Company A","country":"GH",
       "productCategories":["construction/roofing"]}'
# {"organization":{...signed record...},"organizationToken":"acn_org_..."}

# 2. The organization registers an agent with the capabilities it needs.
curl -s -X POST $NODE/v1/registry/agents -H "Authorization: Bearer $ORG_TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"agentId":"agent:company-a:procurement","organizationId":"org:company-a",
       "displayName":"Procurement","capabilities":["procurement.rfq","procurement.accept",
       "procurement.approve","procurement.order","procurement.goods.receive","payments.intent"]}'

# 3. It registers the agent's public key (generated on its own machine).
python -c "from acn_standard import generate_ed25519_keypair as g;import base64;p,q=g();\
print(base64.urlsafe_b64encode(p).decode().rstrip('='), base64.urlsafe_b64encode(q).decode().rstrip('='))"
curl -s -X POST "$NODE/v1/registry/agents/agent%3Acompany-a%3Aprocurement/credentials" \
  -H "Authorization: Bearer $ORG_TOKEN" -H 'Content-Type: application/json' \
  -d '{"keyId":"key:company-a:2026-01","algorithm":"Ed25519","publicKey":"<public>",
       "notBefore":"2026-12-01T00:00:00Z","expiresAt":"2027-12-01T00:00:00Z"}'

# 4. Find a supplier anywhere in the federation, then request a connection.
curl -s "$NODE/v1/directory/organizations?category=construction/roofing&scope=network"
curl -s -X POST $NODE/v1/connections -H "Authorization: Bearer $ORG_TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"buyer":"org:company-a","seller":"org:company-b",
       "capabilities":["procurement.rfq","procurement.quotation"]}'
# the supplier accepts on its own node: POST /v1/connections/{id}/decision {"decision":"accepted"}
```

From there the agent signs envelopes and submits them to `POST /v1/messages`
on its own node, and pulls what it receives from `POST /v1/delivery/claims`
(see [SDKs](#sdks)).

### Embedding

```python
from acn_standard.node import Node, NodeConfig
from acn_standard.node.http import serve

node = Node(NodeConfig(node_id="node:test", url="http://127.0.0.1:8700",
                       admin_token="x" * 32, key_file=None))
serve(node).serve_forever()     # or drive node.submit(...), node.registry... directly
```

### How a cross-node message works

```text
buyer agent ──POST /v1/messages──► node:accra ──POST /v1/federation/messages──► node:lagos ──► supplier inbox
                                   1 verify sender (own registry)               1 authenticate node:accra
                                   2 resolve recipient from node:lagos          2 resolve sender from node:accra
                                   3 authorize against the connection          3 verify signature, authorize
                                   4 prepare on own ledger (nothing written)    4 commit on own ledger
                                   6 commit only after lagos answers 200  ◄──── 5 200 {status, duplicate}
```

Both nodes run the same engine on the same envelopes, so they hold identical
transaction state. If node:lagos is unreachable, node:accra answers `503` and
commits nothing; the agent retries the identical envelope and it is applied
exactly once. Details: [`federation.md`](specification/federation.md).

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
them identical. The "Capability" row is what the sending agent must hold, and
what a partner connection must cover, for the document to be authorized
([`connections-and-authorization.md`](specification/connections-and-authorization.md)).

### 1. `request_for_quote`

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

### 2. `quotation`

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

### 3. `quotation_counteroffer`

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

### 4. `quotation_acceptance`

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

### 5. `approval_evidence`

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

### 6. `purchase_order`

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

### 7. `order_acknowledgement`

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

### 8. `transaction_cancellation`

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

### 9. `order_cancellation_request`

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

### 10. `order_cancellation_response`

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

### 11. `fulfillment_status`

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

### 12. `shipment_notice`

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

### 13. `goods_receipt`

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

### 14. `invoice`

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

### 15. `payment_intent`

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

### 16. `payment_result`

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

### 17. `settlement_confirmation`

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

### 18. `dispute_opened`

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

### 19. `dispute_resolved`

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

### 20. `return_authorization`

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

### 21. `return_receipt`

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

### 22. `credit_note`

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
| `TransactionLedger.prepare(wire)` / `.commit(prepared)` | `submit` split in two: every check and the state change, then the write. A federating node prepares, forwards to the recipient's node, and commits only once that node accepts. `PreparedSubmission.duplicate` is true for a retry, which has nothing to commit. |
| `encode_transaction` / `decode_transaction` | Lossless JSON form of a transaction for persistent stores (decimals, datetimes and tuples are tagged). |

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

Every endpoint below is normative except where marked *recommended*
(registration is node administration; nodes should offer this interface so
tools work everywhere, and the reference node implements it exactly). Path
identifiers are percent-encoded: `agent:company-a:procurement` →
`agent%3Acompany-a%3Aprocurement`.

| Method and path | Auth | Purpose | Spec |
|---|---|---|---|
| `GET /health` | — | Liveness | — |
| `GET /.well-known/acn` | — | Discovery: node id, keys, profiles, versions | [federation](specification/federation.md) |
| `GET /.well-known/agent-card.json` | — | A2A Agent Card | [a2a](specification/a2a-binding.md) |
| `GET /.well-known/acn-jwks.json` | — | Agent Card signing key, when the card is signed | [a2a](specification/a2a-binding.md) |
| `POST /v1/messages` | signed envelope | Submit a document (sender must be homed on this node) | [participation](specification/participation-and-transports.md) |
| `POST /a2a/v1/message:send` | signed envelope | Submit inside an A2A 1.0 message | [a2a](specification/a2a-binding.md) |
| `POST /v1/registry/organizations` | node admin *(or open registration)* | Register an organization — *recommended* | [registry](specification/registry.md) |
| `GET /v1/registry/organizations/{organizationId}` | — | Signed organization record | [registry](specification/registry.md) |
| `POST /v1/registry/organizations/{organizationId}/profile` | organization | Update profile — *recommended* | [registry](specification/registry.md) |
| `POST /v1/registry/organizations/{organizationId}/status` | node admin | Suspend or reactivate — *recommended* | [registry](specification/registry.md) |
| `POST /v1/registry/organizations/{organizationId}/verification` | node admin | Set verification level — *recommended* | [registry](specification/registry.md) |
| `POST /v1/registry/agents` | organization | Register an agent — *recommended* | [registry](specification/registry.md) |
| `GET /v1/registry/agents/{agentId}` | — | Signed agent record with public keys | [registry](specification/registry.md) |
| `POST /v1/registry/agents/{agentId}/credentials` | organization | Add a public key — *recommended* | [registry](specification/registry.md) |
| `POST /v1/registry/agents/{agentId}/revoke` | organization | Revoke an agent — *recommended* | [registry](specification/registry.md) |
| `POST /v1/registry/credentials/{keyId}/revoke` | organization | Revoke a key — *recommended* | [registry](specification/registry.md) |
| `GET /v1/directory/agents` | — | Find agents | [directory](specification/directory.md) |
| `GET /v1/directory/organizations` | — | Find organizations | [directory](specification/directory.md) |
| `POST /v1/connections` | organization (buyer) | Request a connection | [connections](specification/connections-and-authorization.md) |
| `GET /v1/connections` | organization | List the organization's connections | [connections](specification/connections-and-authorization.md) |
| `POST /v1/connections/{connectionId}/decision` | organization (party) | Accept, reject or revoke | [connections](specification/connections-and-authorization.md) |
| `POST /v1/delivery/claims` | agent proof | Lease inbound deliveries | [inbox](specification/delivery-inbox.md) |
| `POST /v1/delivery/{deliveryId}/ack` | agent proof | Complete a delivery | [inbox](specification/delivery-inbox.md) |
| `POST /v1/delivery/{deliveryId}/reject` | agent proof | Return a delivery to the queue | [inbox](specification/delivery-inbox.md) |
| `POST /v1/transactions/{transactionId}/status` | agent proof | Read a transaction as a participant | [inbox](specification/delivery-inbox.md) |
| `POST /v1/federation/messages` | node proof | A peer forwards a message | [federation](specification/federation.md) |
| `POST /v1/federation/connections` | node proof | A peer forwards a new connection | [federation](specification/federation.md) |
| `POST /v1/federation/connections/{connectionId}/decision` | node proof | A peer forwards a connection decision | [federation](specification/federation.md) |

**Auth kinds.** *Node admin*: `Authorization: Bearer <ACN_NODE_ADMIN_TOKEN>`.
*Organization*: `Authorization: Bearer <organizationToken>` from registration.
*Agent proof*: a `proof` object in the body ([Agent operation proofs](#agent-operation-proofs)).
*Node proof*: the `ACN-Node-Proof` header ([Federation](#federation-endpoints)).
*Signed envelope*: the envelope's own `signature`.

ACN Cloud serves additional marketplace, finance and operator endpoints.
Those belong to that service, not to this standard.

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
  "nodeId": "node:accra-1",
  "nodeUrl": "https://acn.accra.example",
  "nodeKeys": [{"keyId": "key:node:accra-1", "algorithm": "Ed25519", "publicKey": "<base64url>"}],
  "supportedVersions": ["0.1"],
  "defaultVersion": "0.1",
  "profiles": ["document", "transaction-execution", "registry", "directory", "connections", "inbox", "federation"],
  "transports": ["direct-http", "a2a-artifact"],
  "securityProfiles": ["Ed25519"],
  "messageEndpoint": "/v1/messages",
  "documentTypes": ["request_for_quote", "quotation", "...all 22..."],
  "maxCounteroffers": 20,
  "registration": {"open": false},
  "federation": {"peers": [{"nodeId": "node:lagos-1", "url": "https://acn.lagos.example"}]}
}
```

`maxCounteroffers` is required only when the bound differs from 20. Discovery
is informational; a receiver still validates every envelope.

### `POST /v1/messages`

Request body: one signed envelope. The sender must be homed on this node;
when the recipient is homed on a peer, the node forwards it and answers with
the outcome from both sides.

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
| `401` | Signature invalid; key unknown, revoked or expired; sender or its organization inactive |
| `403` | Sender not homed on this node, sender lacks the capability, no connection covers the document, recipient inactive, or local policy refused |
| `409` | Well formed but illegal in the transaction's state, or idempotency key reused with a different envelope |
| `413` | Body exceeds the size limit |
| `422` | Envelope or document invalid, or the recipient is not registered anywhere in the federation |
| `426` | Unsupported `ACN-Version` |
| `429` | Rate limited; honour `Retry-After` |
| `503` | The recipient's node could not be reached, or the transaction is busy. Nothing was committed; resend the identical envelope |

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

### Registry

`POST /v1/registry/organizations` (node admin)

```json
{"organizationId": "org:company-a", "displayName": "Company A", "country": "GH",
 "description": "Roofing distributor", "productCategories": ["construction/roofing"]}
```

`201`:

```json
{
  "organization": {
    "organizationId": "org:company-a",
    "displayName": "Company A",
    "status": "active",
    "homeNode": "node:accra-1",
    "productCategories": ["construction/roofing"],
    "verification": {"level": "none"},
    "country": "GH",
    "description": "Roofing distributor",
    "validUntil": "2026-12-08T10:01:00Z",
    "nodeProof": {"nodeId": "node:accra-1", "keyId": "key:node:accra-1",
                  "createdAt": "2026-12-08T10:00:00Z", "signature": "<base64url>"}
  },
  "organizationToken": "acn_org_<secret, shown once>"
}
```

`POST /v1/registry/agents` (organization) —
`{"agentId", "organizationId", "displayName", "capabilities": [...]}` → `201` agent record.

`POST /v1/registry/agents/{agentId}/credentials` (organization) —
`{"keyId", "algorithm": "Ed25519", "publicKey": "<base64url raw 32 bytes>", "notBefore", "expiresAt"}`
→ `201` agent record.

`GET /v1/registry/agents/{agentId}` →

```json
{
  "agentId": "agent:company-a:procurement",
  "organizationId": "org:company-a",
  "organizationStatus": "active",
  "displayName": "Procurement",
  "capabilities": ["procurement.accept", "procurement.rfq"],
  "status": "active",
  "homeNode": "node:accra-1",
  "credentials": [{"keyId": "key:company-a:2026-01", "algorithm": "Ed25519",
                   "publicKey": "<base64url>", "notBefore": "2026-12-01T00:00:00Z",
                   "expiresAt": "2027-12-01T00:00:00Z", "status": "active"}],
  "validUntil": "2026-12-08T10:01:00Z",
  "nodeProof": {"nodeId": "node:accra-1", "...": "..."}
}
```

`status` → `{"status": "active" | "suspended"}`; `verification` →
`{"level": "none" | "self-declared" | "node-verified"}`; `profile` → any of
`displayName`, `country`, `description`, `productCategories`; the two
`revoke` calls take an empty body. All return the updated signed record.

Verify any record yourself:

```python
from acn_standard.node.identity import verify_record, unb64url
keys = {k["keyId"]: unb64url(k["publicKey"]) for k in discovery["nodeKeys"]}
verify_record(record, discovery["nodeId"], keys)      # raises if forged, altered or expired
```

### Directory

`GET /v1/directory/agents?capability=procurement.quotation&organizationId=&q=&scope=network`
→ `{"agents": [signed agent records], "nodes": ["node:accra-1", "node:lagos-1"], "unreachableNodes": []}`

`GET /v1/directory/organizations?category=construction/roofing&country=GH&q=&scope=local`
→ `{"organizations": [signed organization records], "nodes": [...], "unreachableNodes": [...]}`

`scope=local` (default) lists records homed on the node; `scope=network`
also asks every peer and merges records whose signatures verify. Only active
agents and organizations are listed. No ranking is applied.

### Connections

`POST /v1/connections` (buyer's organization token)

```json
{"buyer": "org:company-a", "seller": "org:company-b",
 "capabilities": ["procurement.rfq", "procurement.quotation", "procurement.accept"],
 "productCategories": ["construction/roofing"], "expiresInDays": 14}
```

`201`:

```json
{"connectionId": "connection:9f3c...", "buyer": "org:company-a", "seller": "org:company-b",
 "buyerNode": "node:accra-1", "sellerNode": "node:lagos-1",
 "capabilities": ["procurement.accept", "procurement.quotation", "procurement.rfq"],
 "productCategories": ["construction/roofing"], "status": "pending",
 "createdAt": "2026-12-08T10:00:00Z", "expiresAt": "2026-12-22T10:00:00Z"}
```

`POST /v1/connections/{connectionId}/decision` —
`{"decision": "accepted" | "rejected" | "revoked", "reason": "optional"}` → `200`
connection with `status`, `decidedBy`, `updatedAt`. Only the seller accepts
or rejects a pending request; either party revokes.

`GET /v1/connections` → `{"connections": [...]}`, newest first.

A document is authorized when the sender holds the capability for its type
and an accepted connection between the two organizations covers that
capability (and the declared product categories, if both list any). Same
organization needs no connection.

### Delivery inbox

An agent pulls what it receives from its own home node; it needs no public
endpoint.

`POST /v1/delivery/claims`

```json
{"proof": {"...": "proof for operation delivery.claim"}, "limit": 10, "leaseSeconds": 60}
```

```json
{
  "deliveries": [{
    "deliveryId": "dlv_5f9449b1d61543a398979287865312af",
    "messageId": "msg_quote00001",
    "transactionId": "txn_purchase0001",
    "leaseId": "lease_0c9a4e1b2d3f4a5b6c7d8e9f0a1b2c3d",
    "leaseUntil": "2026-12-08T10:01:00Z",
    "attempt": 1,
    "envelope": {"...": "the signed envelope"}
  }]
}
```

`POST /v1/delivery/{deliveryId}/ack` — `{"proof": {...}, "leaseId": "lease_..."}` →
`{"deliveryId": "...", "status": "acknowledged", "duplicate": false}`.

`POST /v1/delivery/{deliveryId}/reject` — `{"proof": {...}, "leaseId": "...", "reason": "ERP offline"}`
→ `{"deliveryId": "...", "status": "pending"}`.

`limit` 1–100, `leaseSeconds` 1–300. An expired lease puts the delivery back
in the queue with `attempt` incremented, so delivery is at-least-once:
process by `messageId`. A missing, expired or foreign lease is `409`.

### Transaction status

`POST /v1/transactions/{transactionId}/status` — `{"proof": {...}}` signed for
`transaction.read:<transactionId>`, buyer or supplier only:

```json
{"transactionId": "txn_purchase0001", "buyer": "agent:company-a:procurement",
 "supplier": "agent:company-b:sales", "currency": "GHS", "status": "settled",
 "negotiationRound": 0, "fulfillmentStatus": "delivered", "paymentStatus": "captured",
 "settlementStatus": "settled", "disputeStatus": null, "returnStatus": null,
 "messageIds": ["msg_rfq000001", "msg_quote00001", "..."]}
```

In a federated transaction both home nodes return the same answer.

### Federation endpoints

Sent only by peer nodes, each request carrying `ACN-Node-Proof`: unpadded
base64url of `{"nodeId", "keyId", "timestamp", "nonce", "signature"}`, where
the signature covers

```text
acn-node-proof-v1\n<METHOD>\n<path-and-query>\n<nodeId>\n<timestamp>\n<nonce>\n<hex SHA-256 of body>
```

| Endpoint | Body | Receiver checks |
|---|---|---|
| `POST /v1/federation/messages` | the signed envelope, unchanged | proof; sender homed on the forwarding node; signature against the sender's record from that node; recipient homed here; authorization against its own copy of the connection |
| `POST /v1/federation/connections` | the pending connection record | proof; seller homed here; `buyerNode` is the forwarding node |
| `POST /v1/federation/connections/{connectionId}/decision` | `{"decision", "decidedBy", "reason"?}` | proof; forwarding node is the home of `decidedBy`; connection rules |

All three are idempotent. Unknown peer, bad signature, stale timestamp or a
reused nonce is `401`.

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

## Command-line tools

Both are installed with the Python package.

### `acn-conformance`

Every command prints one JSON object and exits `0` when conformant, `1`
otherwise.

| Command | Does |
|---|---|
| `acn-conformance validate FILE` | Validate one envelope. |
| `acn-conformance validate-a2a FILE` | Validate an A2A `SendMessage` request carrying an envelope. |
| `acn-conformance verify FILE --public-key KEY` | Validate and verify the signature (`KEY`: base64url raw Ed25519 public key). |
| `acn-conformance suite DIRECTORY` | Validate every `*.json` envelope in a directory. |
| `acn-conformance sequences [DIRECTORY]` | Run sequence scenarios against the reference engine (default: the bundled set). |
| `acn-conformance node URL --admin-token T [--peer URL --peer-admin-token T]` | Live run against a node, or a federated pair ([`node-conformance.md`](specification/node-conformance.md)). |

```bash
$ acn-conformance node https://a.example --admin-token "$A" --peer https://b.example --peer-admin-token "$B"
{"conformant":true,"specVersion":"0.1","checks":[{"name":"node: GET /.well-known/acn answers","passed":true,"detail":""}, ...]}
```

`python py/tools/live_conformance.py URL [--public-key KEY]` is a lighter
probe of discovery, the Agent Card and version negotiation that needs no
admin token.

### `acn-node`

Runs a reference node, configured entirely by `ACN_NODE_*` environment
variables (next section). `acn-node --print-config` prints the effective
configuration with secrets redacted.

## Configuration and environment variables

**The library, SDKs and `acn-conformance` read no environment variables.**
Everything is passed explicitly, so a portable agent never picks up a
deployment's settings by accident.

| Where | Setting | How it is supplied |
|---|---|---|
| `AcnClient` (Python) | `base_url`, `timeout`, `retry_attempts`, `retry_delay` | Constructor arguments |
| `AcnClient` (TypeScript) | `baseUrl`, `retries`, `timeoutMs` | Constructor arguments |
| Signing | private key bytes, `keyId` | Function arguments; load from your own secret store |
| Ledger | store, governance hook | `TransactionLedger(store, governance)` |
| Negotiation bound | `MAX_COUNTEROFFERS` | Subclass `CommerceTransaction` |

### `acn-node` environment variables

| Variable | Default | Meaning |
|---|---|---|
| `ACN_NODE_ID` | *required* | This node's id, `node:<lowercase id>`, e.g. `node:accra-1`. Never change it once peers know it. |
| `ACN_NODE_ADMIN_TOKEN` | *required unless open registration* | Bearer token for registration and node administration; at least 16 characters. |
| `ACN_NODE_OPEN_REGISTRATION` | `false` | `true` lets anyone register an organization without the admin token. |
| `ACN_NODE_HOST` | `127.0.0.1` | Interface to listen on. Use `0.0.0.0` behind a proxy or in a container. |
| `ACN_NODE_PORT` | `8700` | Port to listen on. |
| `ACN_NODE_URL` | `http://<host>:<port>` | Public base URL, published in discovery and the Agent Card. Set it to the HTTPS URL peers use. |
| `ACN_NODE_KEY_FILE` | `acn-node.key` | Node signing key (unpadded base64url raw Ed25519), created with mode `0600` on first start. Back it up: losing it changes the node's identity. Empty: in-memory key. |
| `ACN_NODE_DATABASE` | *(empty: in memory)* | SQLite file for registry, connections, deliveries and transactions. |
| `ACN_NODE_PEERS` | *(empty)* | Comma-separated peer base URLs, each optionally `#<base64url public key>` to pin it. Plain `http` only for loopback addresses. |
| `ACN_NODE_CLOCK_SKEW_SECONDS` | `300` | Allowed skew for envelope signatures, agent proofs and node proofs. |
| `ACN_NODE_RECORD_TTL_SECONDS` | `60` | `validUntil` on records this node signs; bounds how long a revocation takes to reach peers. |
| `ACN_NODE_FEDERATION_TIMEOUT_SECONDS` | `10` | Timeout for requests to peers. |
| `ACN_NODE_LOCK_TIMEOUT_SECONDS` | `5` | How long a submission waits for its transaction's lock before answering `503`. Keep it below the federation timeout. |
| `ACN_NODE_LEASE_SECONDS` | `60` | Default delivery lease when a claim does not set `leaseSeconds`. |
| `ACN_NODE_MAX_BODY_BYTES` | `1048576` | Largest request body accepted (`413` above it). |

### CI variables

| Name | Workflow | Purpose |
|---|---|---|
| `NPM_SCOPE` | `npm-ci.yml` | npm scope the package publishes under (`@agent-commerce-network`) |
| `NPM_TOKEN` (secret) | `npm-ci.yml` | npm publish token, exposed as `NODE_AUTH_TOKEN` |
| `pypi-release` (environment) | `python-ci.yml` | PyPI Trusted Publishing; no token is stored |

ACN Cloud has its own configuration, documented in that service.

## Conformance

| Profile | Corpus or run | An implementation must |
|---|---|---|
| Document | `conformance/valid/*.json` (26) | accept every file |
| Document | `conformance/invalid/*.json` (6) | reject every file |
| Transaction execution | `conformance/sequences/*.json` (36) | produce every expected outcome and state |
| Registry, directory, connections, inbox | `acn-conformance node URL` | pass every check against one node |
| Federation | `acn-conformance node A --peer B` | pass paired with an independent node, in both orders |
| Signed profile | — | sign and verify per the security profile |

Corpus paths are relative to `py/src/acn_standard/`; the same files are in
the release archive. A profile becomes stable only when two independent
implementations pass it ([GOVERNANCE.md](GOVERNANCE.md)). To test a new
implementation against a known-good one, pair it with the reference node.

Running the offline suites in another language:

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
specification/                      normative prose
  overview.md                       scope, profiles, conformance
  procurement-lifecycle.md          commercial rules per document type
  transaction-execution.md          state machine, transitions, idempotency, scenarios
  security-profile.md               Ed25519 signatures and agent proofs
  registry.md                       records, signed records, resolution, registration
  directory.md                      finding agents and organizations
  connections-and-authorization.md  capabilities, connections, the authorization rule
  delivery-inbox.md                 claim/lease/ack/reject, transaction reads
  federation.md                     node identity, peering, node proofs, forwarding
  node-conformance.md               the live conformance run
  versioning-and-errors.md, participation-and-transports.md, a2a-binding.md, network-extension.md
py/
  src/acn_standard/
    models.py, validation.py        envelope model and per-document validator
    lifecycle.py, ledger.py         transaction state machine; idempotent submission, stores
    scenarios.py                    sequence scenario runner
    capabilities.py                 capability per document type
    security.py, a2a.py, extensions.py, sdk.py
    harness.py                      live node conformance
    cli.py                          acn-conformance
    node/                           reference node (acn-node)
      node.py                       composition: submit, forward, receive, connections, directory
      registry.py                   organizations, agents, credentials, proofs
      connections.py                connections and the authorization rule
      inbox.py                      deliveries and leases
      federation.py                 peers, node proofs, remote resolution, binding
      identity.py                   node key, signed records, node proof format
      store.py                      memory and SQLite stores
      http.py, __main__.py          stdlib HTTP binding and entry point
    schemas/                        JSON Schemas (wire-shape source of truth)
    conformance/valid|invalid|sequences/
  tests/                            includes test_node.py: federation attacks, outages, restarts
  tools/                            build_sequences.py, build_release.py, generate_sbom.py, live_conformance.py
npm/                                TypeScript SDK
```

## Development and release

```bash
pip install -e '.[test]' black
python -m unittest discover -s py/tests -v     # what CI runs (starts real nodes on localhost)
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

| | Work |
|---|---|
| ✅ Done | Document contract, signing profile, A2A binding, transaction engine, idempotent ledger, sequence conformance |
| ✅ Done | Registry and key resolution, directory, capabilities and connections, delivery inbox, reference node with SQLite |
| ✅ Done | Federation between independently operated nodes; live conformance harness across two nodes |
| Next | ACN Cloud adopts the registry, directory, connections and federation endpoints, so it peers with self-hosted nodes as one node among many |
| Next | Validator and transaction engine in the TypeScript SDK; npm release |
| Next | Independent implementations and real-world pilot nodes; interoperability reports |
| Before 1.0 | Two independent implementations passing every profile; external governance review; federation-wide identifier namespaces |

## Governance, security and license

- [GOVERNANCE.md](GOVERNANCE.md) — how normative changes are made. Currently
  incubated by InceptionForce; not represented as an independent industry
  standard.
- [SECURITY.md](SECURITY.md) — reporting vulnerabilities and the threat
  boundary.
- [LICENSE](LICENSE) — Apache License 2.0.
