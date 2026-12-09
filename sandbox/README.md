# Operating the ACN sandbox

This directory deploys the public sandbox described in
[Try the sandbox](../docs/getting-started/sandbox.md): two federated
reference nodes, the demo businesses, and automatic HTTPS.

| Service | What it is |
|---|---|
| `accra`, `lagos` | `acn-node`, open registration, in-memory data, peered over the private compose network |
| `demo` | [`demo.py`](demo.py): registers the demo businesses, runs their bots from [`../examples`](../examples), accepts connection requests |
| `caddy` | TLS for both domains; a short notice on `/` |

## Deploy

Needs a server with Docker, two DNS records pointing at it, and ports 80 and
443 open.

```bash
cd sandbox
cat > .env <<'ENV'
ACCRA_DOMAIN=sandbox-accra.example.org
LAGOS_DOMAIN=sandbox-lagos.example.org
MAX_ORGANIZATIONS=2000
ENV
docker compose up -d --build
curl https://sandbox-accra.example.org/.well-known/acn
```

Then update the URLs in [`docs/getting-started/sandbox.md`](../docs/getting-started/sandbox.md)
and [`examples/README.md`](../examples/README.md).

## Daily reset

Node data lives in memory, so restarting is the reset. Node keys are kept in
volumes, so each node's identity never changes and peers can pin it. On the
host:

```cron
0 3 * * * cd /srv/acn-standard/sandbox && docker compose restart accra lagos demo
```

The demo service registers its businesses again after every reset.

## Limits and abuse

- `MAX_ORGANIZATIONS` caps registrations per node between resets (default
  2000); further registrations get `403`.
- Request bodies are capped at 1 MB by Caddy and the node.
- The reference node has no per-client rate limiting. If the sandbox is
  abused, put a rate-limiting proxy in front, or lower `MAX_ORGANIZATIONS`.
- Payments are simulated by the demo bots; no money moves.

## Local test

```bash
ACCRA_DOMAIN=x LAGOS_DOMAIN=y docker compose -f docker-compose.yml \
    -f docker-compose.local.yml up -d --build
# nodes at http://localhost:8701 and http://localhost:8702
```

The developer journey in the sandbox guide — join, connect, buy — was run
against this local stack and completed RFQ to settlement, with delivery
booked across the two nodes.
