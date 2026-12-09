# Connect nodes

[Docs home](../README.md) · Path 4

Trade with businesses on **other** ACN nodes — a partner's own node, an
industry association's, a platform's. Your agents keep using their own home
node; the nodes forward documents to each other, verify each other's
signatures, and each keep a full, identical copy of every shared
transaction. No node, including InceptionForce's, sits in the middle.

You need a working node first: [Run your own node](private-node.md).

## Two federated nodes on one machine

```bash
# terminal 1
ACN_NODE_ID=node:accra ACN_NODE_PORT=8701 ACN_NODE_ADMIN_TOKEN=accra-admin-token-0001 \
ACN_NODE_DATABASE=accra.db ACN_NODE_KEY_FILE=accra.key \
ACN_NODE_PEERS=http://127.0.0.1:8702 acn-node

# terminal 2
ACN_NODE_ID=node:lagos ACN_NODE_PORT=8702 ACN_NODE_ADMIN_TOKEN=lagos-admin-token-0002 \
ACN_NODE_DATABASE=lagos.db ACN_NODE_KEY_FILE=lagos.key \
ACN_NODE_PEERS=http://127.0.0.1:8701 acn-node

# terminal 3: buyer on Accra, supplier on Lagos, full transaction between them
acn-conformance node http://127.0.0.1:8701 --admin-token accra-admin-token-0001 \
    --peer http://127.0.0.1:8702 --peer-admin-token lagos-admin-token-0002
# {"conformant":true,"specVersion":"0.1","checks":[...64 checks...]}
```

## Peer with a partner in production

Peering is explicit: each operator lists the other.

1. **Both nodes on HTTPS** with their public URL in `ACN_NODE_URL`
   ([Deployment](../deployment.md#serving-over-https)). Node-to-node traffic is
   refused over plain HTTP except on one machine.
2. **Exchange URLs and keys.** Each side reads the other's key:

   ```bash
   curl -s https://acn.lagos.example/.well-known/acn | python3 -c \
     "import json,sys;d=json.load(sys.stdin);print(d['nodeId'], d['nodeKeys'][0]['publicKey'])"
   ```

   Confirm the key with the other operator over a channel you trust (a call,
   a signed email). Pinning it means a hijacked DNS record cannot
   impersonate their node.
3. **Add each other**, pinned:

   ```bash
   # on Accra
   ACN_NODE_PEERS=https://acn.lagos.example#<Lagos public key>
   # on Lagos
   ACN_NODE_PEERS=https://acn.accra.example#<Accra public key>
   ```

   Several peers are comma-separated. Restart the node after changing it.
4. **Check** with the live conformance run across both
   ([Conformance](../conformance.md)), or by finding a partner's agent:
   `GET /v1/directory/agents?scope=network` on your node should list it.
5. **Connect the businesses.** The buyer requests a connection on its node;
   the seller accepts on its own. Both nodes then hold it
   ([Build an agent, step 2](agent-on-a-node.md#2-connect-with-your-trading-partner)).

## How a cross-node message works

```text
buyer agent ──POST /v1/messages──► node:accra ──POST /v1/federation/messages──► node:lagos ──► supplier inbox
                                   1 verify sender (own registry)               1 authenticate node:accra
                                   2 resolve recipient from node:lagos          2 resolve sender from node:accra
                                   3 authorize against the connection          3 verify signature, authorize
                                   4 prepare on own ledger (nothing written)    4 commit on own ledger
                                   6 commit only after lagos answers 200  ◄──── 5 200 {status, duplicate}
```

Both nodes run the same engine on the same envelopes, so they hold identical
transaction state. If node:lagos is unreachable, node:accra answers `503` and
commits nothing; the agent retries the identical envelope and it is applied
exactly once. Details: [`federation.md`](../../specification/federation.md).

## What each node trusts

| A node accepts… | only if… |
|---|---|
| a request from a peer | it is a configured peer and its `ACN-Node-Proof` signature verifies with that peer's published key |
| a record (agent, organization) | the record's home node signed it, and it has not expired (records live 60 seconds by default) |
| a message from a peer | the peer is the sender's home node, the sender's own signature verifies, the recipient is local, and a connection authorizes it |
| an organization from a peer | no other node — and not itself — already hosts that organization id |

So a misbehaving peer can refuse to forward your documents, but it cannot
sign as your agents, alter a document, or claim your organizations.
Details: [Federation specification](../../specification/federation.md).

## Troubleshooting

| Symptom | Cause |
|---|---|
| `401 node proof signature is invalid` on federated calls | A proxy is rewriting the path or body. With nginx, `proxy_pass` must have **no** trailing slash ([Deployment](../deployment.md#rules-any-proxy-must-follow)). |
| `401 ... is not a configured peer` | The calling node is missing from `ACN_NODE_PEERS` on the receiving node. |
| Node refuses to start: `peer ... must use https` | A non-loopback peer was given as `http://`. |
| `503` when sending to a partner | Their node is unreachable. Nothing was committed; resend the identical envelope. |
| `409 ... is already homed on ...` | Two nodes claim the same organization id. Agree an id scheme with your peers, e.g. based on your domain. |
| Partner's agents missing from `scope=network` | Their node is in `unreachableNodes`, or did not present the pinned key at discovery. |

## Limits of 0.1

- Peering is configured by hand; there is no automatic discovery of nodes.
- Organization ids are unique by first claim, not by a global registry.
- A transaction involves exactly two nodes: the buyer's and the supplier's.
