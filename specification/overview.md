# ACN 0.1 specification

## Scope

The ACN protocol defines portable commerce documents, their identifiers, the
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
| `registry.md` | Organization, agent and credential records; signed records; key resolution; registration |
| `directory.md` | Finding agents and organizations, locally and across a federation |
| `connections-and-authorization.md` | Capability vocabulary, partner connections, the authorization rule |
| `delivery-inbox.md` | Claim, lease, acknowledge, reject; reading a transaction |
| `federation.md` | Node identity, peering, node request proofs, cross-node messages and connections |
| `node-conformance.md` | The live conformance run for a node or a federated pair |
| `versioning-and-errors.md` | `/.well-known/acn`, `ACN-Version`, problem documents |
| `participation-and-transports.md` | Native HTTP and A2A submission, mixed transports |
| `a2a-binding.md` | Carrying ACN envelopes in A2A 1.0 messages |
| `network-extension.md` | Optional `acn.network` envelope extension |

## Profiles

| Profile | Defined in | What an implementation provides |
|---|---|---|
| `document` | this document | Validates every document type |
| `transaction-execution` | `transaction-execution.md` | The state machine and idempotent submission |
| `registry` | `registry.md` | Signed records and resolution for participants homed on it |
| `directory` | `directory.md` | Agent and organization search |
| `connections` | `connections-and-authorization.md` | Partner connections and the authorization rule |
| `inbox` | `delivery-inbox.md` | Pull delivery to agents homed on it |
| `federation` | `federation.md` | Exchanging participants, connections and messages with peer nodes |

A node lists the profiles it implements in `/.well-known/acn`. A pure agent
or SDK needs only `document` and the security profile.

## Out of scope by design

- how an organization is legally verified (records state only which node
  vouches for it);
- how directory or marketplace results are ranked;
- how money is moved or held;
- how a node stores data;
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

A node conforms to the registry, directory, connections, inbox and
federation profiles when it passes the live run in `node-conformance.md`.
