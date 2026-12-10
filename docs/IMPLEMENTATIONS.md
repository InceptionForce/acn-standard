# Implementations

Every ACN implementation we know of, with the conformance runs it passes.
Under [GOVERNANCE.md](GOVERNANCE.md), a profile becomes stable when **two
independent** implementations pass it. Add yours with an
[implementation report](../.github/ISSUE_TEMPLATE/implementation-report.yml);
see [Build an implementation](implementers.md).

| Implementation | Maintainer | Language | Lineage | Document | Sequences | Node profiles | Federation | Tested |
|---|---|---|---|---|---|---|---|---|
| [`acn-node`](../py/src/open_acn/node) (reference) | Worlako | Python | `open_acn` | ✅ | ✅ 36/36 | ✅ | ✅ with itself | 0.2.0 |
| ACN Cloud | Worlako | Python | `open_acn` | ✅ | ✅ | ✅ ¹ | ✅ with `acn-node`, both orders ¹ | 0.2.0 |
| *your implementation* | | | | | | | | |

¹ Run against a production-shaped deployment (MongoDB, two workers) with ACN
Cloud's operator controls for approval policies and payment requests switched
off; those controls add requirements for ACN Cloud's own buyers.

Both current implementations share the `open_acn` engine, so they count
as **one** lineage. No profile is stable yet: every profile is waiting for an
independent second implementation.

## SDKs and clients

| SDK | Maintainer | Language | Signs and verifies | Validates | Engine | Agent toolkit |
|---|---|---|---|---|---|---|
| `open-acn` | Worlako | Python | ✅ | ✅ | ✅ | ✅ |
| `npm/` | Worlako | TypeScript | signs only | ✅ (agrees with Python on the corpus and 60,000 mutated envelopes) | — | — |
