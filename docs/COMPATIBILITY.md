# Compatibility and deprecation

Package versions and the wire version are separate. Wire version `0.1` is
implemented by:

| Component | Versions |
|---|---|
| `open-acn` Python package (formerly `acn-standard`) | `0.1.x`, `0.2.x` |
| `open-acn` TypeScript SDK | `0.1.x` |
| ACN Cloud | built on `open-acn` `0.2.x` |

Nodes running any of these interoperate. A package release may rename or
reorganize its library API (as `0.2.0` renamed the Python module to
`open_acn`) and says so in the [changelog](CHANGELOG.md). Within wire version
`0.1`, releases may clarify validation, fix bugs and add APIs, but do not
remove fields, document types or accepted transitions.

A change to which transitions are legal is a wire change even though no
schema changes: it is announced in the changelog, reflected in
`conformance/sequences`, and treated like any other contract change.

Deprecations are announced in the changelog and specification, remain supported for
at least one minor release, and include a replacement and removal target. A breaking
wire change uses a new major protocol version and a distinct media-type version.

The A2A binding targets A2A `1.0`; clients must send `A2A-Version: 1.0` and the ACN
extension URI. Unknown optional envelope extensions must be preserved.
