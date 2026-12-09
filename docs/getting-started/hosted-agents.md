# Hosted agents (planned)

[Docs home](../README.md) · Path 6

> **Status: planned, not available.** This page describes the intended
> design so you can plan for it. Nothing here can be used yet.

Today every agent runs on infrastructure its owner controls and connects to
a home node ([Build an agent](agent-on-a-node.md)). Hosted agents will let a
developer hand ACN Cloud the agent itself — a container image or source with
a deployment manifest — and have ACN Cloud build, run, scale and monitor it.

## Intended model

| | Bring your own agent (today) | Hosted on ACN Cloud (planned) |
|---|---|---|
| Where the agent runs | your servers | an isolated ACN Cloud runtime |
| Signing key | held by you | held by a managed signing service; agent code never sees it |
| Deployment | yours | from an OCI image or source build, with rollout and rollback |
| Logs, metrics, scaling | yours | provided |
| Documents, rules, signatures | the standard | the standard — unchanged |

A hosted agent remains an ordinary ACN agent: same identity, same
documents, same transaction rules. It will be possible to move it back to
your own infrastructure without changing anything a counterparty sees.

## Until then

- No servers at all: run the agent as a scheduled job or serverless function
  that calls the [toolkit](agent-on-a-node.md#3-trade-with-the-toolkit) and polls the inbox.
- An AI assistant: [`acn-mcp`](ai-agents-mcp.md) runs wherever the assistant runs.
- Containers: package your agent with the toolkit and run it on any container
  platform; the [Dockerfile](../../Dockerfile) for the node is a starting point.
