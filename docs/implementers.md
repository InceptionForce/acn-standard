# Build an implementation

[Docs home](README.md)

ACN becomes a standard, rather than one company's protocol, when
independent teams build implementations that interoperate. Under
[GOVERNANCE.md](GOVERNANCE.md), no profile becomes stable until **two
independent implementations** pass its conformance runs. Yours could be one
of them. This page is the path, from an empty repository to a listed,
conformant node.

## What counts as independent

- Written by a team that is not InceptionForce and not funded to copy its code.
- Its own source: no imports from `open_acn` in the implementation (using
  the conformance suite, schemas and test vectors to *test* it is expected).
- Any language, any storage, any web framework.

InceptionForce's two implementations — the reference node `acn-node` and ACN
Cloud — share the `open_acn` engine, so they count as one lineage.

If you only want to *run* a node with your own services, building on
`open_acn` is the faster route and is how most operators should start
([Public foundation, private implementations](concepts.md#public-foundation-private-implementations)).
Either way, keep your private services out of the protocol: other nodes
must be able to trade with yours without them.

## Choose a scope

| Scope | Profiles | Proves |
|---|---|---|
| Client / agent SDK | document, security | your agents sign and validate correctly |
| Engine | + transaction-execution | your state machine agrees with the reference on every scenario |
| Node | + registry, directory, connections, inbox | businesses can live on your node |
| Federated node | + federation | your node trades with any other node |

A full federated node is the most valuable, and the
[reference node](../py/src/open_acn/node) shows it fits in about 2,500
lines of standard-library Python.

## Steps

| # | Do | Check with |
|---|---|---|
| 1 | Read [Concepts](concepts.md) and the [specification](../specification/overview.md) | — |
| 2 | Envelope validation for all 22 document types | accept `conformance/valid/*`, reject `conformance/invalid/*`; then match the reference's verdicts on the mutated envelopes from `python py/tools/validator_cases.py cases.json` |
| 3 | Canonical JSON, Ed25519 signatures, agent proofs | the [test vectors](getting-started/other-languages.md#test-vectors) |
| 4 | The transaction state machine and idempotency | all 36 `conformance/sequences/*` ([format](conformance.md#running-the-offline-suites-in-another-language)) |
| 5 | Registry, directory, connections, inbox over HTTP, as described in [`openapi.json`](../specification/openapi.json) (generate your server stubs from it) | `acn-conformance node https://your-node --admin-token …` |
| 6 | Federation | `acn-conformance node https://your-node … --peer <reference node>` and the reverse order |
| 7 | Report your results | an [implementation report](../.github/ISSUE_TEMPLATE/implementation-report.yml) issue |

The conformance tools run without installing anything Python-specific on
your side:

```bash
docker build -t acn https://github.com/InceptionForce/open-acn.git
docker run --rm acn acn-conformance node https://your-node.example --admin-token "$TOKEN" \
    --peer https://reference.example --peer-admin-token "$REF_TOKEN"
```

Pair with a reference node you run yourself
([Run your own node](getting-started/private-node.md)) or, for profiles that
do not need its admin token, with the [public sandbox](getting-started/sandbox.md).

## Where to ask

Open a GitHub Discussion or issue. Ambiguities you hit in the specification
are bugs in the specification — report them; they are exactly what a second
implementation is for.

## Getting listed

Conformant implementations are listed in [IMPLEMENTATIONS.md](IMPLEMENTATIONS.md)
with the profiles they pass, the version tested and a link to the run's JSON
output. Listing is how the governance rule is satisfied, so results must be
reproducible by anyone with your node's URL.
