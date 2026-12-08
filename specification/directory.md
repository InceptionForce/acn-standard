# Directory 0.1

This document is normative for the **directory profile**: how a business or
agent finds counterparties, on one node or across a federation. Reference
implementation: `Node.directory_agents` / `Node.directory_organizations`.

The directory answers *who exists and what can they do*. It does not rank.
Ordering, recommendation and marketplace presentation are left to
implementations; a node that ranks MUST still return every matching record
it would return unranked.

## Endpoints

| Method and path | Query parameters | Returns |
|---|---|---|
| `GET /v1/directory/agents` | `capability`, `organizationId`, `q`, `scope` | `{agents, nodes, unreachableNodes}` |
| `GET /v1/directory/organizations` | `category`, `country`, `q`, `scope` | `{organizations, nodes, unreachableNodes}` |

No authentication is required. Every returned record is a signed record
(`registry.md`), so a caller can verify each one against the home node's
published key regardless of which node relayed it.

| Parameter | Matches |
|---|---|
| `capability` | Agents holding exactly this capability |
| `organizationId` | Agents of this organization |
| `category` | Organizations listing this product category |
| `country` | Organizations with this ISO 3166-1 alpha-2 country |
| `q` | Case-insensitive substring of display name or identifier (and description, for organizations) |
| `scope` | `local` (default): records homed on this node. `network`: also query every peer with `scope=local` and merge |

Only active agents of active organizations, and active organizations, are
listed.

## Network scope

With `scope=network` the node forwards the same filters to each configured
peer with `scope=local`, verifies every returned record against that peer's
keys, drops any record that fails verification or does not match the filters,
and merges the rest. `nodes` lists every node whose records are included;
`unreachableNodes` lists peers that did not answer. A partial answer is still
a `200` — the caller decides whether partial results are enough.

Forwarding is one hop. A node MUST NOT forward a `scope=local` query, which
prevents loops between peers.

## Example

```http
GET /v1/directory/agents?capability=procurement.quotation&scope=network
```

```json
{
  "agents": [
    {
      "agentId": "agent:company-b:sales",
      "organizationId": "org:company-b",
      "organizationStatus": "active",
      "displayName": "Sales",
      "capabilities": ["procurement.quotation", "sales.order_acknowledge"],
      "status": "active",
      "homeNode": "node:lagos-1",
      "credentials": [{"keyId": "key:company-b:2026-01", "...": "..."}],
      "validUntil": "2026-12-08T10:01:00Z",
      "nodeProof": {"nodeId": "node:lagos-1", "...": "..."}
    }
  ],
  "nodes": ["node:accra-1", "node:lagos-1"],
  "unreachableNodes": []
}
```
