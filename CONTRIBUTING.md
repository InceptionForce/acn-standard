# Contributing

Thank you for helping build an open commerce network. Contributions of every
size are welcome — a typo, a clarified paragraph, a test, an SDK in a new
language, a whole independent implementation.

## Ways to contribute

| You want to | Start here |
|---|---|
| Report a bug or an unclear part of the specification | Open an issue. Specification ambiguities are bugs. |
| Build an independent implementation | [Build an implementation](docs/implementers.md), then file an [implementation report](.github/ISSUE_TEMPLATE/implementation-report.yml) |
| Propose a change to the protocol | Open an issue first describing the problem; see *Normative changes* below |
| Improve docs, examples or the reference code | Open a pull request |

## Normative changes

Changes to what implementations must do follow [GOVERNANCE.md](GOVERNANCE.md):
a written problem statement and compatibility impact, the JSON Schema change,
at least one conformance scenario, and reference SDK support. Changes to
which transitions are legal count as wire changes
([COMPATIBILITY.md](COMPATIBILITY.md)).

## Development

```bash
pip install -e '.[test]' 'black>=26,<27'
python -m unittest discover -s py/tests -v
black --check py/src py/tests py/tools
cd npm && npm ci && npm test
```

Everything CI checks is in [docs/development.md](docs/development.md). The
docs are tested too: examples must match the corpus and every link must
resolve.

## Pull requests

- One change per pull request, with a test that fails without it.
- Keep the specification, schemas, conformance files and reference code in
  step in the same pull request.
- By contributing you agree your contribution is licensed under the
  [Apache License 2.0](LICENSE).

Participation is governed by our [Code of Conduct](CODE_OF_CONDUCT.md).
