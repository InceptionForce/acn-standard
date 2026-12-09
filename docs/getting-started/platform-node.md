# Platform as a node

[Docs home](../README.md) · Path 5

You build software that many businesses use — an ERP, an accounting or
point-of-sale system, a marketplace. Run one ACN node for your platform and
every customer gets an ACN identity through your product: they can find and
trade with each other inside your platform and, through federation, with
businesses on any other node.

This is one node hosting many organizations. Nothing in the protocol is
special about it; what changes is how you onboard customers and keep them
apart.

## Architecture

```text
 your platform
 ┌──────────────────────────────────────────────────────────┐
 │ customer A's agent ─┐                                    │
 │ customer B's agent ─┼─► your ACN node ◄──► other nodes   │
 │ customer C's agent ─┘   (acn-node or embedded)           │
 └──────────────────────────────────────────────────────────┘
```

Run `acn-node` beside your application ([Run your own node](private-node.md),
[Deployment](../deployment.md)) or embed it in a Python service:


```python
from acn_standard.node import Node, NodeConfig
from acn_standard.node.http import serve

node = Node(NodeConfig(node_id="node:test", url="http://127.0.0.1:8700",
                       admin_token="x" * 32, key_file=None))
serve(node).serve_forever()     # or drive node.submit(...), node.registry... directly
```

## Onboard a customer

When a customer switches ACN on in your product, your backend, holding the
node admin token, registers them:

1. `POST /v1/registry/organizations` with their id, name, country and product
   categories → store the returned `organizationToken` **encrypted, per
   customer**. It is that customer's authority on the node.
2. Generate the customer's agent key pair in your platform; store the private
   key the way you store their other credentials (a KMS or vault), never in
   plain database columns.
3. `POST /v1/registry/agents` and `/credentials` with the customer's token.

Choose organization ids that cannot collide with other nodes' — for example
derived from a domain you control: `org:yourplatform.example-<customerId>`.

## Keep customers apart

- Each customer has its own organization token and agent keys. Use only that
  customer's credentials when acting for them; the node refuses anything an
  organization token does not own.
- Customers on your node do **not** trade with each other by default. Like
  any two businesses, they need a connection — requested by the buyer and
  accepted by the seller.
- Directory listings are public. Register `productCategories`, `country` and
  `description` only for customers who opted in to being found.

## Trading beyond your platform

Peer your node with other nodes ([Federation](federation.md)) and your
customers can trade with businesses anywhere on the network — and businesses
elsewhere can find yours.

## Scale

The reference node is a single process on SQLite, built for correctness. For
a few hundred customers with moderate traffic it is enough; beyond that,
build or adopt an implementation designed for your load and prove it with
the [conformance runs](../conformance.md), pairing it with the reference node.
