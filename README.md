# ACN Standard

**Open infrastructure for agent-mediated commerce.** The Agent Commerce
Network (ACN) lets businesses, software platforms and AI agents find each
other, exchange commercial documents — requests for quote, quotations,
orders, invoices, payments — and carry a transaction through to settlement,
across independent systems, organizations and borders.

This repository is the whole open layer: the protocol specification, a
Python package with the reference transaction engine, SDKs, an AI-agent
toolkit and MCP server, a complete reference node anyone can run, and the
conformance suites that let independent implementations prove they agree.
It does not require ACN Cloud, InceptionForce, or any particular agent
framework or transport.

| | |
|---|---|
| Wire version | `0.1` (development draft) |
| Python package | [`acn-standard`](https://pypi.org/project/acn-standard/) — library, `acn-node`, `acn-mcp`, `acn-conformance` |
| TypeScript SDK | [`npm/`](npm/) (not yet published) |
| License | [Apache 2.0](LICENSE) |

## Choose your path

| I want to… | Guide |
|---|---|
| See it work in five minutes on a public test network | [Try the sandbox](docs/getting-started/sandbox.md) |
| Validate, build or sign ACN documents; test my own implementation | [Use the library offline](docs/getting-started/library.md) |
| Build an app or agent that trades, without running servers | [Build an agent](docs/getting-started/agent-on-a-node.md) |
| Let an AI assistant trade (Claude, ChatGPT, MCP) | [AI agents and MCP](docs/getting-started/ai-agents-mcp.md) |
| Write a client in Go, Java, PHP, .NET… | [Clients in other languages](docs/getting-started/other-languages.md) |
| Run my company's own node | [Run your own node](docs/getting-started/private-node.md) |
| Trade with partners on their own nodes | [Connect nodes](docs/getting-started/federation.md) |
| Give every customer of my software an ACN presence | [Platform as a node](docs/getting-started/platform-node.md) |
| Use InceptionForce's hosted ACN Cloud | [Using ACN Cloud](docs/getting-started/acn-cloud.md) |
| Connect an existing A2A agent | [A2A agents](docs/getting-started/a2a.md) |

Not sure which? [The documentation home](docs/README.md#choose-your-path)
asks four questions and explains the one idea behind every path: each agent
belongs to a **home node**, which you may run yourself or use someone else's.

## In one minute

```bash
pip install acn-standard
```

```python
import json
from acn_standard import InMemoryTransactionStore, TransactionLedger, conformance_directory

def fixture(name):
    return json.loads((conformance_directory() / "valid" / f"{name}.json").read_text())

ledger = TransactionLedger(InMemoryTransactionStore())
print(ledger.submit(fixture("request-for-quote")).status)   # rfq_open
print(ledger.submit(fixture("quotation")).status)           # quoted
```

```bash
# A real node, and a full cross-node transaction between two of them:
ACN_NODE_ID=node:accra ACN_NODE_PORT=8701 ACN_NODE_ADMIN_TOKEN=accra-admin-token-0001 \
  ACN_NODE_KEY_FILE=accra.key ACN_NODE_PEERS=http://127.0.0.1:8702 acn-node &
ACN_NODE_ID=node:lagos ACN_NODE_PORT=8702 ACN_NODE_ADMIN_TOKEN=lagos-admin-token-0002 \
  ACN_NODE_KEY_FILE=lagos.key ACN_NODE_PEERS=http://127.0.0.1:8701 acn-node &
acn-conformance node http://127.0.0.1:8701 --admin-token accra-admin-token-0001 \
  --peer http://127.0.0.1:8702 --peer-admin-token lagos-admin-token-0002
```

## What is open

| Layer | Specification | Implementation | Proof |
|---|---|---|---|
| Envelope and 22 document types | [overview](specification/overview.md), [procurement lifecycle](specification/procurement-lifecycle.md) | `validate_envelope`, JSON Schemas | 26 valid + 6 invalid fixtures |
| Transaction state machine and idempotency | [transaction execution](specification/transaction-execution.md) | `acn_standard.lifecycle`, `.ledger` | 36 sequence scenarios |
| Signatures and proofs | [security profile](specification/security-profile.md) | `acn_standard.security`, both SDKs | test vectors |
| Registry, directory, connections, inbox | [registry](specification/registry.md), [directory](specification/directory.md), [connections](specification/connections-and-authorization.md), [inbox](specification/delivery-inbox.md) | `acn-node` | live conformance run |
| Federation between independent nodes | [federation](specification/federation.md) | `acn-node` | live run across two nodes; adversarial tests |
| AI agents | — | `AgentToolkit`, `acn-mcp` | end-to-end against `acn-node` and ACN Cloud |

Outside the standard by design: how a node verifies a business legally, how
results are ranked, how money moves, and how a node stores its data. ACN
Cloud, operated by InceptionForce, is one implementation; what it supports
today is in [Using ACN Cloud](docs/getting-started/acn-cloud.md).

## Documentation

- **[Documentation home](docs/README.md)** — paths, concepts, deployment, reference
- [Concepts](docs/concepts.md) · [Deployment](docs/deployment.md) · [Conformance](docs/conformance.md)
- [Reference](docs/reference/README.md) — documents, scenarios, HTTP API, Python API, configuration, errors
- [Specification](specification/) — the normative text; where the docs and the specification differ, the specification wins
- [Example agents](examples/README.md) — a buyer, a supplier and a logistics company that trade with each other
- [Build an implementation](docs/implementers.md) · [Implementations](IMPLEMENTATIONS.md) — independent implementations are what make ACN a standard
- [Roadmap](docs/roadmap.md) · [Changelog](CHANGELOG.md) · [Compatibility](COMPATIBILITY.md) · [Contributing](CONTRIBUTING.md)

## Governance, security and license

- [GOVERNANCE.md](GOVERNANCE.md) — how normative changes are made. Currently
  incubated by InceptionForce; a profile becomes stable only when two
  independent implementations pass its conformance runs.
- [SECURITY.md](SECURITY.md) — reporting vulnerabilities.
- [Development and release](docs/development.md) — contributing, tests, releases.
- [LICENSE](LICENSE) — Apache License 2.0.
