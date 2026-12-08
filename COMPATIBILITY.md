# Compatibility and deprecation

ACN Standard `0.1.x`, the Python SDK `0.1.x`, TypeScript SDK `0.1.x`, and ACN Cloud
`0.1.x` implement wire version `0.1`. Patch releases may clarify validation, fix
bugs and add library APIs, but do not remove fields, document types or
accepted transitions.

A change to which transitions are legal is a wire change even though no
schema changes: it is announced in the changelog, reflected in
`conformance/sequences`, and treated like any other contract change.

Deprecations are announced in the changelog and specification, remain supported for
at least one minor release, and include a replacement and removal target. A breaking
wire change uses a new major protocol version and a distinct media-type version.

The A2A binding targets A2A `1.0`; clients must send `A2A-Version: 1.0` and the ACN
extension URI. Unknown optional envelope extensions must be preserved.
