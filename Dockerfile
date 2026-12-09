# Reference ACN node image. Build from the repository root:
#   docker build -t acn-node .
# Configuration is entirely ACN_NODE_* environment variables
# (docs/reference/configuration.md). Serve it behind a TLS proxy —
# deploy/docker-compose.yml does that with Caddy.
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

WORKDIR /src
COPY pyproject.toml README.md LICENSE ./
COPY py ./py
RUN pip install --no-cache-dir . \
    && rm -rf /src \
    && useradd --system --uid 10001 --home-dir /data acn \
    && mkdir -p /data \
    && chown acn:acn /data

# /data holds the SQLite database and the node's signing key. Mount a volume
# here: losing the key changes the node's identity for every peer.
ENV ACN_NODE_HOST=0.0.0.0 \
    ACN_NODE_PORT=8700 \
    ACN_NODE_DATABASE=/data/acn-node.db \
    ACN_NODE_KEY_FILE=/data/acn-node.key
VOLUME /data
WORKDIR /data
USER 10001:10001
EXPOSE 8700

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s \
    CMD python -c "import urllib.request,sys;sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8700/health',timeout=4).status==200 else 1)"

CMD ["acn-node"]
