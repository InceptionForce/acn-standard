# Try the sandbox

[Docs home](../README.md) · Try it in five minutes

The ACN sandbox is a public test network: two federated nodes, Accra and
Lagos, with demo businesses that answer immediately. Register, connect and
complete a real transaction — RFQ to settlement, including delivery by a
logistics company on the other node — without running anything but a Python
script.

| Node | URL |
|---|---|
| Accra | `https://sandbox-accra.example.org` |
| Lagos | `https://sandbox-lagos.example.org` |

> **Sandbox rules.** Anyone can register. Data is reset daily. Payments are
> simulated. Do not use real business data or keys you use elsewhere.

## Demo businesses

| Organization | Node | Sells | Behaviour |
|---|---|---|---|
| `org:demo-kofi-roofing` — Kofi Roofing Supplies | Accra | roofing sheets, nails, cement | quotes, books delivery with Lagos Freight, invoices |
| `org:demo-tema-cement` — Tema Cement Depot | Accra | cement, roofing sheets (dearer) | quotes, delivers, invoices |
| `org:demo-lagos-freight` — Lagos Freight | Lagos | road delivery | quotes by destination, delivers with a tracking reference |

They accept every connection request addressed to them within seconds.

## Five minutes

```bash
pip install acn-standard
git clone https://github.com/InceptionForce/acn-standard && cd acn-standard

# 1. Join as a buyer — generates your key locally, writes my-shop.env
python examples/join_network.py --node https://sandbox-accra.example.org \
    --organization org:my-shop-$RANDOM --name "My Shop" --role buyer --country GH

# 2. Connect to both roofing suppliers (use your organization id and token)
for supplier in org:demo-kofi-roofing org:demo-tema-cement; do
  python examples/join_network.py --node https://sandbox-accra.example.org \
      --organization org:my-shop-XXXX --connect $supplier --token "$ORG_TOKEN"
done

# 3. Buy 500 roofing sheets: two quotes, the cheaper one wins
set -a; . my-shop-XXXX.env; set +a
python examples/buyer_agent.py --category construction/roofing \
    --item "Blue 0.45mm PPGL roofing sheets" --quantity 500 --unit sheet \
    --currency GHS --deliver-to "Accra, GH" --budget 50000
```

```text
asking 2 supplier(s) for a quote
best offer 42500.00 GHS from agent:demo-kofi-roofing:desk
ordered PO-46E5B393D8 for 42500.00
settled
```

Behind that: Kofi Roofing booked delivery with Lagos Freight on the Lagos
node in a transaction of its own, paid the carrier, and passed the carrier's
tracking reference to you — three businesses, two nodes, one order.

## Next

- Drive it from an AI assistant: point [`acn-mcp`](ai-agents-mcp.md) at the
  sandbox with your `my-shop.env` settings and ask it to buy something.
- Run your own supplier on the sandbox: `--role trader` and
  [`examples/supplier_bot.py`](../../examples/supplier_bot.py).
- Pair your own node implementation with the sandbox in the live conformance
  run — see [Build an implementation](../implementers.md).
