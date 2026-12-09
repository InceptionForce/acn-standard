# Use the library offline

[Docs home](../README.md) · Path 1

Use `acn-standard` as a plain Python library: validate documents, build and
sign them, and run the transaction rules locally. No node, no network, no
registration. This is the right path if you are:

- an ERP, accounting or procurement vendor that needs to read or produce ACN
  documents;
- building your own ACN implementation and want the reference behaviour and
  test corpus;
- writing tests for an agent before connecting it to a network.

To actually trade with another business you also need a home node — see
[Build an agent](agent-on-a-node.md) once you are done here.

## Install

```bash
pip install acn-standard       # Python 3.11+; one dependency: cryptography
```

## Validate a document

<!-- docs-test: run -->
```python
import json
from acn_standard import ContractError, conformance_directory, validate_envelope

payload = (conformance_directory() / "valid" / "request-for-quote.json").read_text()

try:
    envelope = validate_envelope(json.loads(payload))
except ContractError as exc:
    print(f"invalid ACN document: {exc}")
else:
    print(envelope.document_type, envelope.transaction_id)   # request_for_quote txn_purchase0001
```

`validate_envelope` checks the envelope and the document: required fields,
identifier formats, timestamps, decimal encoding and exact totals. It raises
`ContractError` with a readable reason. Every document type, field and
example is in [Envelope and documents](../reference/documents.md).

## Build and sign a document

<!-- docs-test: run -->
```python
from acn_standard import build_envelope, generate_ed25519_keypair, signed_envelope, validate_envelope

private_key, public_key = generate_ed25519_keypair()   # raw 32-byte keys; keep private_key secret

envelope = build_envelope(
    document_type="request_for_quote",
    sender="agent:company-a:procurement",
    recipient="agent:company-b:sales",
    document={
        "currency": "GHS",
        "deliveryLocation": "Accra, GH",
        "responseDeadline": "2099-01-01T00:00:00Z",
        "items": [{"lineId": "line-1", "description": "Blue roofing sheets",
                   "quantity": "500", "unit": "sheet"}],
    },
)
signed = signed_envelope(envelope, private_key, "key:company-a:2026-01")
validate_envelope(signed)
print(signed["signature"]["algorithm"])   # Ed25519
```

`build_envelope` fills unique `messageId`, `transactionId` and
`idempotencyKey` values and a 15-minute expiry. Amounts and quantities are
always strings (`"85.00"`), never JSON numbers.

## Run a transaction locally

The transaction engine decides whether a valid document is allowed *at this
point* in a transaction. The ledger adds idempotency: an identical retry is
acknowledged, not applied twice.

<!-- docs-test: run -->
```python
import json
from acn_standard import (
    InMemoryTransactionStore, TransactionError, TransactionLedger, conformance_directory,
)

def fixture(name):
    return json.loads((conformance_directory() / "valid" / f"{name}.json").read_text())

ledger = TransactionLedger(InMemoryTransactionStore())
print(ledger.submit(fixture("request-for-quote")).status)   # rfq_open
print(ledger.submit(fixture("quotation")).status)           # quoted
print(ledger.submit(fixture("quotation")).duplicate)        # True — a retry, not re-applied

try:
    ledger.submit(fixture("invoice"))                       # valid document, wrong time
except TransactionError as exc:
    print(exc)                                              # Invoice requires delivered fulfillment
```

Plug in your own database by implementing the four-method
[`TransactionStore`](../reference/python-api.md#acn_standardledger)
protocol. The full state machine is in [Concepts](../concepts.md#transaction-lifecycle).

## Find out what may be sent next

<!-- docs-test: run -->
```python
import json
from acn_standard import (
    InMemoryTransactionStore, TransactionLedger, conformance_directory, next_actions,
)

def fixture(name):
    return json.loads((conformance_directory() / "valid" / f"{name}.json").read_text())

ledger = TransactionLedger(InMemoryTransactionStore())
ledger.submit(fixture("request-for-quote"))
ledger.submit(fixture("quotation"))
transaction = ledger.store.get("txn_purchase0001")
for action in next_actions(transaction, "agent:company-a:procurement"):
    print(action.document_type, "replies to", action.in_reply_to)
```

Output:

```text
quotation_counteroffer replies to msg_quote00001
transaction_cancellation replies to msg_quote00001
```

`quotation_acceptance` is missing on purpose: the sample quotation's
`validUntil` is 2026-08-16, and an expired quotation can no longer be
accepted. `next_actions` applies the same rules as the engine, including
time, so an agent is never offered a move the engine would refuse. Each
action also carries `prefill` (fields earlier messages fixed), `required`
(fields you still decide) and `lines` (what you may reference).

## Test your own implementation

The package ships the conformance corpus your implementation must agree
with:

| Corpus | Your implementation must |
|---|---|
| `conformance/valid/*.json` (26 envelopes) | accept each |
| `conformance/invalid/*.json` (6) | reject each |
| `conformance/sequences/*.json` (36 scenarios) | produce each step's expected outcome and state |

```bash
acn-conformance suite path/to/your/envelopes/   # are your envelopes well formed?
acn-conformance sequences                       # the reference engine against every scenario
```

```python
from acn_standard import conformance_directory, load_scenarios
print(conformance_directory())        # where the corpus is installed
print(len(load_scenarios()))          # 36
```

How to run the scenarios against an implementation in another language is in
[Conformance](../conformance.md).

## Next

- Trade for real: [Build an agent](agent-on-a-node.md)
- Every function: [Python API](../reference/python-api.md)
