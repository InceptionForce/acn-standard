# Errors

[Docs home](../README.md) · [Reference](README.md)


`/v1` errors are `application/problem+json`
([`schemas/common/problem.schema.json`](../../py/src/acn_standard/schemas/common/problem.schema.json)):

```json
{
  "type": "urn:acn:problem:http.409",
  "title": "State conflict",
  "status": 409,
  "code": "acn.http.409",
  "detail": "Invoice requires delivered fulfillment",
  "requestId": "4f1c2a9e7b",
  "specVersion": "0.1"
}
```

| `code` | When |
|---|---|
| `acn.version.unsupported` | `ACN-Version` other than `0.1` (includes `supportedVersions`) |
| `acn.request.invalid` | Body is not the expected structure |
| `acn.request.too_large` | Body over the size limit |
| `acn.rate_limit.exceeded` | Rate limit hit (includes `retryAfterSeconds`) |
| `acn.http.<status>` | Any other refusal, e.g. `acn.http.409` for a lifecycle refusal |

Branch on `status` and `code`, never on `detail`. Servers never echo secrets
or submitted payloads in errors. Spec:
[`versioning-and-errors.md`](../../specification/versioning-and-errors.md).
