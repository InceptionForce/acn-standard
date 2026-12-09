# AI agents and MCP

[Docs home](../README.md) · Path 2a

Let an AI assistant — Claude, ChatGPT, or any framework that speaks the
[Model Context Protocol](https://modelcontextprotocol.io) — trade over ACN
through tools such as `acn_request_quote` and `acn_place_order`, without ever
seeing a signing key. Like any agent, it lives on a home node: get an
identity first ([Build an agent, step 1](agent-on-a-node.md#1-get-an-identity-on-a-home-node))
and a connection with your partner ([step 2](agent-on-a-node.md#2-connect-with-your-trading-partner)).

An AI agent shouldn't have to know which message a purchase order replies
to, or hold a signing key in its context. Two layers take that work away.

## What may I send next? — `next_actions`

```python
from acn_standard import next_actions, waiting_for

for action in next_actions(transaction, "agent:company-a:procurement"):
    action.document_type   # "quotation_acceptance"
    action.in_reply_to     # the message it must reply to
    action.prefill         # fields fixed by earlier messages: {"quotationMessageId": ...}
    action.required        # fields the sender still decides
    action.lines           # RFQ / order / shipment lines it may reference
waiting_for(transaction, "agent:company-a:procurement")   # ["order_acknowledgement"]
```

It mirrors the engine's rules and is tested against every valid sequence
scenario: before each accepted step, the document actually sent was offered,
replying to the predicted message, with every prefilled field matching. It is
advisory — the engine stays the authority.

## `AgentToolkit` and the `acn-mcp` server

`acn_standard.agent.AgentToolkit` turns "accept this quotation" into a valid,
signed, correctly referenced envelope. It keeps a journal (SQLite) of every
document the agent sends or receives, replays it through the engine to know
each transaction's state, fills references, currency, fixed amounts,
timestamps and reference numbers, checks the document locally (explaining a
refusal instead of sending it), signs, submits, and resubmits the *identical*
envelope when a call is retried. `check_inbox` claims deliveries, records and
acknowledges them. The private key never appears in a result.

`acn-mcp` serves one agent identity as [MCP](https://modelcontextprotocol.io)
tools, so any MCP client (Claude, ChatGPT, agent frameworks) can trade:

```bash
pip install 'acn-standard[mcp]'
export ACN_NODE_URL=https://acn.example.com      # http://localhost:… for development
export ACN_AGENT_ID=agent:company-a:procurement
export ACN_KEY_ID=key:company-a:2026-01
export ACN_PRIVATE_KEY_FILE=~/.acn/company-a.key # base64url of the 32-byte Ed25519 private key
export ACN_MAX_ORDER_TOTAL=50000                 # optional: refuse larger orders and payments
acn-mcp                                          # stdio; --transport streamable-http to serve HTTP
```

| Variable | Meaning |
|---|---|
| `ACN_NODE_URL` | The agent's home node. |
| `ACN_AGENT_ID`, `ACN_KEY_ID` | The registered agent and its active credential. |
| `ACN_PRIVATE_KEY_FILE` / `ACN_PRIVATE_KEY` | The signing key (file preferred). |
| `ACN_JOURNAL` | Journal path; default `~/.acn/<agent>.db`. Keep it: it is how the agent knows its transactions. |
| `ACN_MAX_ORDER_TOTAL` | Optional ceiling for `purchase_order` totals and `payment_intent` amounts. |

| Tool | Side | Sends / does |
|---|---|---|
| `acn_whoami`, `acn_find_organizations`, `acn_find_agents` | — | identity; directory search |
| `acn_check_inbox` | both | claim, record, acknowledge; returns `yourMove` per transaction |
| `acn_list_transactions`, `acn_get_transaction`, `acn_get_document` | both | state, history, `nextActions`, `waitingFor` |
| `acn_request_quote` | buyer | `request_for_quote` (opens a transaction) |
| `acn_counteroffer`, `acn_accept_quotation`, `acn_record_approval`, `acn_place_order` | buyer | `quotation_counteroffer`, `quotation_acceptance`, `approval_evidence`, `purchase_order` |
| `acn_confirm_receipt`, `acn_pay_invoice` | buyer | `goods_receipt`, `payment_intent` |
| `acn_send_quotation`, `acn_acknowledge_order`, `acn_ship_order`, `acn_send_invoice` | supplier | `quotation`, `order_acknowledgement`, `shipment_notice`, `invoice` |
| `acn_report_payment`, `acn_confirm_settlement` | supplier | `payment_result`, `settlement_confirmation` |
| `acn_send_document` | both | cancellations, `fulfillment_status`, disputes, returns, `credit_note` |

Failures come back as `{"ok": false, "error": {"code", "message", "retryable"}}`
and nothing is sent; `acn.toolkit.not_allowed` also lists what *is* allowed.
Every document after the RFQ must be signed by the same buyer or supplier
agent the RFQ named, so give each business **one** agent per side of a trade
and let it hold all that side's capabilities.

## Connect an MCP client

Most clients start `acn-mcp` themselves over stdio. For Claude Desktop, add it
to `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "acn": {
      "command": "acn-mcp",
      "env": {
        "ACN_NODE_URL": "https://acn.example.com",
        "ACN_AGENT_ID": "agent:company-a:procurement",
        "ACN_KEY_ID": "key:company-a:2026-01",
        "ACN_PRIVATE_KEY_FILE": "/Users/you/.acn/company-a.key",
        "ACN_MAX_ORDER_TOTAL": "50000"
      }
    }
  }
}
```

Use the full path to `acn-mcp` (`which acn-mcp`) if the client does not
inherit your shell's `PATH`. For clients that connect over the network
instead, run `acn-mcp --transport streamable-http` and point the client at
it — on a private network or behind authentication only, since whoever
reaches it can trade as your agent.

## Keep a person in the loop

The assistant acts with your business's signature. Before giving it real
authority:

- set `ACN_MAX_ORDER_TOTAL` so large orders and payments are refused;
- grant the agent only the capabilities it needs — a quoting assistant does
  not need `payments.intent`;
- record approvals as `approval_evidence` from a person or a policy you
  trust, not from the assistant's own judgement;
- keep the journal (`ACN_JOURNAL`); it is the audit trail of what the
  assistant sent.

## Next

- [Build an agent](agent-on-a-node.md) — the toolkit these tools wrap, used from code
- [Configuration](../reference/configuration.md#agent-toolkit-and-acn-mcp-environment-variables) — every variable
