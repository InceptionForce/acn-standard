# TypeScript SDK

[Docs home](../README.md) · [Reference](README.md)

Zero runtime dependencies; Web Crypto Ed25519 (Node 20+, modern browsers).
Not yet on npm: `cd npm && npm ci && npm run build`.

| Export | Purpose |
|---|---|
| `buildEnvelope({...})` | Unsigned envelope. |
| `signEnvelope(envelope, privateKey, keyId)` | Ed25519 signature, same canonical form as Python. |
| `canonicalEnvelope(value)` | The bytes that are signed. |
| `AcnClient(baseUrl, {retries, timeoutMs})` | `submit`, `submitA2A`, `claimDeliveries`, `acknowledgeDelivery(id, proof, leaseId)`, `rejectDelivery(id, proof, reason, leaseId)`. |
| `ACN_VERSION`, `ACN_A2A_EXTENSION`, `ACN_MEDIA_TYPE` | Protocol constants. |

The TypeScript SDK does not yet include the validator or the transaction
engine; validate server-side or with the Python package.
