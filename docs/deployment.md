# Deployment

[Docs home](README.md)

How to run an ACN node in production: HTTPS, the ready-made files in
[`deploy/`](../deploy/), and what to look after once it is running. For what a
node *is* and when you need one, see [Choose your path](README.md#choose-your-path).

## Serving over HTTPS

`acn-node` speaks plain HTTP. On one machine that is fine; anywhere else it
must sit behind a reverse proxy that terminates TLS.

| Connection | Plain HTTP | HTTPS |
|---|---|---|
| Clients and peers reaching a node | only for local testing | required — via the proxy |
| A node calling a peer (`ACN_NODE_PEERS`) | only `localhost` / `127.0.0.1` / `::1`; any other `http://` peer is refused at start-up | required |
| An agent using `AcnClient` | only `http://localhost` | required |

Node-to-node requests and envelopes are signed, so plain HTTP cannot be used
to impersonate a node or alter a document. It would still expose prices,
quantities and bearer tokens to anyone on the network path, which is why
HTTPS is mandatory everywhere except a single machine.

Ready-to-use files are in [`deploy/`](../deploy/). The Compose stack, the
Caddy configuration and the nginx configuration have each carried the full
live conformance run over HTTPS (two federated nodes through each proxy); the
systemd unit passes `systemd-analyze verify`.

| File | Use it when |
|---|---|
| [`deploy/docker-compose.yml`](../deploy/docker-compose.yml) + [`deploy/Caddyfile`](../deploy/Caddyfile) | You want one command: node + Caddy with automatic Let's Encrypt certificates |
| [`deploy/Caddyfile`](../deploy/Caddyfile) | Caddy on a plain host |
| [`deploy/nginx.conf`](../deploy/nginx.conf) | You already run nginx (certificates from certbot) |
| [`deploy/acn-node.service`](../deploy/acn-node.service) | Running the node itself under systemd |
| [`deploy/acn-node.env.example`](../deploy/acn-node.env.example) | The node's settings, for any of the above |
| [`Dockerfile`](../Dockerfile) | Building the node image yourself |

Before you start: a DNS record (e.g. `acn.accra.example`) pointing at the
server, and ports 80 and 443 open — port 80 is needed for certificate
issuance.

### Option A — Docker Compose with Caddy (recommended)

```bash
git clone https://github.com/InceptionForce/acn-standard && cd acn-standard/deploy
cp acn-node.env.example acn-node.env       # set ACN_NODE_ID, ACN_NODE_URL, ACN_NODE_ADMIN_TOKEN, ACN_NODE_PEERS
echo "ACN_DOMAIN=acn.accra.example" > .env
docker compose up -d --build
curl https://acn.accra.example/.well-known/acn
```

Only Caddy is published; the node listens on the internal Docker network.
The node runs as a non-root user and keeps its database and signing key in
the `acn-data` volume — **back that volume up**: losing the key changes the
node's identity for every peer. Caddy keeps certificates in `caddy-data`.

### Option B — Caddy on a host

Run the node bound to loopback (`ACN_NODE_HOST=127.0.0.1`, the default),
then `/etc/caddy/Caddyfile`:

```text
acn.accra.example {
	request_body {
		max_size 1MB
	}
	reverse_proxy 127.0.0.1:8700
}
```

`sudo systemctl reload caddy`. Caddy obtains and renews the certificate
itself.

### Option C — nginx

```bash
sudo certbot certonly --nginx -d acn.accra.example
sudo cp deploy/nginx.conf /etc/nginx/conf.d/acn-node.conf   # replace acn.accra.example inside
sudo nginx -t && sudo systemctl reload nginx
```

The essential part of [`deploy/nginx.conf`](../deploy/nginx.conf):

```nginx
upstream acn_node {
    server 127.0.0.1:8700;
    keepalive 16;
}

server {
    listen 443 ssl;
    http2 on;
    server_name acn.accra.example;
    ssl_certificate     /etc/letsencrypt/live/acn.accra.example/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/acn.accra.example/privkey.pem;
    ssl_protocols       TLSv1.2 TLSv1.3;
    client_max_body_size 1m;

    location / {
        proxy_pass http://acn_node;          # no trailing slash — see below
        proxy_http_version 1.1;
        proxy_set_header Connection "";
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 30s;
    }
}
```

### Running the node under systemd

For options B and C, keep the node running with
[`deploy/acn-node.service`](../deploy/acn-node.service) (requires
`acn-standard` 0.1.2 or later):

```bash
sudo useradd --system --home-dir /var/lib/acn-node --create-home acn
sudo python3 -m venv /opt/acn-node && sudo /opt/acn-node/bin/pip install 'acn-standard>=0.1.2'
sudo install -d -m 0750 /etc/acn-node
sudo cp deploy/acn-node.env.example /etc/acn-node/acn-node.env     # fill in, then chmod 0640
sudo cp deploy/acn-node.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now acn-node
```

### Rules any proxy must follow

Node-to-node requests carry an `ACN-Node-Proof` signature over the method,
the path exactly as sent, and the body. A proxy that changes any of them
breaks federation even though everything else appears to work.

| Rule | Why |
|---|---|
| Forward the request path **byte for byte**, including percent-encoding (`agent%3Acompany-a%3Aprocurement`). In nginx: `proxy_pass http://upstream;` — never `proxy_pass http://upstream/;` | nginx with a trailing slash decodes `%3A` to `:`; the signature no longer matches and peers' requests fail with `401 node proof signature is invalid`. Tested. |
| Pass all request headers, in particular `ACN-Node-Proof`, `Authorization`, `ACN-Version`, `A2A-Version`, `A2A-Extensions` | They carry identity and version negotiation |
| Do not rewrite or re-encode bodies | The signature covers the body's SHA-256 |
| Allow bodies up to `ACN_NODE_MAX_BODY_BYTES` (1 MB) | Larger is refused anyway |
| Allow at least 15 s to read the response | A message to a peer waits for that peer (`ACN_NODE_FEDERATION_TIMEOUT_SECONDS`, 10 s) |
| Set `ACN_NODE_URL` to the public `https://` address | It is what the node publishes to peers and agents |

### Check it

```bash
curl -s https://acn.accra.example/.well-known/acn        # nodeUrl must be your https URL
acn-conformance node https://acn.accra.example --admin-token "$ACN_NODE_ADMIN_TOKEN"
# with a peer configured on both sides:
acn-conformance node https://acn.accra.example --admin-token "$A" \
    --peer https://acn.lagos.example --peer-admin-token "$B"
```

To pin a peer, copy its key from its discovery document and append it to the
peer URL in `ACN_NODE_PEERS`:

```bash
curl -s https://acn.lagos.example/.well-known/acn | python3 -c \
  "import json,sys;print(json.load(sys.stdin)['nodeKeys'][0]['publicKey'])"
# ACN_NODE_PEERS=https://acn.lagos.example#<that key>
```

For a private test network with self-signed certificates, point the node at
your CA with `SSL_CERT_FILE=/path/to/ca.pem`; Python's TLS client honours it.

## Look after the signing key

The node's Ed25519 key (`ACN_NODE_KEY_FILE`; `/data/acn-node.key` in the
container) **is the node's identity**. Peers learn it from your
`/.well-known/acn` and may pin it; every record your node signs is checked
against it.

