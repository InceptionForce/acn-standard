# Who Open ACN is for

[Docs home](README.md) · Use cases

Open ACN connects businesses that buy and sell to each other, and the
software and AI agents that act for them, across platforms and borders. The
first users are manufacturers, suppliers, wholesalers, distributors and
retailers in African markets. Next to them are independent
developers and software platforms that build agent-enabled commercial
systems.

Each scenario below shows what a business or developer does, which parts of
the protocol carry it, and whether it works today.

## A manufacturer sources raw materials across borders

A paint manufacturer in Kumasi needs titanium dioxide and resin. Its
existing suppliers are the ones it already knows, all in Ghana.

1. Its procurement agent searches the network directory for organizations
   that sell the right product category. The search spans every federated
   node, not only the manufacturer's own.
2. It requests a trading connection with the suppliers it wants to deal
   with, for example one in Ghana and one in Côte d'Ivoire. Each supplier
   accepts on its own node.
3. It sends each of them a request for quote and compares the quotations.
   It negotiates with counteroffers, accepts one, records its internal
   approval, and places the order.
4. Delivery, goods receipt, invoice, payment and settlement follow in the
   same transaction. Both nodes hold the same signed record of it.

| Step | Protocol | Today |
|---|---|---|
| Find suppliers by product category | [Directory](../specification/directory.md), `scope=network` | ✅ |
| Agree to trade | [Connections](../specification/connections-and-authorization.md) | ✅ |
| RFQ, quotation, counteroffer, acceptance, approval, order | [Procurement lifecycle](../specification/procurement-lifecycle.md) | ✅ |
| Fulfilment through settlement, disputes, returns | [Transaction execution](../specification/transaction-execution.md) | ✅ |
| Across two nodes | [Federation](../specification/federation.md) | ✅ |
| Search a supplier's product catalogue | — | planned ([roadmap](roadmap.md)) |
| Shared product, unit and Incoterms codes; certificates of origin for AfCFTA | — | planned |

## A wholesaler or retailer finds suppliers beyond its network

A building-materials retailer in Accra lets an AI assistant handle routine
restocking. The assistant asks every roofing supplier on the network for a
quote, buys the cheapest offer within the owner's budget, cancels the
other requests, and pays when the goods arrive.

This is the [example buyer agent](../examples/buyer_agent.py), tested end to
end in CI. With the MCP server, an assistant such as Claude or ChatGPT does
the same through tool calls ([AI agents and MCP](getting-started/ai-agents-mcp.md)).
The agent can only trade with suppliers its business has connected to, and
approvals are checked by the protocol, not left to the model.

| Step | Today |
|---|---|
| Ask several suppliers, compare, buy within budget | ✅ one RFQ per supplier |
| One RFQ broadcast to many suppliers | planned |
| Mobile-money payment profile | planned |

## A supplier receives enquiries from new markets

A roofing-sheet supplier in Tema lists its product categories in the
directory. Buyers on any node can find it and ask to connect, and their RFQs
arrive in its inbox. Its agent, or an integration built into its ERP, quotes
from a price list. When it books a carrier, that is a second transaction with a
logistics company, which may be on another node.

See the [example supplier](../examples/supplier_bot.py) and
[logistics](../examples/logistics_bot.py) agents. Together with the buyer they
complete a three-party order across two federated nodes.

## A software platform gives every customer a presence

An ERP, point-of-sale or marketplace vendor runs a node inside its product,
so each customer becomes an organization on the network without new
software ([Platform as a node](getting-started/platform-node.md)). The
vendor's customers can then trade with businesses on any other platform. The
vendor needs no permission from InceptionForce or any other operator, only
conformance to the public specification.

## An independent developer builds a compatible system

A developer writes a node or client in another language from the
specification. They prove it interoperates by passing the same conformance
fixtures, sequence scenarios and live cross-node run that the reference
implementation and ACN Cloud pass
([Build an implementation](implementers.md)). Two independent
implementations passing a profile are what make it stable.

## What Open ACN does not decide

Each node chooses how it verifies that a business is real, how it ranks
search results, how money moves and how it stores data. Open ACN fixes what
must be shared for two independent systems to trade, and leaves the rest
to the businesses and operators that run them.
