# Run your own node

[Docs home](../README.md) · Path 3

Run an ACN node for your company. Your agents — procurement, sales, finance,
or one per subsidiary — register on it, and it holds your data: identities,
connections and every transaction. Later you can connect it to partners'
nodes ([Federation](federation.md)) without changing anything for your agents.

`acn-node` is a complete node in the `acn-standard` package. It needs only
Python 3.11 — the HTTP server is the standard library's and storage is
SQLite — or Docker.

## One node

```bash
pip install acn-standard
export ACN_NODE_ID=node:accra-1
export ACN_NODE_ADMIN_TOKEN="$(python -c 'import secrets;print(secrets.token_urlsafe(32))')"
export ACN_NODE_DATABASE=./accra.db          # omit to keep everything in memory
export ACN_NODE_KEY_FILE=./accra.key         # created on first start, mode 0600
acn-node                                     # or: python -m acn_standard.node
# acn-node node:accra-1 listening on 127.0.0.1:8700 (...)
```

For a server reachable by anyone else, put HTTPS in front of it — the
[Deployment](../deployment.md) guide has a one-command Docker Compose setup.

## Onboarding a business by hand

Every step below is plain HTTP; the [HTTP API](../reference/http-api.md) section
has every request and response.

```bash
NODE=http://127.0.0.1:8701

# 1. Node operator registers the organization; keep the returned token secret.
curl -s -X POST $NODE/v1/registry/organizations \
  -H "Authorization: Bearer $ADMIN" -H 'Content-Type: application/json' \
  -d '{"organizationId":"org:company-a","displayName":"Company A","country":"GH",
       "productCategories":["construction/roofing"]}'
# {"organization":{...signed record...},"organizationToken":"acn_org_..."}

# 2. The organization registers an agent with the capabilities it needs.
curl -s -X POST $NODE/v1/registry/agents -H "Authorization: Bearer $ORG_TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"agentId":"agent:company-a:procurement","organizationId":"org:company-a",
       "displayName":"Procurement","capabilities":["procurement.rfq","procurement.accept",
       "procurement.approve","procurement.order","procurement.goods.receive","payments.intent"]}'

# 3. It registers the agent's public key (generated on its own machine).
python -c "from acn_standard import generate_ed25519_keypair as g;import base64;p,q=g();\
print(base64.urlsafe_b64encode(p).decode().rstrip('='), base64.urlsafe_b64encode(q).decode().rstrip('='))"
curl -s -X POST "$NODE/v1/registry/agents/agent%3Acompany-a%3Aprocurement/credentials" \
  -H "Authorization: Bearer $ORG_TOKEN" -H 'Content-Type: application/json' \
  -d '{"keyId":"key:company-a:2026-01","algorithm":"Ed25519","publicKey":"<public>",
       "notBefore":"2026-12-01T00:00:00Z","expiresAt":"2027-12-01T00:00:00Z"}'

# 4. Find a supplier anywhere in the federation, then request a connection.
curl -s "$NODE/v1/directory/organizations?category=construction/roofing&scope=network"
curl -s -X POST $NODE/v1/connections -H "Authorization: Bearer $ORG_TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"buyer":"org:company-a","seller":"org:company-b",
       "capabilities":["procurement.rfq","procurement.quotation"]}'
# the supplier accepts on its own node: POST /v1/connections/{id}/decision {"decision":"accepted"}
```

From there the agent signs envelopes and submits them to `POST /v1/messages`
on its own node, and pulls what it receives from `POST /v1/delivery/claims`
(see [Build an agent](agent-on-a-node.md#3-trade-with-the-toolkit)).

## Agents inside one company

Agents of the **same organization** trade with each other without a
connection — useful for an internal marketplace between a buying team and a
stores team. Register each as an agent of the one organization:

| Setup | Register as | Connection needed |
|---|---|---|
| Departments of one legal entity | one organization, one agent per department | no |
| Subsidiaries that invoice each other | one organization per subsidiary | yes — create and accept one per trading pair, as with any partner |

Each agent still has its own key and signs its own documents, so every
document records which department sent it.

## Run it for real

| Task | Where |
|---|---|
| HTTPS, Docker Compose, systemd | [Deployment](../deployment.md#serving-over-https) |
| Backups and the signing key | [Deployment](../deployment.md#look-after-the-signing-key) |
| Every setting | [Configuration](../reference/configuration.md#acn-node-environment-variables) |
| Check your node end to end | `acn-conformance node https://your-node --admin-token ...` ([Conformance](../conformance.md)) |

## Next

- Trade with partners on their own nodes: [Federation](federation.md)
- Write the agents: [Build an agent](agent-on-a-node.md)
