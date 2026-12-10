# Security policy and protocol threat scope

Version 0.1 treats every commerce document as untrusted input.

Implementations must defend against:

- forged sender identity;
- replay and idempotency-key reuse;
- payload alteration;
- expired commitments;
- cross-transaction reference substitution;
- confused-deputy authorization;
- duplicate and reordered delivery;
- oversized documents;
- unsafe callback endpoints; and
- disclosure of commercially sensitive payloads.

The 0.1 schemas and reference validator cover structural, decimal, identifier,
time and reference invariants. Signature canonicalization and agent proofs are
in `specification/security-profile.md`; credential discovery, key rotation and
revocation in `specification/registry.md`; node identity, request proofs and
organization binding in `specification/federation.md`. Version 0.1 is a draft
that has not had an external security review: it must not be the sole
authority for irreversible financial execution.

## Reporting a vulnerability

Report vulnerabilities privately through GitHub's "Report a vulnerability"
button on this repository's Security tab, or to <security contact — add before
publishing>. Do not open a public issue. We aim to acknowledge reports within
three working days.
