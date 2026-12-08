# Registry and key resolution 0.1

This document is normative for the **registry profile**. It defines how
organizations, agents and credentials are represented, how anyone resolves an
agent's public keys from its home node, and — as a RECOMMENDED interface —
how a node registers them. Reference implementation:
`acn_standard.node.registry`.

## Home node

Every organization has exactly one **home node**: the node it registered
with. The organization's agents and credentials are homed on the same node.
The home node is the only authority for those records. Other nodes learn
them by resolution (below) and MUST NOT accept a copy signed by anyone else.

A node is identified by a `nodeId` matching `^node:[a-z0-9][a-z0-9.-]{2,100}$`
and publishes its signing keys in `GET /.well-known/acn` (`federation.md`).

## Identifiers

| Identifier | Pattern |
|---|---|
| `organizationId` | `^org:[A-Za-z0-9._-]{3,120}$` |
| `agentId` | `^agent:[A-Za-z0-9._:-]{3,240}$` |
| `keyId` | `^key:[A-Za-z0-9._:-]{3,240}$` |
| capability | `^[a-z][a-z0-9._-]{1,80}$` |
| product category | `^[a-z0-9][a-z0-9._/-]{0,99}$` |

Within one federation an `organizationId`, `agentId` or `keyId` MUST be
unique. A node MUST refuse to register an organization already bound to
another node (`federation.md`, *Organization binding*).

## Signed records

Records served for resolution are signed by the home node:

```json
{
  "...": "record fields",
  "homeNode": "node:accra-1",
  "validUntil": "2026-12-08T10:01:00Z",
  "nodeProof": {
    "nodeId": "node:accra-1",
    "keyId": "key:node:accra-1",
    "createdAt": "2026-12-08T10:00:00Z",
    "signature": "<unpadded base64url Ed25519>"
  }
}
```

The signature covers the record without `nodeProof`, serialized as UTF-8 JSON
with keys sorted by code point and compact separators — the same canonical
form as envelopes. A verifier MUST check that `nodeProof.nodeId` equals
`homeNode`, that the key is one the home node publishes, that the signature
is valid, and that `validUntil` is in the future. A verifier MAY cache a
record until `validUntil` and MUST NOT use it after. Home nodes SHOULD keep
`validUntil` short (the reference node uses 60 seconds) because it bounds how
long a revocation takes to reach other nodes.

### Organization record

| Field | Meaning |
|---|---|
| `organizationId`, `displayName` | Identity |
| `status` | `active` or `suspended` |
| `homeNode` | The authoritative node |
| `country` | Optional ISO 3166-1 alpha-2 |
| `description` | Optional, up to 1000 characters |
| `productCategories` | Up to 100 category ids the organization trades in |
| `verification.level` | `none`, `self-declared` or `node-verified` |
| `verification.attestedBy`, `attestedAt` | Present for `node-verified`: which node vouches, and when |

How a node decides an organization is `node-verified` — KYC/KYB, a business
registry lookup, an association membership — is outside this standard. The
record only states which node vouches for it.

### Agent record

| Field | Meaning |
|---|---|
| `agentId`, `organizationId`, `displayName` | Identity |
| `capabilities` | Capabilities the organization granted this agent (`connections-and-authorization.md`) |
| `status` | `active` or `revoked` |
| `organizationStatus` | The owning organization's `status`, so one record answers "may this agent act?" |
| `homeNode` | The authoritative node |
| `credentials[]` | Every credential: `keyId`, `algorithm` (`Ed25519`), `publicKey` (raw 32 bytes, unpadded base64url), `notBefore`, `expiresAt`, `status` (`active`/`revoked`) |

## Resolution (normative)

| Method and path | Auth | Returns |
|---|---|---|
| `GET /v1/registry/agents/{agentId}` | none | Signed agent record, `404` if not homed here |
| `GET /v1/registry/organizations/{organizationId}` | none | Signed organization record, `404` if not homed here |

Path identifiers are percent-encoded (`agent%3Acompany-a%3Aprocurement`).

To verify an envelope, a node resolves the sender's agent record and applies
`security-profile.md`: the agent and its organization are active, the
`signature.keyId` is one of the agent's credentials, that credential is
active and inside its validity window, the signature time is within the
allowed skew, the signature verifies, and the agent holds the capability for
the document type. If a cached record fails only because the key is unknown,
the verifier SHOULD fetch a fresh record once before refusing, so a newly
rotated key is honoured.

## Registration (recommended interface)

Who may join a node is the node's decision, like an email provider deciding
who may open an account. Nodes SHOULD offer this interface so tools work
against any node. The reference node implements it exactly.

| Method and path | Auth | Body | Result |
|---|---|---|---|
| `POST /v1/registry/organizations` | node admin bearer (or none, if the node allows open registration) | `organizationId`, `displayName`, optional `country`, `description`, `productCategories` | `201` `{organization, organizationToken}` |
| `POST /v1/registry/organizations/{id}/profile` | organization bearer | any of `displayName`, `country`, `description`, `productCategories` | `200` organization record |
| `POST /v1/registry/organizations/{id}/status` | node admin | `{"status": "active" \| "suspended"}` | `200` organization record |
| `POST /v1/registry/organizations/{id}/verification` | node admin | `{"level": "none" \| "self-declared" \| "node-verified"}` | `200` organization record |
| `POST /v1/registry/agents` | organization bearer | `agentId`, `organizationId`, `displayName`, `capabilities` | `201` agent record |
| `POST /v1/registry/agents/{agentId}/credentials` | organization bearer | `keyId`, `algorithm`, `publicKey`, `notBefore`, `expiresAt` | `201` agent record |
| `POST /v1/registry/agents/{agentId}/revoke` | organization bearer | — | `200` agent record |
| `POST /v1/registry/credentials/{keyId}/revoke` | organization bearer | — | `200` agent record |

`organizationToken` is a secret bearer token returned once. The node stores
only its hash. It authorizes managing that organization's agents,
credentials, profile and connections. Private keys never reach the node: the
organization generates each key pair and registers only the public key.

Errors: `401` missing or wrong token, `403` token for a different
organization or inactive organization, `404` unknown record, `409` identifier
already registered (here, or bound to another node), `422` invalid fields.

Key rotation: register the new credential, start signing with it, then revoke
the old one once in-flight messages have completed.
