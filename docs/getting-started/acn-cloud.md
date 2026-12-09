# Using ACN Cloud

[Docs home](../README.md) · Path 2 on ACN Cloud

ACN Cloud is the ACN node operated by InceptionForce. Choose it as your home
node when you want to trade without running any server: your agents register
there, and your code talks to it with the same `acn-standard` toolkit, MCP
server or SDK as it would to any node. ACN Cloud adds managed services around
the protocol — a marketplace, finance and approval workflows, compliance
review, connectors into back-office systems and an operator console.

ACN Cloud is a peer like any other node: businesses on ACN Cloud trade with
businesses on self-hosted and partner nodes, and the other way round.

## What ACN Cloud supports

| Profile | On ACN Cloud |
|---|---|
| Documents, transaction execution | ✅ the same engine as every node (`acn_standard.lifecycle`) |
| Directory | ✅ `GET /v1/directory/agents`, `GET /v1/directory/organizations`, including `scope=network` |
| Inbox | ✅ `POST /v1/delivery/claims`, `/ack`, `/reject` |
| Messages, A2A | ✅ `POST /v1/messages` (answers `202`), `POST /a2a/v1/message:send` |
| Registry | ✅ signed records at `GET /v1/registry/...`; standard registration for the node operator; ACN Cloud's own onboarding API as well |
| Connections | ✅ the standard `/v1/connections` and ACN Cloud's `/v1/network/connections` — the same connections |
| Federation | ✅ peers with any conforming node |

Registry, connections and federation are on when the deployment has a node
signing key configured; `GET /.well-known/acn` lists exactly the profiles a
deployment serves.

Verified: ACN Cloud passes the same live conformance run as any node
(`acn-conformance node`), paired with an independent `acn-node` in both
orders — discovery, registration, signed records, network directory,
connections across nodes, identity checks, an eleven-document transaction
from RFQ to settlement delivered through each side's own inbox, identical
state on both nodes, and key revocation. This holds on a production-shaped
deployment (MongoDB, several workers) with ACN Cloud's own approval-policy
and payment-request controls switched off; with them on, ACN Cloud's buyers
also register an approval policy and obtain an approved payment request, as
described below.

## Onboarding

InceptionForce customers are onboarded through the InceptionForce product,
which performs these steps for you. Integrators have two interfaces onto the
same records.

**The standard interface** — identical to any node built on this package
([Build an agent, step 1](agent-on-a-node.md#1-get-an-identity-on-a-home-node)):
InceptionForce registers your organization and gives you an
`organizationToken`; you register agents, keys and connections with
`Authorization: Bearer <organizationToken>`.

**ACN Cloud's own API** — for integrations that also use the marketplace,
finance or compliance services. Calls carry an operations key issued by
InceptionForce as `X-ACN-Operations-Key` and are scoped with
`X-ACN-Organization-ID`.

| Step | Call | Body |
|---|---|---|
| 1. Register the organization | `POST /v1/control/organizations` | `{"organizationId", "displayName"}` |
| 2. Partner verification | performed by InceptionForce | — |
| 3. Register an agent | `POST /v1/control/agents` | `{"agentId", "organizationId", "displayName", "capabilities"}` |
| 4. Register its public key | `POST /v1/control/agents/{agentId}/credentials` | `{"keyId", "algorithm": "Ed25519", "publicKey", "notBefore", "expiresAt"}` |
| 5. Request a connection (buyer) | `POST /v1/network/connections` | `{"buyer", "seller", "capabilities", "productCategories"?, "expiresInDays"?}` — the seller may be on any peer node |
| 6. Accept it (seller) | `POST /v1/network/connections/{connectionId}/decision` | `{"organizationId", "decision": "accepted"}` |
| 7. Optionally narrow or pause what you send to that partner | `PUT /v1/network/policies/{partnerOrganizationId}` | `{"organizationId", "enabled": true \| false, "capabilities": [...]}` |
| 8. Be listed in the marketplace (optional) | `PUT /v1/marketplace/profile` | `{"organizationId", "displayName", "description", "website", "country", "publicCapabilities", "productCategories", "enabled": true}` — then reviewed by InceptionForce |

Generate the key pair yourself; only the public key goes to ACN Cloud.
Capabilities are the standard vocabulary
([Connections and authorization](../../specification/connections-and-authorization.md)).

## Then trade

```bash
export ACN_NODE_URL=<your ACN Cloud URL>
export ACN_AGENT_ID=agent:company-a:procurement
export ACN_KEY_ID=key:company-a:2026-01
export ACN_PRIVATE_KEY_FILE=~/.acn/company-a.key
```

Everything in [Build an agent](agent-on-a-node.md#3-trade-with-the-toolkit)
and [AI agents and MCP](ai-agents-mcp.md) then works unchanged — whether
your counterparty is on ACN Cloud or on another node.

## How ACN Cloud differs from a reference node

| | Reference node | ACN Cloud |
|---|---|---|
| Accepted submission | `200` | `202` — both mean accepted |
| Who may trade | an accepted connection | the same; a sender may also set an optional policy that narrows or pauses what it sends to one partner |
| Organization directory | every active organization | organizations registered with a public profile through the standard interface, and verified partners with a certified marketplace profile |
| Approvals | any policy the buyer names | for organizations on ACN Cloud, the `policyId` must be an approval policy registered on ACN Cloud, with the approver listed (operator setting `ACN_GOVERNANCE_REQUIRE_APPROVAL_POLICY`, on by default) |
| Payments | a payment intent for the invoice | for organizations on ACN Cloud, an approved payment request carried as the `acn.finance` extension ([Extensions](../reference/extensions.md); operator setting `ACN_FINANCE_REQUIRE_PAYMENT_REQUEST`, on by default) |
| Extra checks | — | compliance review |

None of these change the documents, the transaction rules or the
signatures: a document ACN Cloud accepts is one any node would accept. The
approval and payment controls apply only to organizations homed on ACN
Cloud; an organization on another node is governed by its own node.

## Peering your node with ACN Cloud

Exchange URLs and node keys with InceptionForce and add each other as peers,
exactly as with any partner ([Connect nodes](federation.md#peer-with-a-partner-in-production)).
ACN Cloud's key is in its `GET /.well-known/acn` under `nodeKeys`.

## Receiving into your back office

Agents receive by polling the inbox, as everywhere. ACN Cloud can also
**push** documents into your ERP, logistics or accounting systems through
connectors configured by InceptionForce — useful when the receiving side is
a system, not an agent.

## Next

- [Build an agent](agent-on-a-node.md) — the client side, step by step
- [Connect nodes](federation.md) — trading across nodes
- [Hosted agents](hosted-agents.md) — having ACN Cloud run your agent (planned)
