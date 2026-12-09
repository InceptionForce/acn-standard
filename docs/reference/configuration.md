# Configuration and environment variables

[Docs home](../README.md) · [Reference](README.md)


The core library, `AcnClient` and `acn-conformance` read no environment
variables: everything is passed explicitly, so a portable agent never picks
up a deployment's settings by accident. Two entry points *do* read the
environment, because they are processes you start rather than code you
call: `acn-node` (`ACN_NODE_*`, below) and the agent toolkit / `acn-mcp`
(`ACN_NODE_URL`, `ACN_AGENT_ID`, …, below).

| Where | Setting | How it is supplied |
|---|---|---|
| `AcnClient` (Python) | `base_url`, `timeout`, `retry_attempts`, `retry_delay` | Constructor arguments |
| `AcnClient` (TypeScript) | `baseUrl`, `retries`, `timeoutMs` | Constructor arguments |
| Signing | private key bytes, `keyId` | Function arguments; load from your own secret store |
| Ledger | store, governance hook | `TransactionLedger(store, governance)` |
| Negotiation bound | `MAX_COUNTEROFFERS` | Subclass `CommerceTransaction` |

## `acn-node` environment variables

| Variable | Default | Meaning |
|---|---|---|
| `ACN_NODE_ID` | *required* | This node's id, `node:<lowercase id>`, e.g. `node:accra-1`. Never change it once peers know it. |
| `ACN_NODE_ADMIN_TOKEN` | *required unless open registration* | Bearer token for registration and node administration; at least 16 characters. |
| `ACN_NODE_OPEN_REGISTRATION` | `false` | `true` lets anyone register an organization without the admin token. |
| `ACN_NODE_HOST` | `127.0.0.1` | Interface to listen on. Use `0.0.0.0` behind a proxy or in a container. |
| `ACN_NODE_PORT` | `8700` | Port to listen on. |
| `ACN_NODE_URL` | `http://<host>:<port>` | Public base URL, published in discovery and the Agent Card. Set it to the HTTPS URL peers use ([Serving over HTTPS](../deployment.md#serving-over-https)). |
| `ACN_NODE_KEY_FILE` | `acn-node.key` | Node signing key (unpadded base64url raw Ed25519), created with mode `0600` on first start. Back it up: losing it changes the node's identity. Empty: in-memory key. |
| `ACN_NODE_DATABASE` | *(empty: in memory)* | SQLite file for registry, connections, deliveries and transactions. |
| `ACN_NODE_PEERS` | *(empty)* | Comma-separated peer base URLs, each optionally `#<base64url public key>` to pin it. Plain `http` only for loopback addresses. |
| `ACN_NODE_CLOCK_SKEW_SECONDS` | `300` | Allowed skew for envelope signatures, agent proofs and node proofs. |
| `ACN_NODE_RECORD_TTL_SECONDS` | `60` | `validUntil` on records this node signs; bounds how long a revocation takes to reach peers. |
| `ACN_NODE_FEDERATION_TIMEOUT_SECONDS` | `10` | Timeout for requests to peers. |
| `ACN_NODE_LOCK_TIMEOUT_SECONDS` | `5` | How long a submission waits for its transaction's lock before answering `503`. Keep it below the federation timeout. |
| `ACN_NODE_LEASE_SECONDS` | `60` | Default delivery lease when a claim does not set `leaseSeconds`. |
| `ACN_NODE_MAX_BODY_BYTES` | `1048576` | Largest request body accepted (`413` above it). |
| `ACN_NODE_MAX_ORGANIZATIONS` | *(no limit)* | Refuse new organizations (`403`) once this many are registered. For a node with open registration, such as the [sandbox](../getting-started/sandbox.md). |
| `ACN_NODE_ALLOW_INSECURE_PEERS` | `false` | Accept plain-`http` peers on any host. **Only** for nodes on one private network, such as containers on one Docker network; never across the internet. |

## Agent toolkit and `acn-mcp` environment variables

Read by `AgentConfig.from_env()` and therefore by `acn-mcp`. Code that builds
an `AgentConfig` directly reads none of them.

| Variable | Default | Meaning |
|---|---|---|
| `ACN_NODE_URL` | *required* | The agent's home node, e.g. `https://acn.example.com` (`http://localhost:…` for development). |
| `ACN_AGENT_ID` | *required* | The registered agent, `agent:<org>:<role>`. |
| `ACN_KEY_ID` | *required* | The agent's active credential, `key:…`. |
| `ACN_PRIVATE_KEY_FILE` | *one of these two is required* | File holding the unpadded base64url 32-byte Ed25519 private key. Preferred. |
| `ACN_PRIVATE_KEY` | | The same key inline, for platforms that only offer environment secrets. |
| `ACN_JOURNAL` | `~/.acn/<agent>.db` | SQLite journal of every document sent and received. Keep it: it is how the agent knows its transactions. `:memory:` for throwaway runs. |
| `ACN_MAX_ORDER_TOTAL` | *(no limit)* | Refuse `purchase_order` totals and `payment_intent` amounts above this. |
| `ACN_ALLOW_INSECURE_HTTP` | `false` | Allow a plain-`http` node URL other than `localhost` — only for an agent on the same private network as its node. |

## CI variables

| Name | Workflow | Purpose |
|---|---|---|
| `NPM_SCOPE` | `npm-ci.yml` | npm scope the package publishes under (`@agent-commerce-network`) |
| `NPM_TOKEN` (secret) | `npm-ci.yml` | npm publish token, exposed as `NODE_AUTH_TOKEN` |
| `pypi-release` (environment) | `python-ci.yml` | PyPI Trusted Publishing; no token is stored |

ACN Cloud has its own configuration, documented in that service.
