# Roadmap

[Docs home](README.md)

## Done

| | |
|---|---|
| ✅ | Document contract, signing profile, A2A binding, transaction engine, idempotent ledger, sequence conformance |
| ✅ | Registry and key resolution, directory, capabilities and connections, delivery inbox, reference node with SQLite |
| ✅ | Federation between independently operated nodes; live conformance harness across two nodes |
| ✅ | ACN Cloud serves the registry, directory, connections and federation profiles and passes the live conformance run paired with an independent node, in both orders |
| ✅ | Example buyer, supplier and logistics agents, tested across two federated nodes; a deployable public sandbox network |
| ✅ | OpenAPI 3.1 description of the node API, checked against the reference node's responses |
| ✅ | TypeScript validator, checked against the Python reference on the corpus and mutated envelopes |

## June 2027 – May 2028

| Quarter | Network and adoption | Protocol |
|---|---|---|
| **Q1** Jun–Aug 2027 | Review and harden the implementation; integration and end-to-end testing; public sandbox live; business-agent workflows validated with first Ghanaian pilot businesses through InceptionForce; ACN Cloud federation enabled in production | Third-party agents in a transaction — logistics, payment and inspection providers reporting directly instead of through a chained transaction |
| **Q2** Sep–Nov 2027 | Specification, interfaces, reference components and conformance tests published as a release; call for implementations; first public developer workshop; TypeScript SDK on npm, with its transaction engine | A minimal catalogue/offer document for product discovery; one RFQ to many suppliers; shared codes (product classification, units, Incoterms, tax lines) |
| **Q3** Dec 2027–Feb 2028 | At least one independent implementation passing the live conformance run paired with the reference node and with ACN Cloud; interoperability testing of supplier discovery, quotations, negotiation and authorization between them; interoperability report | Partial and instalment invoicing; parallel disputes; returns outside disputes; a mapping to UBL/Peppol e-invoicing |
| **Q4** Mar–May 2028 | Stable 1.0 for every profile two independent implementations pass; external security review; evaluation report; transparent contribution and maintenance processes with outside maintainers | Domain-verified organization identifiers; push revocation; node discovery; a mobile-money payment profile; an AfCFTA certificate-of-origin document |

## Before 1.0

- Two independent implementations passing every profile ([IMPLEMENTATIONS.md](IMPLEMENTATIONS.md)).
- An external security review of the signing, proof and federation code.
- Governance review and a transparent change process with outside maintainers.
