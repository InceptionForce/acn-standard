# Open ACN TypeScript SDK

Typed, zero-runtime-dependency helpers for ACN 0.1: envelope construction,
validation (the same verdicts as the Python reference), Ed25519 Web Crypto signing, native submission, the A2A 1.0 binding and the
delivery inbox. It will be published to npm as `open-acn`; until then, build
from source with
`npm ci && npm run build`.

```ts
import {AcnClient, buildEnvelope, signEnvelope} from "open-acn";

const envelope = buildEnvelope({
  documentType: "request_for_quote",
  sender: "agent:company-a:procurement",
  recipient: "agent:company-b:sales",
  document: {
    currency: "GHS",
    deliveryLocation: "Accra, GH",
    responseDeadline: new Date(Date.now() + 8 * 3600_000).toISOString(),
    items: [{lineId: "line-1", description: "Blue 0.45mm PPGL roofing sheets",
             quantity: "500", unit: "sheet"}],
  },
});
const signed = await signEnvelope(envelope, privateKey, "key:company-a:2026-01");
const result = await new AcnClient("https://acn.example.com").submit(signed);
// {transactionId, messageId, status: "rfq_open", duplicate: false}
```

Receiving: `claimDeliveries(proof)` returns leased deliveries; finish each
with `acknowledgeDelivery(deliveryId, proof, leaseId)` or
`rejectDelivery(deliveryId, proof, reason, leaseId)`.

Remote endpoints must use HTTPS; only `http://localhost` is accepted for
development. Guides: [Build an agent](../docs/getting-started/agent-on-a-node.md);
reference: [TypeScript SDK](../docs/reference/typescript-sdk.md).
