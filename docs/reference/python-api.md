# Python API

[Docs home](../README.md) · [Reference](README.md)

Everything `pip install acn-standard` gives you, by module. Task-oriented guides are in [Getting started](../README.md#choose-your-path).

## Python — `acn_standard`

| Function or class | Purpose |
|---|---|
| `validate_envelope(value)` | Validate one envelope; returns `CommerceEnvelope` or raises `ContractError`. |
| `build_envelope(document_type=, sender=, recipient=, document=, transaction_id=None, message_id=None, idempotency_key=None, in_reply_to=None, expires_in=timedelta(minutes=15), now=None)` | Unsigned envelope with unique defaults for ids and key. |
| `generate_ed25519_keypair()` | `(private_bytes, public_bytes)`, raw 32 bytes each. |
| `signed_envelope(envelope, private_key, key_id)` / `sign_envelope(envelope, key_obj, key_id)` | Add a signature. |
| `verify_envelope_signature(envelope, public_key)` | Verify one. |
| `delivery_proof(operation=, agent_id=, key_id=, private_key=, timestamp=, nonce=None)` | Agent operation proof. |
| `parse_a2a_message(value)` / `a2a_result_message(request, result)` | A2A binding helpers. |
| `sign_agent_card` / `verify_agent_card_signature` | Agent Card JWS. |
| `validate_network_extension(extensions, document_type)` | `acn.network` rules. |
| `schema_directory()` / `conformance_directory()` | Bundled schemas and corpus. |
| `AcnClient` | HTTP client, below. |
| Engine, ledger, scenarios | See [Transaction engine](#transaction-engine-python). |

```python
from acn_standard import AcnClient

client = AcnClient("https://acn.example.com", timeout=30, retry_attempts=2, retry_delay=0.25)
submission = client.submit(signed)                     # POST /v1/messages
submission = client.submit_a2a(signed, "a2a-msg-1")    # POST /a2a/v1/message:send

for delivery in client.claim_deliveries(claim_proof)["deliveries"]:
    handle(delivery["envelope"])
    client.acknowledge_delivery(delivery["deliveryId"], ack_proof, lease_id=delivery["leaseId"])
```

| `AcnClient` argument | Default | Meaning |
|---|---|---|
| `base_url` | — | Node URL. Must be `https://`; `http://localhost` allowed for development. |
| `timeout` | `30` | Seconds per request. |
| `retry_attempts` | `2` | Extra attempts on `429`, `502`, `503`, `504` and connection errors. |
| `retry_delay` | `0.25` | Base backoff in seconds, doubled each attempt. |

Failures raise `AcnClientError` with `status`, `code`, `detail` and
`retryable`.

# Transaction engine (Python)

## `acn_standard.lifecycle`

```python
from acn_standard import CommerceTransaction, TransactionError, apply_envelope, transaction_state, validate_envelope

transaction = apply_envelope(None, validate_envelope(rfq))         # opens: status "rfq_open"
apply_envelope(transaction, validate_envelope(quotation))          # mutates in place: "quoted"
transaction_state(transaction)
# {'status': 'quoted', 'negotiationRound': 0, 'fulfillmentStatus': None, 'paymentStatus': None,
#  'settlementStatus': None, 'disputeStatus': None, 'returnStatus': None}
```

| Name | Purpose |
|---|---|
| `CommerceTransaction` | Dataclass holding the full transaction state; one `apply_<document_type>` method per type, plus `apply(envelope)` to dispatch. |
| `apply_envelope(transaction, envelope)` | Opens a transaction from an RFQ (`transaction` is `None`) or advances it. Raises `TransactionError` if illegal. |
| `transaction_state(transaction)` | The portable state summary scenarios assert on. |
| `STATUSES` | Every value `status` can take. |
| `TransactionError` | The document is well formed but illegal now. |
| `CommerceTransaction.MAX_COUNTEROFFERS` | Negotiation bound, default `DEFAULT_MAX_COUNTEROFFERS` (20). Override on a subclass. |

```python
class StrictTransaction(CommerceTransaction):
    __slots__ = ()
    MAX_COUNTEROFFERS = 5        # publish as maxCounteroffers in /.well-known/acn
```

## `acn_standard.ledger`

The full submission path: validate → deduplicate → governance → apply →
commit.

```python
from acn_standard import InMemoryTransactionStore, TransactionLedger

class PartnerPolicy:
    def check(self, envelope):
        if not connected(envelope.sender, envelope.recipient):
            raise PermissionError("organizations are not connected")
        return {"decision": "connected-partners"}       # recorded on the accepted event

ledger = TransactionLedger(InMemoryTransactionStore(), governance=PartnerPolicy())
result = ledger.submit(wire_envelope)    # SubmissionResult(transaction_id, message_id, status, duplicate)
```

| Name | Purpose |
|---|---|
| `TransactionLedger(store, governance=None)` | `submit(wire_value) -> SubmissionResult`. Raises `ContractError` (malformed), `TransactionError` (illegal or key reuse), or whatever the governance hook raises. |
| `SubmissionResult` | `transaction_id`, `message_id`, `status`, `duplicate`. |
| `TransactionStore` | Protocol: `get`, `idempotency_hash`, `commit`. Implement it for your database. `commit` must store the transaction, the idempotency record and the event atomically, and raise `StoreConflict` when a concurrent commit wins a uniqueness constraint. |
| `InMemoryTransactionStore` | Reference store for tests and single-process nodes. Exposes `events` and `envelopes`. |
| `StoreConflict` | Raised by a store on a lost race; the ledger turns it into a duplicate or a refusal. |
| `payload_hash(wire_value)` | The SHA-256 an idempotency key is bound to. |
| `TransactionLedger.prepare(wire)` / `.commit(prepared)` | `submit` split in two: every check and the state change, then the write. A federating node prepares, forwards to the recipient's node, and commits only once that node accepts. `PreparedSubmission.duplicate` is true for a retry, which has nothing to commit. |
| `encode_transaction` / `decode_transaction` | Lossless JSON form of a transaction for persistent stores (decimals, datetimes and tuples are tagged). |

The accepted event a store receives:

```json
{
  "eventType": "acn.quotation.accepted",
  "transactionId": "txn_purchase0001",
  "messageId": "msg_quote00001",
  "sender": "agent:company-b:sales",
  "recipient": "agent:company-a:procurement",
  "payloadHash": "<sha256 hex>",
  "governanceDecision": "connected-partners"
}
```

## `acn_standard.scenarios`

| Name | Purpose |
|---|---|
| `load_scenarios(directory=None)` | Load scenario JSON (default: the bundled set). |
| `run_scenario(scenario, ledger_factory=None)` | Run one; returns `ScenarioResult(id, passed, failures)`. |
| `run_scenarios(scenarios=None, ledger_factory=None)` | Run many. |

`ledger_factory` lets you run the scenarios against your own store or
governance hook: `run_scenarios(ledger_factory=lambda: TransactionLedger(MyStore()))`.
