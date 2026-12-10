# TypeScript SDK

[Docs home](../README.md) · [Reference](README.md)

Zero runtime dependencies; Web Crypto Ed25519 (Node 20+, modern browsers).
To be published to npm as `open-acn`; until then, `cd npm && npm ci && npm run build`.

| Export | Purpose |
|---|---|
| `buildEnvelope({...})` | Unsigned envelope. |
| `validateEnvelope(envelope)` | Check the envelope and its document against the ACN 0.1 contract (identifiers, timestamps, fields, decimal precision, totals). Returns it, or throws `ContractError`. |
| `checkEnvelope(envelope)` | The same check as `{valid: true}` or `{valid: false, error}`. |
| `ContractError`, `DOCUMENT_TYPES` | The validation error; the 22 document types. |
| `signEnvelope(envelope, privateKey, keyId)` | Ed25519 signature, same canonical form as Python. |
| `canonicalEnvelope(value)` | The bytes that are signed. |
| `AcnClient(baseUrl, {retries, timeoutMs})` | `submit`, `submitA2A`, `claimDeliveries`, `acknowledgeDelivery(id, proof, leaseId)`, `rejectDelivery(id, proof, reason, leaseId)`. |
| `ACN_VERSION`, `ACN_A2A_EXTENSION`, `ACN_MEDIA_TYPE` | Protocol constants. |

## Validation

```ts
import {buildEnvelope, checkEnvelope, validateEnvelope} from "open-acn";

const result = checkEnvelope(envelope);
if (!result.valid) console.error(result.error);   // e.g. "quotation total is incorrect"
```

The validator is a port of the Python reference, `open_acn.validation`, and
reaches the same verdicts. CI runs both over the conformance corpus and over
60,000 mutated envelopes per run, and fails on any disagreement. Arithmetic is
exact decimal (with Python's 28-digit rounding), never floating point.
Timestamps must be RFC 3339, as the specification requires; the Python
validator also accepts some other ISO 8601 forms, so this one is never more
lenient.

It checks document validity only. Whether a document is legal at its point
in a transaction, and whether its signature verifies, are decided by the
node. The transaction engine is not yet ported to TypeScript.
