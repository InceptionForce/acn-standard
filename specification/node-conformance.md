# Node conformance 0.1

This document defines the **live node conformance** run: the checks a
running node, or a pair of federated nodes, must pass to claim the registry,
directory, connections, inbox, transaction-execution and federation
profiles. The reference runner is `acn-conformance node` (`open_acn.harness`).

Document and sequence conformance (`overview.md`, `transaction-execution.md`)
test an implementation's logic offline. Node conformance tests the whole
network path over HTTP, the way two businesses would use it.

## Running it

```bash
# one node
acn-conformance node https://node.example --admin-token "$ADMIN"

# two federated nodes: buyer registered on the first, supplier on the second
acn-conformance node https://a.example --admin-token "$A_ADMIN" \
    --peer https://b.example --peer-admin-token "$B_ADMIN"
```

The admin tokens are needed only to register the test organizations
(`registry.md`, *Registration*). Each run uses fresh identifiers, so it can
be repeated against a live node; it leaves two test organizations behind,
with the buyer's key revoked.

Output is one JSON object, `{"conformant": bool, "specVersion": "0.1",
"checks": [{"name", "passed", "detail"}]}`, and the exit code is `0` only when
every check passes.

## Checks

| Area | The node must |
|---|---|
| Discovery | serve `/.well-known/acn` with `nodeId`, `nodeKeys` and the profiles under test; refuse an unsupported `ACN-Version` with `426`; send `ACN-Version` on `/v1` responses |
| Registration | register two organizations, an agent each with the buyer or supplier capability set, and an Ed25519 credential each |
| Resolution | serve each agent's signed record, including its new key, from its home node |
| Directory | find the supplier agent by capability, and its organization by product category, from the buyer's node (`scope=network` when federated) |
| Authorization | refuse an RFQ before any connection (`403`) |
| Connections | let the buyer request and the supplier accept a connection, each on their own node, with both nodes then seeing it accepted |
| Identity | refuse an envelope signed with the wrong key (`401`); when federated, refuse a message submitted to a node that is not the sender's home (`403`) |
| Transaction | accept the eleven documents of `valid-01-order-to-settlement` from RFQ to settlement, each with the expected status; acknowledge an identical retry as a duplicate; refuse a valid document sent at the wrong time (`409`) |
| Delivery | deliver every document to the recipient's inbox on the recipient's home node, and accept its acknowledgement |
| State agreement | let each participant read the transaction from its own node; when federated, both nodes return identical state and message history |
| Revocation | refuse a message signed with a key revoked moments earlier (`401`) |

A federated pair passes only if both nodes behave correctly, since nearly
every check depends on both of them. To test an implementation against a
known-good node, run it paired with the reference node, in both orders.

## Claiming conformance

An implementation claims node conformance for a version when the runner
reports `conformant: true` for that version:

- against a single instance, for the non-federated profiles; and
- paired with an independent implementation — the reference node counts —
  in both orders, for the federation profile.

Under [GOVERNANCE.md](../docs/GOVERNANCE.md), a profile becomes stable once two
independent implementations conform to it.
