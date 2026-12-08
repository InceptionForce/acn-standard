# Federation 0.1

This document is normative for the **federation profile**: how independently
operated nodes recognize each other, resolve each other's participants, and
carry a transaction between a buyer on one node and a supplier on another.
Reference implementation: `acn_standard.node.federation`,
`acn_standard.node.node`.

The design goal is that no node — including one run by InceptionForce — is
required for two other nodes to trade, and no node can act for an
organization homed elsewhere.

## Node identity

A node has a `nodeId` (`^node:[a-z0-9][a-z0-9.-]{2,100}$`) and at least one
Ed25519 signing key. It publishes both in `GET /.well-known/acn`:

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
  "documentTypes": ["..."],
  "maxCounteroffers": 20,
  "registration": {"open": false},
  "federation": {"peers": [{"nodeId": "node:lagos-1", "url": "https://acn.lagos.example"}]}
}
```

A node keeps its signing key across restarts; changing it is a key rotation
that peers pinning the old key will refuse.

## Peering

Peering is explicit and per node. An operator configures the base URLs of the
nodes it federates with, optionally pinning each peer's public key
(`https://acn.lagos.example#<base64url key>`). A node:

- learns a peer's `nodeId` and keys from the peer's `/.well-known/acn`, over
  HTTPS (plain HTTP is acceptable only for loopback addresses);
- refuses a peer whose discovery does not present its pinned key, or that
  claims the node's own `nodeId`;
- re-reads discovery when a peer presents an unknown `keyId`, so peers can
  rotate keys.

Peering need not be symmetric for resolution and directory queries. Message
and connection forwarding require each node to have the other as a peer.

## Node request proofs

Every request one node sends to another's `/v1/federation/*` endpoints
carries the header `ACN-Node-Proof`: unpadded base64url of the compact JSON

```json
{"nodeId": "node:accra-1", "keyId": "key:node:accra-1", "timestamp": "2026-12-08T10:00:00Z",
 "nonce": "<16-128 chars>", "signature": "<base64url Ed25519>"}
```

The signed bytes are

```text
acn-node-proof-v1\n<METHOD>\n<path-and-query>\n<nodeId>\n<timestamp>\n<nonce>\n<lowercase hex SHA-256 of the body>
```

The receiver MUST check that `nodeId` is a configured peer, that the key is
one that peer publishes, that `timestamp` is within the allowed skew
(reference: 300 seconds), that the nonce has not been used by that node
within the skew window, and that the signature verifies over exactly the
received method, path and body. Failures answer `401`.

## Organization binding

An organization belongs to the first node that proves it is the home node —
by serving a valid signed record for it, or by forwarding a request on its
behalf. A node records that binding. It MUST then refuse:

- a record or request for that organization from any other node (`409`);
- a local registration of an organization bound to a peer (`409`);
- a peer's record for an organization homed on this node (`409`).

Federations SHOULD agree identifier namespaces out of band, for example
organization ids derived from a registered domain or business registration
number, so the first-claim rule is rarely exercised. Federation-wide
uniqueness without coordination is a non-goal of 0.1.

## Resolution across nodes

To resolve an agent or organization that is not local, a node queries its
peers' `GET /v1/registry/...` endpoints (`registry.md`). It accepts a record
only if the home node signed it. It refuses an identifier claimed by more
than one peer (`409`), and answers `503` if the identifier is unknown and a
peer could not be reached — the record may live on that peer. Records are
cached no longer than their `validUntil`.

## Forwarding a message

An agent always submits to its **own** home node. A node MUST refuse (`403`)
a message on `/v1/messages` whose sender is not homed on it.

When the recipient is homed on a peer, the sender's node:

1. validates the envelope, verifies the sender against its own registry,
   resolves the recipient, and applies the authorization rule;
2. **prepares** the document on its own ledger — every lifecycle and
   idempotency check, nothing written;
3. forwards the unchanged signed envelope:
   `POST /v1/federation/messages` with a node proof;
4. if the recipient's node answers `200`, **commits** locally and returns the
   result. If it answers `4xx`, returns that status and commits nothing. If it
   cannot be reached or answers `5xx`, returns `503` and commits nothing.

The recipient's node independently:

1. authenticates the forwarding node;
2. refuses (`403`) if the sender is homed on itself, if the sender cannot be
   resolved, or if the forwarding node is not the sender's home node;
3. verifies the signature against the sender's record from its home node;
4. requires the recipient to be homed on itself (`403`);
5. applies the authorization rule against its own copy of the connection;
6. submits to its own ledger and queues a delivery for the recipient.

Both nodes therefore run the same engine (`transaction-execution.md`) on the
same envelopes in the same order and hold identical transaction state. A
document is never committed on the sender's side unless the recipient's side
accepted it. A retry after a timeout is safe: the recipient's node answers
`duplicate: true` and the sender's node then commits.

Nodes SHOULD serialize submissions per transaction. When a node cannot take
a transaction's lock in time it answers `503`, which the caller retries; this
is how two nodes forwarding on the same transaction at the same moment avoid
waiting on each other indefinitely.

## Forwarding connections

`POST /v1/federation/connections` carries a new pending connection from the
buyer's home node to the seller's. The receiver requires the seller to be
homed on itself, `buyerNode` to equal the forwarding node, and binds the
buyer organization to that node.

`POST /v1/federation/connections/{connectionId}/decision` carries
`{"decision", "decidedBy", "reason"?}` from the deciding organization's home
node. The receiver requires the forwarding node to be the home of
`decidedBy` and applies the connection rules (`connections-and-authorization.md`).

Both are idempotent: forwarding an identical record or an already-applied
decision again succeeds without change.

## Federation endpoints

| Method and path | Sent by | Body | Result |
|---|---|---|---|
| `POST /v1/federation/messages` | sender's home node | signed envelope | `200` `{transaction_id, message_id, status, duplicate}` |
| `POST /v1/federation/connections` | buyer's home node | connection record | `201` connection |
| `POST /v1/federation/connections/{connectionId}/decision` | deciding party's home node | `{decision, decidedBy, reason?}` | `200` connection |

## Limits of 0.1

- Peering is configured; there is no automatic node discovery.
- Organization identifiers are unique by first claim, not by a global
  registry.
- A transaction involves exactly two nodes: the buyer's and the supplier's.
- Revocation reaches other nodes within the home node's record lifetime.
