# Changelog

## 0.1.2 - unreleased

Wire version is unchanged (`0.1`); every 0.1.1 envelope is still valid.

- **Transaction engine is now part of the standard.** `acn_standard.lifecycle`
  (`CommerceTransaction`, `apply_envelope`, `transaction_state`, `STATUSES`)
  is the state machine that decides whether a valid document is legal at its
  point in a transaction. It was previously private to ACN Cloud, which now
  imports it from here.
- `acn_standard.ledger`: `TransactionLedger` (validate, deduplicate by
  `(sender, idempotencyKey)`, optional governance hook, apply, commit),
  `TransactionStore` protocol, `InMemoryTransactionStore`, `StoreConflict`.
- Sequence conformance: 36 multi-message scenarios under
  `conformance/sequences/`, the `acn_standard.scenarios` runner, and
  `acn-conformance sequences`.
- New normative `specification/transaction-execution.md`: status values,
  transition table, refusal semantics, idempotency, order of checks, scenario
  format.
- The negotiation bound (20) is now an overridable default; an implementation
  using another bound publishes `maxCounteroffers` in `/.well-known/acn`.
  The single-invoice total rule is normative for 0.1 rather than described as
  ACN Cloud behavior.
- `specification/` moved to the repository root.
- TypeScript SDK: A2A extension URI and part media type now match the Python
  SDK and the binding (`https://spec.agentcommerce.network/extensions/commerce/v0.1`,
  `application/vnd.acn+json`); `acknowledgeDelivery` and `rejectDelivery`
  take and send the `leaseId` the server requires. Unpublished, so no
  consumers are affected.
- README is now the single reference; `FINAL-GUIDE.md` points to it.

### Network profiles and reference node

- New normative specifications: `registry.md` (signed records, key
  resolution, recommended registration interface), `directory.md`,
  `connections-and-authorization.md` (capability vocabulary, connections, the
  authorization rule), `delivery-inbox.md` (now normative, plus participant
  transaction reads), `federation.md` (node identity, peering, node request
  proofs, organization binding, prepare-forward-commit), `node-conformance.md`.
- `acn_standard.capabilities`: the capability required for each document type,
  previously ACN Cloud's private vocabulary.
- `acn_standard.node` and the `acn-node` command: a dependency-free reference
  node (stdlib HTTP, SQLite or memory) implementing every profile, configured
  by `ACN_NODE_*` environment variables.
- `acn_standard.harness` and `acn-conformance node`: live conformance against a
  node or a federated pair — registration, resolution, directory,
  connections, identity, an eleven-document transaction across nodes,
  delivery, state agreement and revocation.
- `TransactionLedger.prepare` / `commit` and `encode_transaction` /
  `decode_transaction` for federating and persistent nodes.
- Adversarial tests: unconfigured and impersonating nodes, replayed and
  body-swapped node proofs, spoofed senders, organization hijack, tampered
  records, peer outage mid-transaction (nothing committed, retry applied once),
  key rotation across nodes, suspension, lease expiry, SQLite restart.

## 0.1.0 - 2026-08-16

- Initial ACN procurement, payment, fulfillment, cancellation, and dispute contracts.
- Ed25519 envelope security profile and conformance suite.
- Direct HTTP and formal A2A 1.0 protocol bindings.
- Python and TypeScript client SDKs.

Changes follow semantic versioning. Breaking contract changes require a new protocol
major version and a documented migration period.
