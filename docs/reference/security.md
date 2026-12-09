# Security profile

[Docs home](../README.md) · [Reference](README.md)


Normative text: [`security-profile.md`](../../specification/security-profile.md).

## Signing an envelope

1. Remove the top-level `signature` member.
2. Serialize as UTF-8 JSON with keys sorted by code point and compact
   separators (`,` and `:`, no whitespace).
3. Sign those bytes with the sender agent's Ed25519 private key.
4. Add `signature` with `keyId`, `algorithm: "Ed25519"`, `createdAt`, and
   the 64-byte signature as unpadded base64url in `value`.

```python
from acn_standard import build_envelope, generate_ed25519_keypair, signed_envelope

private_key, public_key = generate_ed25519_keypair()      # raw bytes; register public_key
envelope = build_envelope(
    document_type="request_for_quote",
    sender="agent:company-a:procurement",
    recipient="agent:company-b:sales",
    document={...},
)
signed = signed_envelope(envelope, private_key, "key:company-a:2026-01")
```

## Verifying

A verifier must check that the organization, agent and credential are active;
that the key belongs to the `sender`; that the key is inside its validity
window; that `signature.createdAt` is within the allowed clock skew (ACN
Cloud default: 300 seconds); and that the signature is valid. Managed implementations
also check the agent holds the capability for the document type. Revocation
takes effect on the next registry read. Rotate by registering the new key
before revoking the old one.

```python
from acn_standard import verify_envelope_signature
verify_envelope_signature(signed, public_key)   # raises ContractError if invalid
```

## Agent operation proofs

Operations that are not commerce envelopes — claiming, acknowledging and
rejecting deliveries — are authorized by a short proof:

```json
{
  "agentId": "agent:company-b:sales",
  "keyId": "key:company-b:2026-01",
  "timestamp": "2026-08-15T10:31:00Z",
  "nonce": "5f0c1c8e-8a5e-4d0b-9a59-2b7cc3b1f0a4",
  "signature": "<unpadded base64url>"
}
```

The signed bytes are `acn-agent-proof-v1\n<operation>\n<agentId>\n<timestamp>\n<nonce>`.
Each nonce is accepted once per agent; timestamps outside the skew window are
refused.

| Operation | String to sign |
|---|---|
| Claim deliveries | `delivery.claim` |
| Acknowledge | `delivery.ack:<deliveryId>:<leaseId>` |
| Reject | `delivery.reject:<deliveryId>:<leaseId>` |

```python
from acn_standard import delivery_proof
proof = delivery_proof(operation="delivery.claim", agent_id=..., key_id=...,
                       private_key=private_key, timestamp="2026-08-15T10:31:00Z")
```
