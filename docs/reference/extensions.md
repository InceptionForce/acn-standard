# Extensions

[Docs home](../README.md) · [Reference](README.md)


Experimental or network-specific data goes under `extensions`, keyed by a
namespaced name. Receivers and relays must preserve extensions they do not
understand. An extension must not redefine amounts, participants, references,
signatures or lifecycle rules.

```json
{"extensions": {"com.example.tax": {"regime": "VAT", "rate": "0.15"}}}
```

## `acn.network` (optional)

Defined in [`network-extension.md`](../../specification/network-extension.md).

```json
{
  "extensions": {
    "acn.network": {
      "productCategories": ["office-supplies/paper"],
      "reservationEvidence": {
        "reservationId": "reservation:01J...",
        "quotationMessageId": "msg_quote00001",
        "provider": "inventory.example",
        "expiresAt": "2026-08-16T12:00:00Z",
        "evidenceHash": "sha256:<64 hex chars>"
      }
    }
  }
}
```

`productCategories`: at most 100 unique normalized category ids, on any
document. `reservationEvidence`: only on `purchase_order`, and its
`quotationMessageId` must be the order's quotation. Validate with
`validate_network_extension(extensions, document_type)`.

## `acn.finance` (required by some networks)

ACN Cloud deployments with the finance workflow enabled require this on every
`payment_intent`, naming a payment request already approved by people at the
buying organization:

```json
{"extensions": {"acn.finance": {"paymentRequestId": "payment-request:2f9c41a7b8d4"}}}
```

Without it such a deployment answers `409`. Example:
`conformance/valid/payment-intent-approved.json`.
