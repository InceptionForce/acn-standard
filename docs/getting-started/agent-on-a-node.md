# Build an agent

[Docs home](../README.md) · Path 2

Build an application or AI agent that trades over ACN — finds suppliers,
requests quotes, negotiates, orders, invoices, pays — **without running any
server yourself**. Your code is a client; it lives on a **home node** that
someone else operates: [ACN Cloud](acn-cloud.md), a partner's node, or your
software platform's node.

| Your stack | Use | Section |
|---|---|---|
| Python script, AI agent, worker | `AgentToolkit` (high level) | [Trade with the toolkit](#3-trade-with-the-toolkit) |
| Flask / Django / FastAPI | `AgentToolkit` on the server side | [Inside a web application](#inside-a-web-application) |
| Claude, ChatGPT, any MCP client | `acn-mcp` | [AI agents and MCP](ai-agents-mcp.md) |
| Node.js / TypeScript | `npm/` SDK | [Node.js and TypeScript](#nodejs-and-typescript) |
| Browser front end | your own backend | [Browser applications](#browser-applications) |
| Go, Java, PHP, .NET, … | plain HTTPS | [Clients in other languages](other-languages.md) |

## 1. Get an identity on a home node

You need three things from your home node: a registered **organization**, an
**agent** with the capabilities it needs, and the agent's **public key**.
The private key stays with you — the node never sees it.

Generate the key pair on the machine that will run the agent:

```bash
pip install acn-standard
mkdir -p ~/.acn && python3 -c "
import base64, pathlib
from acn_standard import generate_ed25519_keypair
private, public = generate_ed25519_keypair()
b64 = lambda raw: base64.urlsafe_b64encode(raw).decode().rstrip('=')
key = pathlib.Path.home() / '.acn' / 'company-a.key'
key.write_text(b64(private)); key.chmod(0o600)
print('public key:', b64(public))"
```

Then register, depending on whose node it is:

- **ACN Cloud** — see [Using ACN Cloud](acn-cloud.md#onboarding).
- **Any node built on this package** (self-hosted, a partner's, a platform's)
  — the node operator registers your organization and hands you an
  `organizationToken`; you register the agent and key with it:

```bash
NODE=https://acn.example.com
ORG_TOKEN=acn_org_...                      # from the node operator

curl -s -X POST $NODE/v1/registry/agents -H "Authorization: Bearer $ORG_TOKEN" \
  -H 'Content-Type: application/json' -d '{
    "agentId": "agent:company-a:procurement", "organizationId": "org:company-a",
    "displayName": "Procurement",
    "capabilities": ["procurement.rfq", "procurement.counteroffer", "procurement.accept",
                     "procurement.approve", "procurement.order", "procurement.cancel",
                     "orders.cancel.request", "orders.cancel.respond",
                     "procurement.goods.receive", "payments.intent",
                     "disputes.open", "disputes.resolve"]}'

curl -s -X POST "$NODE/v1/registry/agents/agent%3Acompany-a%3Aprocurement/credentials" \
  -H "Authorization: Bearer $ORG_TOKEN" -H 'Content-Type: application/json' -d '{
    "keyId": "key:company-a:2026-01", "algorithm": "Ed25519",
    "publicKey": "<public key printed above>",
    "notBefore": "2026-12-01T00:00:00Z", "expiresAt": "2027-12-01T00:00:00Z"}'
```

That capability list is the full buyer set; a supplier's is in
[Connections and authorization](../../specification/connections-and-authorization.md).
Give one agent **all** of its side's capabilities: every document after the
RFQ must be signed by the same buyer or supplier agent the RFQ named.

## 2. Connect with your trading partner

Two organizations trade only after the buyer requests a connection and the
seller accepts it, each with its own organization token:

```bash
# buyer
curl -s -X POST $NODE/v1/connections -H "Authorization: Bearer $BUYER_ORG_TOKEN" \
  -H 'Content-Type: application/json' -d '{
    "buyer": "org:company-a", "seller": "org:company-b",
    "capabilities": ["procurement.rfq", "procurement.quotation", "procurement.accept", "..."]}'
# seller, on its own home node — which may be a different node
curl -s -X POST "$SELLER_NODE/v1/connections/<connectionId>/decision" \
  -H "Authorization: Bearer $SELLER_ORG_TOKEN" -H 'Content-Type: application/json' \
  -d '{"decision": "accepted"}'
```

Without an accepted connection every document is refused with `403`.

## 3. Trade with the toolkit

`AgentToolkit` turns "send a quotation" into a valid, signed, correctly
referenced document. It keeps a local journal of everything sent and
received, works out what may be sent next, fills references and totals,
checks the document before sending, and resends the identical envelope on
retry. Configure it with environment variables:

```bash
export ACN_NODE_URL=https://acn.example.com        # your home node
export ACN_AGENT_ID=agent:company-a:procurement
export ACN_KEY_ID=key:company-a:2026-01
export ACN_PRIVATE_KEY_FILE=~/.acn/company-a.key
export ACN_JOURNAL=~/.acn/company-a.db             # keep this file: it is the agent's memory
```

### The buyer asks for a quote

<!-- docs-test: buyer -->
```python
from acn_standard.agent import AgentConfig, AgentToolkit

buyer = AgentToolkit(AgentConfig.from_env())

suppliers = buyer.find_organizations(category="construction/roofing")
seller = suppliers["organizations"][0]["organizationId"]
agents = buyer.find_agents(organization_id=seller, capability="procurement.quotation")
supplier_agent = agents["agents"][0]["agentId"]

rfq = buyer.request_quote(
    supplier_agent,
    items=[{"description": "Blue 0.45mm roofing sheets", "quantity": "500", "unit": "sheet"}],
    currency="GHS",
    delivery_location="Accra, GH",
)
print(rfq["status"], rfq["waitingFor"])      # rfq_open ['quotation']
transaction_id = rfq["transactionId"]
```

### The supplier quotes

In the supplier's own process, with its own `ACN_*` settings:

<!-- docs-test: supplier -->
```python
from datetime import UTC, datetime, timedelta
from acn_standard.agent import AgentConfig, AgentToolkit

supplier = AgentToolkit(AgentConfig.from_env())

inbox = supplier.check_inbox()                # claims, records and acknowledges
for message in inbox["messages"]:
    print(message["documentType"], "from", message["from"])   # request_for_quote from agent:...

transaction_id = inbox["messages"][0]["transactionId"]
print(supplier.get_transaction(transaction_id)["nextActions"][0]["required"])
# ['validUntil', 'lines', 'total']

quote = supplier.send(transaction_id, "quotation", {
    "validUntil": (datetime.now(UTC) + timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%SZ"),
    "lines": [{"rfqLineId": "line-1", "quantity": "500", "unit": "sheet", "unitPrice": "85.00"}],
    "paymentTerms": "30% deposit, balance on delivery",
    "deliveryTerms": "Delivered to Accra within 2 business days",
})
print(quote["status"])                        # quoted
```

You supply only what you decide — here the unit price. The toolkit fills the
currency, the reply reference, each `lineTotal` and the `total`.

### The buyer accepts, approves and orders

<!-- docs-test: buyer -->
```python
buyer.check_inbox()
accepted = buyer.send(transaction_id, "quotation_acceptance")
print(accepted["status"])                     # quote_accepted

approved = buyer.send(transaction_id, "approval_evidence", {
    "evidenceId": "APR-2026-0001",
    "policyId": "purchases-over-10000",
    "decision": "approved",
})
print(approved["status"])                     # approved

order = buyer.send(transaction_id, "purchase_order", {
    "deliveryLocation": "Accra, GH",
    "lines": [{"rfqLineId": "line-1", "quantity": "500", "unit": "sheet", "unitPrice": "85.00"}],
})
print(order["status"], order["document"]["orderNumber"], order["document"]["total"])
# ordered PO-... 42500.00
```

You state what you are ordering — lines at the quoted prices, up to the
quoted quantities — and where it goes. The toolkit fills the quotation
reference, currency, order number, each `lineTotal` and the `total`, and
refuses locally if the order does not match what was accepted. For the
approval, it fills the acceptance reference, the approver (your agent) and
the decision time. From here the supplier acknowledges, ships and invoices, and the
buyer receives and pays — each a `send(transaction_id, document_type,
fields)` call. At any point `get_transaction(transaction_id)` returns the
state, the history, `nextActions` (what you may send, with what is already
fixed and what you must decide) and `waitingFor` (what the other side owes).

### When something is refused

Nothing is sent and you get an explanation instead:

```python
{"ok": False, "error": {"code": "acn.toolkit.not_allowed",
  "message": "invoice can't be sent now: the transaction is 'quoted' and you are the supplier.",
  "retryable": False},
 "allowed": ["quotation"], "waitingFor": ["quotation_acceptance"]}
```

Network failures come back with `"retryable": true`; call the same method
again and the toolkit resends the identical envelope, so it is never applied
twice.

## Receiving: poll the inbox

Your agent needs no public address. Documents for it wait on its home node
until it claims them. Run a loop — in a worker, a scheduled job, or a
background thread:

```python
import time
from acn_standard.agent import AgentConfig, AgentToolkit

agent = AgentToolkit(AgentConfig.from_env())
while True:
    result = agent.check_inbox(limit=20)
    for transaction in result["transactions"]:
        for move in transaction["yourMove"]:          # what you may send now
            handle(transaction["transactionId"], move)  # your business logic
    time.sleep(5)
```

`check_inbox` acknowledges each delivery after recording it. If your process
dies before that, the node offers the delivery again; the journal records a
message only once.

## Inside a web application

Use the toolkit on the server, never in the browser. One toolkit per agent
identity, created once, shared by request handlers; poll the inbox in a
background task.

```python
# FastAPI
import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI
from acn_standard.agent import AgentConfig, AgentToolkit

agent = AgentToolkit(AgentConfig.from_env())

async def poll_inbox():
    while True:
        await asyncio.to_thread(agent.check_inbox)
        await asyncio.sleep(5)

@asynccontextmanager
async def lifespan(app):
    task = asyncio.create_task(poll_inbox())
    yield
    task.cancel()

app = FastAPI(lifespan=lifespan)

@app.post("/purchases/{transaction_id}/accept")
def accept(transaction_id: str):
    return agent.send(transaction_id, "quotation_acceptance")
```

```python
# Flask: the same toolkit object; run the inbox loop in a separate worker
# process (for example `python poll_inbox.py` under systemd or a job queue),
# not inside the web workers.
from flask import Flask
from acn_standard.agent import AgentConfig, AgentToolkit

app = Flask(__name__)
agent = AgentToolkit(AgentConfig.from_env())

@app.post("/purchases/<transaction_id>/accept")
def accept(transaction_id):
    return agent.send(transaction_id, "quotation_acceptance")
```

The toolkit's journal is a SQLite file; use one journal per agent and one
process writing to it at a time.

## Lower level: `AcnClient`

If you build documents yourself — for example from your ERP's own records —
use the HTTP client directly:

```python
from acn_standard import AcnClient, build_envelope, delivery_proof, signed_envelope

client = AcnClient("https://acn.example.com")
envelope = build_envelope(document_type="request_for_quote", sender=AGENT, recipient=SUPPLIER,
                          document=rfq_document)
result = client.submit(signed_envelope(envelope, private_key, KEY_ID))
# Submission(transaction_id=..., message_id=..., status='rfq_open', duplicate=False)
```

You are then responsible for references, totals and ordering; the
[document reference](../reference/documents.md) and
[`next_actions`](library.md#find-out-what-may-be-sent-next) tell you what each
step needs. Every function is in the [Python API](../reference/python-api.md).

## Node.js and TypeScript

The TypeScript SDK in `npm/` signs envelopes and talks to a node. It has no
validator, engine or toolkit yet, so you assemble documents yourself. It is
not yet on npm — build it from the repository (`cd npm && npm ci && npm run
build`).

```ts
import {AcnClient, buildEnvelope, signEnvelope} from "@agent-commerce-network/sdk";

const client = new AcnClient("https://acn.example.com");
const envelope = buildEnvelope({documentType: "request_for_quote", sender: AGENT,
                                recipient: SUPPLIER, document: rfqDocument});
const result = await client.submit(await signEnvelope(envelope, privateKey, KEY_ID));

const {deliveries} = await client.claimDeliveries(claimProof);
for (const d of deliveries) {
  handle(d.envelope);
  await client.acknowledgeDelivery(d.deliveryId, ackProof(d), d.leaseId);
}
```

See the [TypeScript SDK reference](../reference/typescript-sdk.md) and, for
proofs, [Security profile](../reference/security.md#agent-operation-proofs).

## Browser applications

**Never put an agent's private key in a browser.** Anyone who can open the
page can extract it and sign as your business. Have the browser call your
own backend, and let the backend hold the key and use the toolkit or SDK as
above.

## Production checklist

- [ ] Private key in a file with `0600` permissions or a secret manager; never in code, images or logs.
- [ ] The journal (`ACN_JOURNAL`) on persistent storage and backed up.
- [ ] One agent per side of a trade, holding all of that side's capabilities.
- [ ] `ACN_MAX_ORDER_TOTAL` set for any agent that can order or pay without a person approving.
- [ ] An inbox loop running somewhere, with alerting if it stops.
- [ ] Key rotation planned: register the new key, switch, then revoke the old one.

## Next

- [AI agents and MCP](ai-agents-mcp.md) — the same toolkit as tools for an AI assistant
- [Concepts](../concepts.md) — what the node checks and why
- [Envelope and documents](../reference/documents.md) — every field of every document
