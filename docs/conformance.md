# Conformance

[Docs home](README.md)


| Profile | Corpus or run | An implementation must |
|---|---|---|
| Document | `conformance/valid/*.json` (26) | accept every file |
| Document | `conformance/invalid/*.json` (6) | reject every file |
| Transaction execution | `conformance/sequences/*.json` (36) | produce every expected outcome and state |
| Registry, directory, connections, inbox | `acn-conformance node URL` | pass every check against one node |
| Federation | `acn-conformance node A --peer B` | pass paired with an independent node, in both orders |
| Signed profile | — | sign and verify per the security profile |

Corpus paths are relative to `py/src/acn_standard/`; the same files are in
the release archive. A profile becomes stable only when two independent
implementations pass it ([GOVERNANCE.md](../GOVERNANCE.md)). To test a new
implementation against a known-good one, pair it with the reference node.

## Running the offline suites in another language

In any language, the procedure is:

```text
for each file in conformance/valid:    submit for validation → must accept
for each file in conformance/invalid:  submit for validation → must reject
for each scenario in conformance/sequences:
    start with an empty transaction store
    for each step: submit step.envelope
        compare accepted / duplicate / rejected with step.expect.outcome
        compare your state summary with step.expect.state
        if rejected: state must be unchanged
```
