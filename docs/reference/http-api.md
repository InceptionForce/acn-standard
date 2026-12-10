# HTTP API

[Docs home](../README.md) · [Reference](README.md)


**Machine-readable:** [`specification/openapi.json`](../../specification/openapi.json)
is the OpenAPI 3.1 description of every endpoint on this page. Use it to
generate a client in any language (for example with OpenAPI Generator), to
import the API into Postman or Insomnia, or to browse it in Swagger UI or
Redoc. CI checks it against the reference node's routes and against every
response from a live two-node conformance run, so it stays true.

Every endpoint below is normative except where marked *recommended*
(registration is node administration; nodes should offer this interface so
tools work everywhere, and the reference node implements it exactly). Path
identifiers are percent-encoded: `agent:company-a:procurement` →
`agent%3Acompany-a%3Aprocurement`.

| Method and path | Auth | Purpose | Spec |
|---|---|---|---|
| `GET /health` | — | Liveness | — |
| `GET /.well-known/acn` | — | Discovery: node id, keys, profiles, versions | [federation](../../specification/federation.md) |
| `GET /.well-known/agent-card.json` | — | A2A Agent Card | [a2a](../../specification/a2a-binding.md) |
| `GET /.well-known/acn-jwks.json` | — | Agent Card signing key, when the card is signed | [a2a](../../specification/a2a-binding.md) |
| `POST /v1/messages` | signed envelope | Submit a document (sender must be homed on this node) | [participation](../../specification/participation-and-transports.md) |
| `POST /a2a/v1/message:send` | signed envelope | Submit inside an A2A 1.0 message | [a2a](../../specification/a2a-binding.md) |
| `POST /v1/registry/organizations` | node admin *(or open registration)* | Register an organization — *recommended* | [registry](../../specification/registry.md) |
| `GET /v1/registry/organizations/{organizationId}` | — | Signed organization record | [registry](../../specification/registry.md) |
| `POST /v1/registry/organizations/{organizationId}/profile` | organization | Update profile — *recommended* | [registry](../../specification/registry.md) |
| `POST /v1/registry/organizations/{organizationId}/status` | node admin | Suspend or reactivate — *recommended* | [registry](../../specification/registry.md) |
| `POST /v1/registry/organizations/{organizationId}/verification` | node admin | Set verification level — *recommended* | [registry](../../specification/registry.md) |
| `POST /v1/registry/agents` | organization | Register an agent — *recommended* | [registry](../../specification/registry.md) |
| `GET /v1/registry/agents/{agentId}` | — | Signed agent record with public keys | [registry](../../specification/registry.md) |
| `POST /v1/registry/agents/{agentId}/credentials` | organization | Add a public key — *recommended* | [registry](../../specification/registry.md) |
| `POST /v1/registry/agents/{agentId}/revoke` | organization | Revoke an agent — *recommended* | [registry](../../specification/registry.md) |
| `POST /v1/registry/credentials/{keyId}/revoke` | organization | Revoke a key — *recommended* | [registry](../../specification/registry.md) |
| `GET /v1/directory/agents` | — | Find agents | [directory](../../specification/directory.md) |
| `GET /v1/directory/organizations` | — | Find organizations | [directory](../../specification/directory.md) |
| `POST /v1/connections` | organization (buyer) | Request a connection | [connections](../../specification/connections-and-authorization.md) |
| `GET /v1/connections` | organization | List the organization's connections | [connections](../../specification/connections-and-authorization.md) |
| `POST /v1/connections/{connectionId}/decision` | organization (party) | Accept, reject or revoke | [connections](../../specification/connections-and-authorization.md) |
| `POST /v1/delivery/claims` | agent proof | Lease inbound deliveries | [inbox](../../specification/delivery-inbox.md) |
| `POST /v1/delivery/{deliveryId}/ack` | agent proof | Complete a delivery | [inbox](../../specification/delivery-inbox.md) |
| `POST /v1/delivery/{deliveryId}/reject` | agent proof | Return a delivery to the queue | [inbox](../../specification/delivery-inbox.md) |
| `POST /v1/transactions/{transactionId}/status` | agent proof | Read a transaction as a participant | [inbox](../../specification/delivery-inbox.md) |
| `POST /v1/federation/messages` | node proof | A peer forwards a message | [federation](../../specification/federation.md) |
| `POST /v1/federation/connections` | node proof | A peer forwards a new connection | [federation](../../specification/federation.md) |
| `POST /v1/federation/connections/{connectionId}/decision` | node proof | A peer forwards a connection decision | [federation](../../specification/federation.md) |

**Auth kinds.** *Node admin*: `Authorization: Bearer <ACN_NODE_ADMIN_TOKEN>`.
*Organization*: `Authorization: Bearer <organizationToken>` from registration.
*Agent proof*: a `proof` object in the body ([Agent operation proofs](security.md#agent-operation-proofs)).
*Node proof*: the `ACN-Node-Proof` header ([Federation](#federation-endpoints)).
*Signed envelope*: the envelope's own `signature`.

ACN Cloud serves additional marketplace, finance and operator endpoints.
Those belong to that service, not to this standard.

## Headers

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

## `GET /.well-known/acn`

```json
{
  "network": "Open Agentic Commerce Network",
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

## `POST /v1/messages`

Request body: one signed envelope. The sender must be homed on this node;
when the recipient is homed on a peer, the node forwards it and answers with
the outcome from both sides.

```http
POST /v1/messages
Content-Type: application/json
ACN-Version: 0.1
```

Response `200`, or `202` — both mean accepted; ACN Cloud answers `202`:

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
| `200` / `202` | Accepted, or an identical retry (`duplicate: true`) |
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

## `POST /a2a/v1/message:send`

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
[`a2a-binding.md`](../../specification/a2a-binding.md).

## `GET /.well-known/agent-card.json` and `/.well-known/acn-jwks.json`

The Agent Card advertises the `HTTP+JSON` interface at `/a2a/v1`, the ACN
extension as required, and input/output modes `application/vnd.acn+json` /
`application/vnd.acn.result+json`. When signed, its JWS key is published as:

```json
{"keys": [{"kty": "OKP", "crv": "Ed25519", "use": "sig", "alg": "EdDSA",
           "kid": "card-key-1", "x": "<base64url public key>"}]}
```

## Registry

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
from open_acn.node.identity import verify_record, unb64url
keys = {k["keyId"]: unb64url(k["publicKey"]) for k in discovery["nodeKeys"]}
verify_record(record, discovery["nodeId"], keys)      # raises if forged, altered or expired
```

## Directory

`GET /v1/directory/agents?capability=procurement.quotation&organizationId=&q=&scope=network`
→ `{"agents": [signed agent records], "nodes": ["node:accra-1", "node:lagos-1"], "unreachableNodes": []}`

`GET /v1/directory/organizations?category=construction/roofing&country=GH&q=&scope=local`
→ `{"organizations": [signed organization records], "nodes": [...], "unreachableNodes": [...]}`

`scope=local` (default) lists records homed on the node; `scope=network`
also asks every peer and merges records whose signatures verify. Only active
agents and organizations are listed. No ranking is applied.

## Connections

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

## Delivery inbox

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

## Transaction status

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

## Federation endpoints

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
