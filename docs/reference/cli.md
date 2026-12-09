# Command-line tools

[Docs home](../README.md) · [Reference](README.md)


Both are installed with the Python package.

## `acn-conformance`

Every command prints one JSON object and exits `0` when conformant, `1`
otherwise.

| Command | Does |
|---|---|
| `acn-conformance validate FILE` | Validate one envelope. |
| `acn-conformance validate-a2a FILE` | Validate an A2A `SendMessage` request carrying an envelope. |
| `acn-conformance verify FILE --public-key KEY` | Validate and verify the signature (`KEY`: base64url raw Ed25519 public key). |
| `acn-conformance suite DIRECTORY` | Validate every `*.json` envelope in a directory. |
| `acn-conformance sequences [DIRECTORY]` | Run sequence scenarios against the reference engine (default: the bundled set). |
| `acn-conformance node URL --admin-token T [--peer URL --peer-admin-token T]` | Live run against a node, or a federated pair ([`node-conformance.md`](../../specification/node-conformance.md)). |

```bash
$ acn-conformance node https://a.example --admin-token "$A" --peer https://b.example --peer-admin-token "$B"
{"conformant":true,"specVersion":"0.1","checks":[{"name":"node: GET /.well-known/acn answers","passed":true,"detail":""}, ...]}
```

`python py/tools/live_conformance.py URL [--public-key KEY]` is a lighter
probe of discovery, the Agent Card and version negotiation that needs no
admin token.

## `acn-node`

Runs a reference node, configured entirely by `ACN_NODE_*` environment
variables (next section). `acn-node --print-config` prints the effective
configuration with secrets redacted.
