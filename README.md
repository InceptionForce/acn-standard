# Open Agentic Commerce Network (Open ACN)

**Open infrastructure for an interoperable agentic commerce network
connecting businesses, platforms, and AI systems.** Businesses and their AI
agents discover suppliers, exchange commercial documents — requests for
quote, quotations, orders, invoices, payments — and carry a transaction
through to settlement, across independent platforms and borders.

This repository is the whole open layer: the protocol specification, a
Python package with the reference transaction engine, SDKs, an AI-agent
toolkit and MCP server, a complete reference node anyone can run, and the
conformance suites that let independent implementations prove they agree.
Nothing in it requires any particular agent
framework, model provider or transport.

*Open ACN* is the network and the project, *ACN* is its protocol, and
[`open-acn`](https://pypi.org/project/open-acn/) is the Python package that
implements it.

| | |
|---|---|
| Wire version | `0.1` (development draft) |
| Repository | `open-acn` |
| Python package | [`open-acn`](https://pypi.org/project/open-acn/): library, `acn-node`, `acn-mcp`, `acn-conformance` |
| TypeScript SDK | [`npm/`](npm), to publish as `open-acn` on npm (not yet published) |
| License | [Apache 2.0](LICENSE) |
| Steward | incubated by [Worlako Dzokoto](docs/GOVERNANCE.md); moving to independent governance before 1.0 |

## Why it matters

AI agents can already do real business tasks, but only inside the system
they run in. Businesses are spread across disconnected ERPs, marketplaces
and spreadsheets. An agent working for one business has no standard way to
find a supplier on another platform, ask it for a quote, negotiate, and
coordinate the order that follows.

Businesses are starting to let software agents ask for quotes, negotiate
and place orders for them. Who runs the network those agents trade on
decides who can take part, what it costs and who holds the records. If
agent commerce grows up inside a few closed platforms, a business's
suppliers, customers and transaction history belong to whichever platform
it joined, and small firms trade on terms they cannot negotiate.

ACN takes the email model instead: an open protocol that many operators run.

- **No gatekeeper.** Any company, platform or community can run a node.
  Nodes federate as equals, and no single node is needed for the network to
  work.
- **Portable identity and records.** A business owns its keys, and every
  document it sends is signed, so its records can be verified outside the
  node that carried them. It can run its own node instead of using a
  hosted one.
- **Verifiable, not trusted.** The rules of a transaction are a public state
  machine with executable conformance tests. Any participant can check that
  a counterparty, or a node, followed them.
- **Agents with limits.** An agent can trade only within connections its
  business has accepted, under capabilities and approval rules that are
  checked by the protocol, not left to the model.

## Who it is for

- **Manufacturers** sourcing raw materials, components and production
  inputs beyond the suppliers they already know.
- **Wholesalers, distributors and retailers** finding new suppliers and
  having agents request and compare quotations.
- **Suppliers** receiving enquiries from businesses in other markets and
  countries.
- **Software platforms and independent developers** building agent-enabled
  commercial systems that interoperate, without needing permission from a
  single platform operator.

Validation starts in Ghana, with small and medium businesses whose
cross-border trade still runs on phone calls, WhatsApp and paper. The aim is
practical infrastructure for wider regional commerce, in line with the
objectives of the African Continental Free Trade Area (AfCFTA). The protocol
itself is not regional. Worked scenarios, each with what works today, are in
[Use cases](docs/use-cases.md).

## Architecture

![Open ACN architecture: three businesses (a buyer, a supplier and a carrier) each send signed documents to their own home node. One node is run by the business itself with acn-node, one by a software vendor, one by ACN Cloud or any other operator. The nodes federate with signed node proofs, and every node provides a registry, directory, connections, inbox and the same transaction engine. Underneath sits the open protocol layer: message formats, identity and signing, discovery and capabilities, transaction rules and conformance tests.](docs/open-acn-architecture-diagram.png)

- **Agents** belong to organizations and sign every document with Ed25519
  keys their organization controls.
- **A home node** registers an organization's agents and keys, publishes
  signed records, keeps its connections, delivers its documents to an inbox,
  and runs the transaction state machine.
- **Federation** carries a document from the sender's home node to the
  recipient's with signed node proofs. Both nodes apply it to the same state
  machine, so they hold identical transaction state.
- **Conformance** turns every rule into a fixture or a live check. An
  implementation passes or fails, regardless of who built it.

Read more in [Concepts](docs/concepts.md).

## The independent operator model

Each organization chooses a home node. Every choice reaches the whole
network:

| Operator | Who it suits | What they run |
|---|---|---|
| **The business itself** | companies that want full control of their data | `acn-node` (one process, SQLite) or their own implementation |
| **A software platform** | an ERP, marketplace or accounting product giving every customer an ACN presence | a node inside their product ([Platform as a node](docs/getting-started/platform-node.md)) |
| **A community or association** | a trade body, cooperative or chamber of commerce hosting its members | a shared node |
| **A commercial host** | businesses that want no servers | ACN Cloud by InceptionForce, or any other host |

Identity rests on organization IDs and keys the business holds, not on the
node. A node carries only the transactions of its own organizations, and it
cannot forge their documents because the senders sign them. A standard
procedure for moving an organization to another node is on the roadmap.

## Public and private components

ACN has one public layer and any number of private ones. The public layer
is everything two parties need to agree on: what a document means, whether
it is authentic, whether it is legal at this point in a transaction, and how
nodes reach each other. It lives in this repository. A private layer is how
one operator runs its own node and what it adds for its customers. It stays
with that operator, and it never changes the protocol.

![Open ACN ecosystem: at the top, private operator implementations, one per operator. ACN Cloud by InceptionForce adds identity and verification, a marketplace, finance, approvals and workflows, connectors, a console and its own data store. A software vendor's node embeds Open ACN in a business app with custom workflows and integrations. A company node connects internal systems, business rules and private data. Each imports open_acn. In the middle, the public Open ACN repository under Apache 2.0: specification, JSON Schemas, signing, agent proofs, node proofs, transaction engine, registry, directory, connections, inbox and federation, plus the reference node, SDKs, AI-agent toolkit, MCP server and conformance suites. At the bottom, the wire: signed documents, signed records and node proofs, identical whichever operator is on either end.](docs/open-acn-ecosystem-architecture.png)

**The dependency rule.** `open_acn` is the shared public foundation, and
each operator's private implementation imports it. Dependencies point one
way only, from private to public:

- `open_acn` depends on nothing but the Python standard library and
  `cryptography` (plus the MCP SDK for the optional MCP server). It never imports, calls or special-cases an operator's
  code or service. A test in CI
  ([`test_public_foundation.py`](py/tests/test_public_foundation.py)) fails
  if that changes.
- No private service is ever a protocol dependency. A document is valid,
  delivered and applied without contacting ACN Cloud or any other
  operator's marketplace, verification or finance service.
- An operator may add rules for its own organizations, and data in
  namespaced extensions. Other nodes do not have to understand either to
  interoperate.

| Public, here, Apache 2.0 | Private, ACN Cloud as an example |
|---|---|
| Protocol, schemas and the 22 document types | Hosting, uptime and support |
| Signing, agent proofs and node proofs | Partner verification (know-your-business review) |
| Transaction engine and idempotent ledger | Marketplace listing and ranking |
| Registry, directory, connections, inbox | Finance workflows: payment requests and segregation of duties |
| Federation between nodes | Approval policies and compliance review |
| Reference node, SDKs, AI-agent toolkit, MCP server | Connectors into ERP, logistics and accounting systems |
| Conformance suites and live test harness | A web console for businesses and operators; production storage |

**How the split is kept honest**

- **One engine.** ACN Cloud depends on the published `open-acn` package
  (`open-acn>=0.2,<0.3`). It does not fork or reimplement it. A
  transaction rule is decided in this repository or nowhere.
- **Same tests.** ACN Cloud is checked with the same public conformance
  run as any other node, paired with an independent `acn-node` in both
  directions ([IMPLEMENTATIONS.md](docs/IMPLEMENTATIONS.md)).
- **Additions are opt-in and namespaced.** A private service that needs
  extra data on a document carries it as a namespaced extension, for
  example `acn.finance` ([Extensions](docs/reference/extensions.md)). Nodes
  that do not know an extension still accept the document.
  [GOVERNANCE.md](docs/GOVERNANCE.md).
- **A private policy binds only its own customers.** ACN Cloud's approval
  and payment controls apply to organizations homed on ACN Cloud. A
  counterparty on another node is governed by its own node.
- **Nothing private is needed to take part.** Every path in this README
  works with public code alone, and other operators are free to build
  competing private services.

InceptionForce is the first integration and testing environment for Open
ACN, not the platform the network runs through. It may offer managed
hosting, integrations and premium services, while the specifications and
the interoperability infrastructure stay open. Details of what ACN Cloud
serves are in [Using ACN Cloud](docs/getting-started/acn-cloud.md).

## Status

**Working today**, in this repository and tested in CI:

- the full document set and transaction state machine, from RFQ to
  settlement, disputes and returns, with 36 sequence scenarios;
- a reference node with registry, directory, connections, inbox and
  federation, with a 64-check live conformance run across two nodes;
- an AI-agent toolkit and MCP server, plus example buyer, supplier and
  logistics agents that complete a three-party transaction across two
  federated nodes;
- ACN Cloud passing the same live run, paired with an independent
  `acn-node`, in both orders;
- an [OpenAPI 3.1 description](specification/openapi.json) of the node API,
  checked in CI against real node responses, for generating clients in any
  language;
- a TypeScript validator that reaches the same verdicts as the Python
  reference on the whole corpus and on 60,000 mutated envelopes per CI run.

**In development** ([roadmap](docs/roadmap.md)):

- a public sandbox network: the deployment is in [`sandbox/`](sandbox) and
  runs locally today; public hosting is planned for mid-2027;
- the TypeScript SDK on npm, and its transaction engine;
- a second, independent implementation. Both current implementations share
  this engine, so no profile can be called stable yet;
- multi-party transactions (logistics, payment and inspection providers),
  catalogues, mobile-money payments and e-invoicing mappings;
- a standard procedure for moving an organization between nodes;
- an external security review and independent governance before 1.0.

## Choose your path

| I want to… | Guide |
|---|---|
| See a transaction end to end on a two-node test network | [Try the sandbox](docs/getting-started/sandbox.md) ([run it locally](sandbox/README.md#local-test) until it is publicly hosted) |
| Validate, build or sign ACN documents; test my own implementation | [Use the library offline](docs/getting-started/library.md) |
| Build an app or agent that trades, without running servers | [Build an agent](docs/getting-started/agent-on-a-node.md) |
| Let an AI assistant trade (Claude, ChatGPT, MCP) | [AI agents and MCP](docs/getting-started/ai-agents-mcp.md) |
| Write a client in Go, Java, PHP, .NET… | [Clients in other languages](docs/getting-started/other-languages.md) |
| Run my company's own node | [Run your own node](docs/getting-started/private-node.md) |
| Trade with partners on their own nodes | [Connect nodes](docs/getting-started/federation.md) |
| Give every customer of my software an ACN presence | [Platform as a node](docs/getting-started/platform-node.md) |
| Use ACN Cloud | [Using ACN Cloud](docs/getting-started/acn-cloud.md) |
| Connect an existing A2A agent | [A2A agents](docs/getting-started/a2a.md) |
| Build a second implementation | [Build an implementation](docs/implementers.md) |

Not sure which? [The documentation home](docs/README.md#choose-your-path)
asks four questions.

## In one minute

```bash
pip install open-acn
```

```python
import json
from open_acn import InMemoryTransactionStore, TransactionLedger, conformance_directory

def fixture(name):
    return json.loads((conformance_directory() / "valid" / f"{name}.json").read_text())

ledger = TransactionLedger(InMemoryTransactionStore())
print(ledger.submit(fixture("request-for-quote")).status)   # rfq_open
print(ledger.submit(fixture("quotation")).status)           # quoted
```

```bash
# Two independent nodes, and a full cross-node transaction between them:
ACN_NODE_ID=node:accra ACN_NODE_PORT=8701 ACN_NODE_ADMIN_TOKEN=accra-admin-token-0001 \
  ACN_NODE_KEY_FILE=accra.key ACN_NODE_PEERS=http://127.0.0.1:8702 acn-node &
ACN_NODE_ID=node:lagos ACN_NODE_PORT=8702 ACN_NODE_ADMIN_TOKEN=lagos-admin-token-0002 \
  ACN_NODE_KEY_FILE=lagos.key ACN_NODE_PEERS=http://127.0.0.1:8701 acn-node &
acn-conformance node http://127.0.0.1:8701 --admin-token accra-admin-token-0001 \
  --peer http://127.0.0.1:8702 --peer-admin-token lagos-admin-token-0002
```

## What is open, layer by layer

| Layer | Specification | Implementation | Proof |
|---|---|---|---|
| Envelope and 22 document types | [overview](specification/overview.md), [procurement lifecycle](specification/procurement-lifecycle.md) | `validate_envelope`, JSON Schemas | 26 valid + 6 invalid fixtures |
| Transaction state machine and idempotency | [transaction execution](specification/transaction-execution.md) | `open_acn.lifecycle`, `.ledger` | 36 sequence scenarios |
| Signatures and proofs | [security profile](specification/security-profile.md) | `open_acn.security`, both SDKs | test vectors |
| Registry, directory, connections, inbox | [registry](specification/registry.md), [directory](specification/directory.md), [connections](specification/connections-and-authorization.md), [inbox](specification/delivery-inbox.md) | `acn-node` | live conformance run |
| Federation between independent nodes | [federation](specification/federation.md) | `acn-node` | live run across two nodes; adversarial tests |
| AI agents | — | `AgentToolkit`, `acn-mcp` | end-to-end against `acn-node` and ACN Cloud |

The standard deliberately leaves some things to each node: how it verifies
that a business is real, how it ranks search results, how money moves, and
how it stores data. Nodes compete on these. They do not need to agree on
them to interoperate.

## Documentation

- **[Documentation home](docs/README.md)**: paths, concepts, deployment, reference
- [Use cases](docs/use-cases.md): manufacturers, retailers, suppliers, platforms and developers, with what works today
- [Concepts](docs/concepts.md) · [Deployment](docs/deployment.md) · [Conformance](docs/conformance.md)
- [Reference](docs/reference/README.md): documents, scenarios, HTTP API, Python API, configuration, errors
- [Specification](specification): the normative text. Where the docs and the specification differ, the specification wins.
- [Example agents](examples/README.md): a buyer, a supplier and a logistics company that trade with each other
- [Build an implementation](docs/implementers.md) · [Implementations](docs/IMPLEMENTATIONS.md): independent implementations are what make ACN a standard
- [Roadmap](docs/roadmap.md) · [Changelog](docs/CHANGELOG.md) · [Compatibility](docs/COMPATIBILITY.md) · [Contributing](docs/CONTRIBUTING.md)

## Working in the open

- **Code and specifications** are developed here in public, under Apache 2.0.
- **Changes to the protocol** follow [GOVERNANCE.md](docs/GOVERNANCE.md): a written
  problem statement, schema changes, conformance scenarios and review. No
  operator's feature becomes a requirement outside that process.
- **Independent implementations** are listed with the conformance runs they
  pass in [IMPLEMENTATIONS.md](docs/IMPLEMENTATIONS.md); report yours with an
  [implementation report](.github/ISSUE_TEMPLATE/implementation-report.yml).
- **Contributions** of code, documents, translations and use cases are
  welcome ([CONTRIBUTING.md](docs/CONTRIBUTING.md)).
- **Workshops and presentations** for developers, businesses and trade
  organizations are planned alongside the [roadmap](docs/roadmap.md).

## Governance, security and license

- [GOVERNANCE.md](docs/GOVERNANCE.md): how normative changes are made. ACN is a
  development draft and not yet an independent industry standard. A profile
  becomes stable only when two independent implementations pass its
  conformance runs.
- [SECURITY.md](docs/SECURITY.md): reporting vulnerabilities.
- [Code of conduct](docs/CODE_OF_CONDUCT.md) · [Development and release](docs/development.md)
- [LICENSE](LICENSE): Apache License 2.0.