- **Back it up** with the database, somewhere other than the server.
- **Never share it** and never put it in an image or a repository. It is
  created on first start with mode `0600`.
- **Losing it** means peers that pinned the old key refuse your node until
  you send them the new one, and anyone who cached your records sees a
  different signer. Restoring it from backup avoids all of that.
- **Moving servers**: copy the key file and the database together, keep the
  same `ACN_NODE_ID`, update DNS.

## Back up the database

With `ACN_NODE_DATABASE` set, everything else lives in that SQLite file:
organizations, agents, credentials, connections, deliveries and every
transaction with its full message history. Without it, the node keeps
everything in memory and loses it on restart — fine for experiments only.

SQLite is in WAL mode, so copy it with SQLite's own backup rather than `cp`
while the node runs:

```bash
sqlite3 /var/lib/acn-node/acn-node.db ".backup '/backups/acn-node-$(date +%F).db'"
cp /var/lib/acn-node/acn-node.key /backups/          # once; it does not change

# Docker Compose
docker compose exec acn-node python -c \
  "import sqlite3; s=sqlite3.connect('/data/acn-node.db'); d=sqlite3.connect('/data/backup.db'); s.backup(d)"
docker compose cp acn-node:/data/backup.db ./acn-node-$(date +%F).db
```

Restore by stopping the node, putting the database and key back in place,
and starting it again.

## Upgrade

```bash
# pip / systemd
sudo /opt/acn-node/bin/pip install --upgrade acn-standard && sudo systemctl restart acn-node

# Docker Compose (from a git checkout)
git pull && docker compose up -d --build
```

Back up first. Releases within `0.1.x` keep the wire format and stored data
compatible ([COMPATIBILITY.md](../COMPATIBILITY.md)); read the
[changelog](../CHANGELOG.md) before moving to a new minor version.

## Monitor

| Check | How |
|---|---|
| Alive | `GET /health` → `{"status":"ok","nodeId":...}`. The container image has this as its Docker health check. |
| Correct identity and URL | `GET /.well-known/acn` — `nodeId`, `nodeUrl` (your HTTPS address), `federation.peers` |
| Peers reachable | `GET /v1/directory/agents?scope=network` — any peer in `unreachableNodes` is down or misconfigured |
| End to end | `acn-conformance node https://your-node --admin-token ...` in a scheduled job against a staging node; it registers two test organizations per run, so do not schedule it against production |

`acn-node` writes start-up information to stderr and does not log each
request; use the proxy's access log for traffic.

## Sizing and limits

The reference node is one process using the standard library's threaded
HTTP server and SQLite. It is built to be correct and easy to run, which suits
a business's own node or a pilot network. It is not built for high
throughput: it serializes work per transaction and keeps one SQLite file. A
platform expecting heavy traffic should treat it as the reference to test
against and run an implementation built for its scale — that is what the
[conformance runs](conformance.md) are for.

Run exactly **one** `acn-node` process per database. Two processes on the
same SQLite file would not share in-memory locks.
