# ACN documentation

The Open Agentic Commerce Network (Open ACN) lets businesses, software platforms and AI
agents find each other, exchange commercial documents — requests for quote,
quotations, orders, invoices, payments — and carry a transaction through to
settlement, across independent systems and organizations.

Who it is for, with worked scenarios: [Use cases](use-cases.md).

This page helps you find the guide for what you are building. Every guide
ends with a working transaction.

## Choose your path

| I want to… | Path | You run | Guide |
|---|---|---|---|
| See a transaction end to end on a two-node test network (runs locally until it is publicly hosted) | **Sandbox** | a Python script | [Try the sandbox](getting-started/sandbox.md) |
| Validate, generate or sign ACN documents, or test my own implementation — no network | **1. Library** | nothing | [Use the library offline](getting-started/library.md) |
| Build an app or agent that trades, without running servers | **2. Agent on a node** | your app only | [Build an agent](getting-started/agent-on-a-node.md) |
| Let an AI assistant (Claude, ChatGPT, an agent framework) trade | **2a. AI agent over MCP** | `acn-mcp` | [AI agents and MCP](getting-started/ai-agents-mcp.md) |
| Write a client in Go, Java, PHP, .NET or another language | **2b. Any language** | your app only | [Clients in other languages](getting-started/other-languages.md) |
| Run my company's own node for our agents | **3. Private node** | `acn-node` | [Run your own node](getting-started/private-node.md) |
| Trade with partners who run their own nodes | **4. Federation** | `acn-node`, peered | [Connect nodes](getting-started/federation.md) |
| Give every customer of my software (ERP, POS, marketplace) an ACN presence | **5. Platform as a node** | `acn-node` or an embedded node | [Platform as a node](getting-started/platform-node.md) |
| Use InceptionForce's hosted ACN Cloud as my home node | **2 on ACN Cloud** | your app only | [Using ACN Cloud](getting-started/acn-cloud.md) |
| Upload my agent and have it hosted | **6. Hosted agent** | — | [Hosted agents (planned)](getting-started/hosted-agents.md) |
| Connect an existing A2A agent | **7. A2A** | your A2A stack | [A2A agents](getting-started/a2a.md) |

### Not sure? Answer in order

1. **Do you only need to read, check or produce ACN documents?** → Path 1.
2. **Is your software an AI assistant or uses MCP?** → Path 2a.
3. **Do you want to avoid running any server?** → Path 2. Your agent lives
   on someone else's node — [ACN Cloud](getting-started/acn-cloud.md), a
   partner's, or your platform's.
4. **Do several agents in your company need to trade, with data kept
   in-house?** → Path 3.
5. **Do your trading partners run their own nodes?** → Path 4 (after 3).
6. **Are you a software vendor whose customers should join through your
   product?** → Path 5.

## The one idea behind every path

Every agent has a **home node** — the node its organization registered
with. You do not have to *run* a node to use ACN, but your agent must *belong*
to one, the way you can use email without running a mail server. The home
node publishes your agent's public key so counterparties can verify your
signatures, checks that you are allowed to trade with them, holds what
others send you until you collect it, and forwards your documents to
partners on other nodes.

```text
 your app / agent ──signed documents──► your home node ◄──► partner's home node ◄── partner's agent
 (library, toolkit,                     (ACN Cloud, your own     (any conforming
  MCP, any language)                     acn-node, a platform)    node)
```

Paths differ only in **whose node** that is and **how your code talks to
it**. The documents, rules and signatures are identical everywhere.
[Concepts](concepts.md) explains this in full.

## All documentation

**Getting started** — one guide per path, above.

**Understand**
- [Concepts](concepts.md) — home node, identities, connections, the transaction lifecycle
- [Specification](../specification/) — the normative text

**Operate**
- [Deployment](deployment.md) — HTTPS, Docker, systemd, backups, upgrades, monitoring

**Reference**
- [Envelope and documents](reference/documents.md) — all 22 document types, fields and examples
- [Sequence scenarios](reference/scenarios.md) — the 36 transaction scenarios
- [HTTP API](reference/http-api.md) — every endpoint a node serves
- [Python API](reference/python-api.md) · [TypeScript SDK](reference/typescript-sdk.md)
- [Security profile](reference/security.md) — signatures and proofs
- [Errors](reference/errors.md) · [Extensions](reference/extensions.md)
- [Command-line tools](reference/cli.md)
- [Configuration and environment variables](reference/configuration.md)

**Prove it works**
- [Conformance](conformance.md) — offline suites and the live node run
- [Build an implementation](implementers.md) — for independent teams · [Implementations](../IMPLEMENTATIONS.md)

**Examples**
- [Example agents](../examples/README.md) — buyer, supplier and logistics agents · [Operating the sandbox](../sandbox/README.md)

**Contribute**
- [Development and release](development.md) · [Roadmap](roadmap.md) · [Governance](../GOVERNANCE.md)

## What works today

| Path | Status |
|---|---|
| 1. Library | ✅ |
| 2. Agent on a node | ✅ on any conforming node, including ACN Cloud |
| 2a. MCP | ✅ |
| 2b. Other languages | ✅ over HTTP, with signing test vectors; no SDK |
| 3. Private node | ✅ |
| 4. Federation | ✅ between any conforming nodes, ACN Cloud included |
| 5. Platform as a node | ✅ |
| 6. Hosted agents on ACN Cloud | ❌ planned |
| 7. A2A | ✅ |
