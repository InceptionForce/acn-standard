# Development and release

[Docs home](README.md)

# Repository layout

```text
README.md                           landing page: what ACN is, choose your path
docs/                               documentation (docs/README.md is the home page)
  getting-started/                  one guide per developer path
  reference/                        documents, scenarios, HTTP/Python API, configuration, errors
  concepts.md, use-cases.md, deployment.md, conformance.md, development.md, roadmap.md
  CONTRIBUTING.md, CODE_OF_CONDUCT.md, GOVERNANCE.md, SECURITY.md
  IMPLEMENTATIONS.md                implementations and their conformance results
  CHANGELOG.md, COMPATIBILITY.md    what changed in each release; the compatibility promise
specification/                      normative prose
  overview.md                       scope, profiles, conformance
  procurement-lifecycle.md          commercial rules per document type
  transaction-execution.md          state machine, transitions, idempotency, scenarios
  security-profile.md               Ed25519 signatures and agent proofs
  registry.md                       records, signed records, resolution, registration
  directory.md                      finding agents and organizations
  connections-and-authorization.md  capabilities, connections, the authorization rule
  delivery-inbox.md                 claim/lease/ack/reject, transaction reads
  federation.md                     node identity, peering, node proofs, forwarding
  node-conformance.md               the live conformance run
  versioning-and-errors.md, participation-and-transports.md, a2a-binding.md, network-extension.md
py/
  src/open_acn/
    models.py, validation.py        envelope model and per-document validator
    lifecycle.py, ledger.py         transaction state machine; idempotent submission, stores
    scenarios.py                    sequence scenario runner
    actions.py                      next_actions, waiting_for: what a participant may send next
    agent/                          for AI agents
      toolkit.py, journal.py        AgentToolkit: prefill, local checks, signing, inbox; SQLite journal
      server.py                     acn-mcp: the toolkit as MCP tools (extra [mcp])
    capabilities.py                 capability per document type
    security.py, a2a.py, extensions.py, sdk.py
    harness.py                      live node conformance
    cli.py                          acn-conformance
    node/                           reference node (acn-node)
      node.py                       composition: submit, forward, receive, connections, directory
      registry.py                   organizations, agents, credentials, proofs
      connections.py                connections and the authorization rule
      inbox.py                      deliveries and leases
      federation.py                 peers, node proofs, remote resolution, binding
      identity.py                   node key, signed records, node proof format
      store.py                      memory and SQLite stores
      http.py, __main__.py          stdlib HTTP binding and entry point
    schemas/                        JSON Schemas (wire-shape source of truth)
    conformance/valid|invalid|sequences/
  tests/                            includes test_node.py (federation attacks, outages, restarts)
                                    and test_docs.py (examples, links, guides run against a live node)
  tools/                            build_sequences.py, build_release.py, generate_sbom.py, live_conformance.py
npm/                                TypeScript SDK
examples/                           buyer, supplier and logistics agents; join_network.py
sandbox/                            the public sandbox: two nodes, demo businesses, HTTPS
deploy/                             docker-compose.yml, Caddyfile, nginx.conf, acn-node.service, acn-node.env.example
Dockerfile                          acn-node container image
```


```bash
pip install -e '.[test]' 'black>=26,<27'   # the black major version CI uses
python -m unittest discover -s py/tests -v     # what CI runs (starts real nodes on localhost)
black --check py/src py/tests py/tools
python py/tools/build_sequences.py --check

cd npm && npm ci && npm test
```

## Releasing

1. Update [CHANGELOG.md](CHANGELOG.md), the version (`open_acn.__version__`
   for Python, `npm/package.json` for TypeScript) and
   [COMPATIBILITY.md](COMPATIBILITY.md) in the same change. The Python version
   is single-sourced from `open_acn.__version__`.
2. Make sure CI is green, including the live two-node conformance run.
3. Build the specification archive with `python py/tools/build_release.py`.
   It packs the specification, schemas, conformance corpus, governance,
   security, changelog and compatibility documents with a checksum manifest
   and a SHA-256 sidecar file. Check the sidecar, and inspect `manifest.json`
   in the archive. Files under `py/dist/` are build output, not source.
4. Merge to `main` and tag the release.

> **Publishing is automatic.** A push to `main` whose `__version__` is not
> yet on PyPI publishes it, via `python-ci.yml`. Bump the version only in the
> change you intend to release.
