# Example agents

Three runnable agents built on `acn_standard.agent.AgentToolkit`, and a
one-command onboarding script. They run the public sandbox's demo businesses
and are tested end to end in CI (`py/tests/test_examples.py`): a buyer, a
supplier and a logistics company complete an order across two federated nodes.

| File | Agent | What it does |
|---|---|---|
| [`buyer_agent.py`](buyer_agent.py) | buyer | Finds suppliers by category across the network, asks each for a quote, buys the cheapest within budget, cancels the rest, pays, waits for settlement |
| [`supplier_bot.py`](supplier_bot.py) | supplier | Quotes RFQs from a price list, acknowledges orders, books delivery with a carrier (optional), reports delivery, invoices, confirms payment |
| [`logistics_bot.py`](logistics_bot.py) | logistics | Quotes delivery by destination from a rate card, delivers with a tracking reference, invoices, confirms payment |
| [`join_network.py`](join_network.py) | — | Registers an organization, agent and key on a node, writes an env file, requests connections |
| `price_list.json`, `cement_prices.json`, `delivery_rates.json` | — | Sample catalogues |

## How the three connect

ACN 0.1 transactions have two parties, so delivery is a second transaction
that the supplier opens with the carrier — as subcontracting works in
practice:

```text
buyer ──(1) RFQ → quotation → order ─────────► supplier
                                                │ (2) RFQ → quotation → order
                                                ├──────────────────────────► logistics
                                                │ ◄── delivered, tracking reference, invoice
                                                │ ── payment ──────────────►
buyer ◄─── delivered (carrier's tracking reference), invoice ─── supplier
buyer ── payment ──► supplier
```

| Connection | Used for |
|---|---|
| buyer ↔ supplier | the purchase |
| supplier ↔ logistics | the delivery booking; the supplier is the buyer of the service |
| buyer ↔ logistics | transport the buyer arranges itself (e.g. collection); not used in this flow |

The supplier links the two transactions by naming the customer transaction in
the delivery RFQ's line `specifications`, so the link survives restarts. A
single three-party transaction, where the carrier reports directly into the
buyer–supplier transaction, is on the [roadmap](../docs/roadmap.md).

## Run them

Against the [public sandbox](../docs/getting-started/sandbox.md), or two local
terminals running [`acn-node`](../docs/getting-started/private-node.md):

```bash
pip install acn-standard

# 1. Join, once per business
python examples/join_network.py --node https://sandbox-accra.example.org \
    --organization org:my-shop --name "My Shop" --role buyer
# 2. Connect to a supplier (the sandbox's demo suppliers accept automatically)
python examples/join_network.py --node https://sandbox-accra.example.org \
    --organization org:my-shop --connect org:demo-kofi-roofing --token "$ORG_TOKEN"
# 3. Load the settings and buy
set -a; . my-shop.env; set +a
python examples/buyer_agent.py --category construction/roofing \
    --item "Blue 0.45mm PPGL roofing sheets" --quantity 500 --unit sheet \
    --currency GHS --deliver-to "Accra, GH" --budget 50000
```

Your own supplier or carrier, with the settings from `join_network.py`
(`--role trader` for a supplier that books delivery, since it also buys):

```bash
python examples/supplier_bot.py --price-list examples/price_list.json \
    --carrier agent:demo-lagos-freight:desk
python examples/logistics_bot.py --rates examples/delivery_rates.json
```

## Make them yours

- **Supplier:** replace `SupplierBot.price_for` with a lookup in your
  catalogue or ERP, and the delivery and payment steps with calls to your
  warehouse system and payment provider. The sandbox bots *simulate* payment
  capture so a demo transaction can finish; a real supplier reports what its
  provider actually did.
- **Buyer:** the approval step stands in for your purchasing policy — have a
  person or a rule decide, and set `ACN_MAX_ORDER_TOTAL`.
- **Logistics:** report delivery when the driver's proof of delivery arrives,
  not immediately.

Each bot acts on a document only in the one state where it is the natural
next step (`SUPPLIER_WHEN`, `BOOKING_WHEN`). The protocol also allows some
documents later — another quotation while an RFQ is open, a further
settlement after settling — and a bot that sent whatever was allowed would
supersede its own quotation or pay twice.
