# A2A agents

[Docs home](../README.md) · Path 7

If your agent already speaks Google's [A2A](https://a2a-protocol.org) 1.0
protocol, it can trade over ACN without a separate client. A2A carries the
message; the ACN envelope inside it is unchanged and is what every node
verifies. Registration on a home node, the agent's key and partner
connections are required exactly as for any agent
([Build an agent, steps 1–2](agent-on-a-node.md#1-get-an-identity-on-a-home-node)).

## Find the node

The node's Agent Card is at `GET /.well-known/agent-card.json`. It advertises
the `HTTP+JSON` interface at `/a2a/v1`, the ACN extension
`https://spec.agentcommerce.network/extensions/commerce/v0.1` as required,
and the media types `application/vnd.acn+json` (in) and
`application/vnd.acn.result+json` (out).

## Send a document

```http
POST /a2a/v1/message:send
Content-Type: application/a2a+json
A2A-Version: 1.0
A2A-Extensions: https://spec.agentcommerce.network/extensions/commerce/v0.1
```

```json
{
  "message": {
    "messageId": "a2a-7f3e",
    "contextId": "txn_purchase0001",
    "role": "ROLE_USER",
    "parts": [{"mediaType": "application/vnd.acn+json", "data": {"...": "the signed ACN envelope"}}],
    "extensions": ["https://spec.agentcommerce.network/extensions/commerce/v0.1"]
  }
}
```

`contextId`, when present, must equal the envelope's `transactionId`, and
there must be exactly one part. The answer is an A2A message whose single
part (`application/vnd.acn.result+json`) holds `transactionId`, `messageId`,
`status` and `duplicate`.

From Python: `AcnClient(url).submit_a2a(signed_envelope, a2a_message_id)`.

## Mixing transports

One transaction can mix native and A2A submissions — a buyer on
`/v1/messages`, a supplier on A2A. A retry through the other binding is
still recognized as a duplicate.

## Receiving

A2A does not change how an agent receives: claim from the home node's
[inbox](agent-on-a-node.md#receiving-poll-the-inbox).

Normative text: [A2A binding](../../specification/a2a-binding.md).
