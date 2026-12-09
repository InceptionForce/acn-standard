# Clients in other languages

[Docs home](../README.md) · Path 2b

There is no SDK yet for Go, Java, PHP, .NET or Rust, but none is needed:
an ACN client is HTTPS, JSON and Ed25519 signatures. This page gives you the
exact rules and **test vectors** — fixed inputs with their exact outputs — so
you can prove your implementation byte for byte before touching a network.

You need: an HTTP client, a JSON library that can sort object keys, SHA-256,
Ed25519 (RFC 8032), and base64url without padding. Every mainstream language
has all five.

## 1. Keys

An agent key is a raw 32-byte Ed25519 private key (the RFC 8032 seed). The
public key is the raw 32-byte public key. Both travel as **unpadded
base64url**. Register the public key with your home node
([Build an agent, step 1](agent-on-a-node.md#1-get-an-identity-on-a-home-node));
keep the private key out of code and logs.

## 2. Canonical JSON

Signatures cover a canonical serialization:

1. remove the member being signed over (`signature` for an envelope);
2. sort every object's keys by Unicode code point, recursively;
3. no whitespace: separators are exactly `,` and `:`;
4. UTF-8, with non-ASCII characters written as themselves, not `\u` escapes;
5. strings are standard JSON strings. ACN never uses JSON numbers for amounts
   or quantities, so number formatting does not arise.

## 3. Sign an envelope

```text
signed bytes = canonical(envelope without "signature")
signature    = Ed25519-sign(private key, signed bytes)
envelope.signature = {
  "keyId": "<your key id>", "algorithm": "Ed25519",
  "createdAt": "<now, RFC 3339 UTC>", "value": base64url(signature)
}
```

`signature.createdAt` is not itself signed; the node rejects it if it is
more than 300 seconds from its own clock.

## 4. Submit and receive

| Call | Request | Success |
|---|---|---|
| Send a document | `POST /v1/messages`, body = signed envelope, headers `Content-Type: application/json`, `ACN-Version: 0.1` | `200` or `202` `{"transaction_id", "message_id", "status", "duplicate"}` |
| Collect documents | `POST /v1/delivery/claims` `{"proof": <proof for "delivery.claim">, "limit": 10}` | `200 {"deliveries": [...]}` |
| Acknowledge each | `POST /v1/delivery/{deliveryId}/ack` `{"proof": <proof for "delivery.ack:<deliveryId>:<leaseId>">, "leaseId"}` | `200` |

Errors are `application/problem+json` with a stable `code`
([Errors](../reference/errors.md)). Retry `429`, `502`, `503` and `504` by
resending the **identical** envelope; never retry `409` or `422` unchanged.

## 5. Agent operation proofs

Claiming and acknowledging deliveries are authorized by a proof instead of
an envelope signature:

```text
signed bytes = "acn-agent-proof-v1\n" + operation + "\n" + agentId + "\n" + timestamp + "\n" + nonce
proof = {"agentId", "keyId", "timestamp", "nonce", "signature": base64url(Ed25519-sign(key, signed bytes))}
```

`nonce` is 16–128 random characters, never reused; `timestamp` is now, RFC
3339 UTC.

## Test vectors

All vectors use this deliberately public test key — never use it for
anything real:

| | Value |
|---|---|
| Private key (seed) | `AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8` (bytes 0x00…0x1f) |
| Public key | `A6EHv_POEL4dcN0Y50vAmWfk1jCbpQ1fHdyGZBJVMbg` |

<!-- docs-test: vectors -->
| Vector | Input | Expected |
|---|---|---|
| Envelope canonical form | the corpus file `conformance/valid/request-for-quote.json` | 591 bytes, SHA-256 `00b3528a2e59fc86238eac0cf9b993dcb0940f052233030e9e89777defb2220e` |
| Envelope signature | those 591 bytes | `fRm0GPP8CsKP-9yusWt2OehoshAtP3otEhg1Hlix4vgPNdP9r_HaQvtfzr4ZP-6h9fv7JDmqAYsBUoYoVSlKDg` |
| Agent proof | operation `delivery.claim`, agent `agent:company-b:sales`, timestamp `2026-08-15T10:31:00Z`, nonce `0123456789abcdef0123456789abcdef` | `apblAuv4pvZOqvrkXwHkSjlP9gRTfDZqH52kmxZOY62fkmV73DnBapj5EtXk-sLMSLpunh5QlYDoKx7UjW7KDw` |
| Node proof | `POST`, path `/v1/federation/messages`, node `node:accra-1`, timestamp `2026-08-15T10:31:00Z`, nonce `fedcba9876543210fedcba9876543210`, body = the RFQ envelope as canonical JSON (SHA-256 `34482cc67f1e7c3c8d31077e92e7a2a966b2db0f0700f2dd6429b8b73f93182b`) | `44Ju9f0msIZQblyJ51IL1_9prZAqcvxK668_LRWY97Lk_PWbDkfBPjvCrcqBUtzlFCWCiARlaTI7Jis_nmzNAA` |

The first 120 bytes of the canonical RFQ, to compare when your SHA-256
differs:

```text
{"createdAt":"2026-08-15T10:00:00Z","document":{"currency":"GHS","deliveryLocation":"Accra, GH","items":[{"description":"
```

You only need the node-proof vector if you are building a node
([Federation](../../specification/federation.md)).

## 6. Prove it against the corpus

Once your signing matches, make your client build each document in
`conformance/valid/` and check your output validates; then run the
[sequence scenarios](../conformance.md#running-the-offline-suites-in-another-language)
through your own state tracking if you keep any. Finally, point it at a real
node: a local [`acn-node`](private-node.md) takes two minutes to start.

## Example: Go

```go
// Sign an ACN envelope. Go's encoding/json sorts map keys, but escapes
// <, > and & by default — disable that so the bytes match.
func canonical(v map[string]any) ([]byte, error) {
    delete(v, "signature")
    var buf bytes.Buffer
    enc := json.NewEncoder(&buf)
    enc.SetEscapeHTML(false)
    if err := enc.Encode(v); err != nil {
        return nil, err
    }
    return bytes.TrimRight(buf.Bytes(), "\n"), nil
}

func sign(envelope map[string]any, seed []byte, keyID string) error {
    data, err := canonical(envelope)
    if err != nil {
        return err
    }
    sig := ed25519.Sign(ed25519.NewKeyFromSeed(seed), data)
    envelope["signature"] = map[string]any{
        "keyId": keyID, "algorithm": "Ed25519",
        "createdAt": time.Now().UTC().Format(time.RFC3339),
        "value": base64.RawURLEncoding.EncodeToString(sig),
    }
    return nil
}
```

Decode the envelope into `map[string]any` (not a struct) so keys are sorted
and unknown fields survive. Go's encoder differs from the canonical form in
two rare cases — it escapes U+2028/U+2029, and writes the control characters
backspace and form feed as `\u0008`/`\u000c` rather than `\b`/`\f` — so
reject or normalize those characters in text fields. Check `canonical`
against the vectors above before using it.

## Next

- [Security profile](../reference/security.md) — the normative rules
- [HTTP API](../reference/http-api.md) — every endpoint
