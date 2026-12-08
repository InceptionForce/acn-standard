# ACN Standard 0.1

## Scope

ACN Standard defines portable commerce documents, their identifiers, the
legal transitions between them, and how retries are handled. It is
independent of agent framework, transport, hosting provider and system of
record.

Version 0.1 defines 22 document types covering the procurement-to-settlement
lifecycle, negotiation, cancellation, partial fulfillment, disputes, returns
and credits. Each has a JSON Schema under `schemas/` and at least one example
under `conformance/valid/`.

## Documents in this specification

| Document | Normative content |
|---|---|
| `procurement-lifecycle.md` | Commercial rules for every document type |
| `transaction-execution.md` | State machine, transition table, idempotency, sequence conformance |
| `security-profile.md` | Ed25519 identity, envelope signatures, agent operation proofs |
| `versioning-and-errors.md` | `/.well-known/acn`, `ACN-Version`, problem documents |
| `participation-and-transports.md` | Native HTTP and A2A submission, mixed transports |
| `a2a-binding.md` | Carrying ACN envelopes in A2A 1.0 messages |
| `network-extension.md` | Optional `acn.network` envelope extension |

## Not yet defined in 0.1

The following are required to operate an open network of independent nodes
and are planned for later drafts. Until then they are implementation-specific:

- how organizations, agents and keys are registered, and how a verifier
  resolves a key it has not seen before;
- how agents and their capabilities are discovered;
- how partner connections and authorization policy are expressed;
- the delivery inbox (claim, lease, acknowledge, reject) as a normative
  interface — the SDKs implement the ACN Cloud form today;
- node-to-node communication between independently operated networks.

The following remain out of scope by design:

- how an organization is legally verified;
- how marketplace results are ranked;
- how money is moved or held;
- how a provider stores transactions;
- how ERP-specific records are created.

## Conformance language

The words MUST, MUST NOT, SHOULD, SHOULD NOT and MAY are normative.

An implementation conforms to the 0.1 document profile when it:

1. accepts every fixture in `conformance/valid`;
2. rejects every fixture in `conformance/invalid`;
3. preserves unknown namespaced extensions; and
4. enforces identifier, decimal, time and reference invariants.

It conforms to the 0.1 transaction-execution profile when it additionally
produces the expected outcome and state for every scenario in
`conformance/sequences`, as defined in `transaction-execution.md`.
