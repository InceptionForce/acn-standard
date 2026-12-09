"""Join an ACN node in one command: organization, agent, key, env file.

    python examples/join_network.py --node https://sandbox-accra.example \\
        --organization org:my-shop --name "My Shop" --role buyer

    # on a node that does not allow open registration:
    python examples/join_network.py ... --admin-token "$ACN_NODE_ADMIN_TOKEN"

It registers the organization, generates the agent's Ed25519 key on this
machine (only the public key is sent), registers the agent with the
capabilities for its role, and writes:

- `~/.acn/<organization>.key`  — the private key, mode 0600;
- `<organization>.env`         — `ACN_*` settings for the toolkit, the example
                                 bots and `acn-mcp`;

and prints the organization token, which you need to manage connections.
Then request a connection to a partner:

    python examples/join_network.py --node ... --connect org:partner \\
        --organization org:my-shop --token "$ORG_TOKEN"
"""

from __future__ import annotations

import argparse
import base64
from datetime import UTC, datetime, timedelta
import json
from pathlib import Path
import sys
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

from acn_standard import generate_ed25519_keypair
from acn_standard.capabilities import BUYER_CAPABILITIES, SUPPLIER_CAPABILITIES

ROLES = {
    "buyer": list(BUYER_CAPABILITIES),
    "supplier": list(SUPPLIER_CAPABILITIES),
    # A supplier that also buys — e.g. books delivery with a logistics agent.
    "trader": sorted(set(BUYER_CAPABILITIES) | set(SUPPLIER_CAPABILITIES)),
    "logistics": list(SUPPLIER_CAPABILITIES),
}


def call(node: str, method: str, path: str, body=None, token=None) -> dict:
    headers = {"Content-Type": "application/json", "ACN-Version": "0.1"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = None if body is None else json.dumps(body).encode()
    request = Request(
        node.rstrip("/") + path, data=data, method=method, headers=headers
    )
    try:
        with urlopen(request, timeout=20) as response:
            return json.load(response)
    except HTTPError as exc:
        detail = json.load(exc).get("detail", exc.reason)
        sys.exit(f"{method} {path} failed ({exc.code}): {detail}")


def b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def join(args) -> None:
    slug = args.organization.split(":", 1)[1]
    profile = {"organizationId": args.organization, "displayName": args.name}
    if args.country:
        profile["country"] = args.country
    if args.category:
        profile["productCategories"] = args.category
    registered = call(
        args.node, "POST", "/v1/registry/organizations", profile, args.admin_token
    )
    token = registered["organizationToken"]

    agent = f"agent:{slug}:{args.role}"
    call(
        args.node,
        "POST",
        "/v1/registry/agents",
        {
            "agentId": agent,
            "organizationId": args.organization,
            "displayName": f"{args.name} {args.role}",
            "capabilities": ROLES[args.role],
        },
        token,
    )
    private, public = generate_ed25519_keypair()
    key_id = f"key:{slug}:1"
    now = datetime.now(UTC)
    call(
        args.node,
        "POST",
        f"/v1/registry/agents/{quote(agent, safe='')}/credentials",
        {
            "keyId": key_id,
            "algorithm": "Ed25519",
            "publicKey": b64(public),
            "notBefore": (now - timedelta(minutes=5)).isoformat(),
            "expiresAt": (now + timedelta(days=365)).isoformat(),
        },
        token,
    )
    directory = Path.home() / ".acn"
    directory.mkdir(exist_ok=True)
    key_file = directory / f"{slug}.key"
    key_file.write_text(b64(private))
    key_file.chmod(0o600)
    env_file = Path(f"{slug}.env")
    env_file.write_text(
        f"ACN_NODE_URL={args.node.rstrip('/')}\n"
        f"ACN_AGENT_ID={agent}\n"
        f"ACN_KEY_ID={key_id}\n"
        f"ACN_PRIVATE_KEY_FILE={key_file}\n"
        f"ACN_JOURNAL={directory / (slug + '.db')}\n"
    )
    print(f"registered {args.organization} with agent {agent}")
    print(f"settings written to {env_file}   (load with: set -a; . {env_file}; set +a)")
    print(f"private key at {key_file}")
    print(f"organization token (keep it secret): {token}")


def connect(args) -> None:
    if not args.token:
        sys.exit("--connect needs --token (your organization token)")
    capabilities = sorted(set(BUYER_CAPABILITIES) | set(SUPPLIER_CAPABILITIES))
    result = call(
        args.node,
        "POST",
        "/v1/connections",
        {
            "buyer": args.organization,
            "seller": args.connect,
            "capabilities": capabilities,
        },
        args.token,
    )
    print(f"connection {result['connectionId']} requested; status {result['status']}")
    print("it takes effect once the seller accepts it on its own node")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--node", required=True, help="the node's base URL")
    parser.add_argument("--organization", required=True, help="org:<id>")
    parser.add_argument("--name", help="display name (when joining)")
    parser.add_argument("--role", choices=sorted(ROLES), default="buyer")
    parser.add_argument("--country", help="ISO 3166-1 alpha-2, e.g. GH")
    parser.add_argument(
        "--category", action="append", help="product category; repeatable"
    )
    parser.add_argument(
        "--admin-token", help="node admin token, if registration is not open"
    )
    parser.add_argument(
        "--connect", metavar="ORG", help="request a connection to this seller"
    )
    parser.add_argument("--token", help="your organization token (for --connect)")
    args = parser.parse_args()
    if args.connect:
        connect(args)
    else:
        if not args.name:
            parser.error("--name is required when joining")
        join(args)


if __name__ == "__main__":
    main()
