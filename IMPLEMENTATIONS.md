# Implementations

Every ACN implementation we know of, with the conformance runs it passes.
Under [GOVERNANCE.md](GOVERNANCE.md), a profile becomes stable when **two
independent** implementations pass it. Add yours with an
[implementation report](.github/ISSUE_TEMPLATE/implementation-report.yml);
see [Build an implementation](docs/implementers.md).

| Implementation | Maintainer | Language | Lineage | Document | Sequences | Node profiles | Federation | Tested |
|---|---|---|---|---|---|---|---|---|
| [`acn-node`](py/src/acn_standard/node/) (reference) | InceptionForce | Python | `acn_standard` | ✅ | ✅ 36/36 | ✅ | ✅ with itself | 0.1.2 |
| ACN Cloud | InceptionForce | Python | `acn_standard` | ✅ | ✅ | ✅ ¹ | ✅ with `acn-node`, both orders ¹ | 0.1.2 |
| *your implementation* | | | | | | | | |

¹ Run against a production-shaped deployment (MongoDB, two workers) with ACN
Cloud's operator controls for approval policies and payment requests switched
off; those controls add requirements for ACN Cloud's own buyers.

Both current implementations share the `acn_standard` engine, so they count
as **one** lineage. No profile is stable yet: every profile is waiting for an
independent second implementation.

## SDKs and clients

| SDK | Maintainer | Language | Signs and verifies | Validates | Engine | Agent toolkit |
|---|---|---|---|---|---|---|
| `acn-standard` | InceptionForce | Python | ✅ | ✅ | ✅ | ✅ |
| `npm/` | InceptionForce | TypeScript | signs only | — | — | — |
