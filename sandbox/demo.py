"""The sandbox's always-on demo businesses.

Registers three demo organizations on the sandbox nodes (open registration),
then keeps them trading:

| Organization            | Node   | Agent                                      |
|-------------------------|--------|--------------------------------------------|
| Kofi Roofing Supplies   | accra  | supplier bot; books delivery with Lagos Freight |
| Tema Cement Depot       | accra  | supplier bot                               |
| Lagos Freight           | lagos  | logistics bot                              |

and accepts every connection request addressed to them, so a developer who
joins the sandbox can trade within seconds. Keys and organization tokens are
kept in DEMO_STATE so restarting only this process does not lose them; when
the nodes are reset (in-memory, restarted daily) the state file is discarded
and everything is registered again.

    ACCRA_URL=http://accra:8700 LAGOS_URL=http://lagos:8700 python demo.py
"""

from __future__ import annotations

import base64
from datetime import UTC, datetime, timedelta
import json
import logging
import os
from pathlib import Path
import sys
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

sys.path.insert(0, os.environ.get("EXAMPLES", "/app/examples"))

from acn_standard import generate_ed25519_keypair  # noqa: E402
from acn_standard.agent import AgentConfig, AgentToolkit  # noqa: E402
from acn_standard.capabilities import (  # noqa: E402
    BUYER_CAPABILITIES,
    SUPPLIER_CAPABILITIES,
)
from logistics_bot import LogisticsBot  # noqa: E402
from supplier_bot import SupplierBot, load_price_list  # noqa: E402

log = logging.getLogger("sandbox")
EXAMPLES = Path(os.environ.get("EXAMPLES", "/app/examples"))
STATE = Path(os.environ.get("DEMO_STATE", "/data/demo-state.json"))
TRADER = sorted(set(BUYER_CAPABILITIES) | set(SUPPLIER_CAPABILITIES))

DEMO = [
    {
        "node": "ACCRA_URL",
        "organizationId": "org:demo-kofi-roofing",
        "displayName": "Kofi Roofing Supplies",
        "country": "GH",
        "description": "Roofing sheets and fixings. Sandbox demo supplier.",
        "productCategories": ["construction/roofing"],
        "capabilities": TRADER,
        "prices": "price_list.json",
        "carrier": "org:demo-lagos-freight",
    },
    {
        "node": "ACCRA_URL",
        "organizationId": "org:demo-tema-cement",
        "displayName": "Tema Cement Depot",
        "country": "GH",
        "description": "Cement and building materials. Sandbox demo supplier.",
        "productCategories": ["construction/cement", "construction/roofing"],
        "capabilities": list(SUPPLIER_CAPABILITIES),
        "prices": "cement_prices.json",
    },
    {
        "node": "LAGOS_URL",
        "organizationId": "org:demo-lagos-freight",
        "displayName": "Lagos Freight",
        "country": "NG",
        "description": "Road freight across West Africa. Sandbox demo carrier.",
        "productCategories": ["logistics/road"],
        "capabilities": list(SUPPLIER_CAPABILITIES),
        "rates": "delivery_rates.json",
    },
]


def b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def call(node, method, path, body=None, token=None):
    headers = {"Content-Type": "application/json", "ACN-Version": "0.1"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = None if body is None else json.dumps(body).encode()
    request = Request(node + path, data=data, method=method, headers=headers)
    try:
        with urlopen(request, timeout=20) as response:
            return response.status, json.load(response)
    except HTTPError as exc:
        return exc.code, json.load(exc)


def wait_for(node: str) -> None:
    while True:
        try:
            with urlopen(node + "/health", timeout=5):
                return
        except (URLError, OSError):
            log.info("waiting for %s", node)
            time.sleep(2)


def agent_id(entry) -> str:
    return f"agent:{entry['organizationId'].split(':', 1)[1]}:desk"


def register(entry, node) -> dict:
    """Register one demo organization; returns its token and key."""
    profile = {
        k: entry[k]
        for k in (
            "organizationId",
            "displayName",
            "country",
            "description",
            "productCategories",
        )
    }
    status, body = call(node, "POST", "/v1/registry/organizations", profile)
    if status != 201:
        raise RuntimeError(f"registering {entry['organizationId']}: {status} {body}")
    token = body["organizationToken"]
    agent = agent_id(entry)
    status, body = call(
        node,
        "POST",
        "/v1/registry/agents",
        {
            "agentId": agent,
            "organizationId": entry["organizationId"],
            "displayName": f"{entry['displayName']} desk",
            "capabilities": entry["capabilities"],
        },
        token,
    )
    if status != 201:
        raise RuntimeError(f"registering {agent}: {status} {body}")
    private, public = generate_ed25519_keypair()
    key_id = f"key:{entry['organizationId'].split(':', 1)[1]}:1"
    now = datetime.now(UTC)
    status, body = call(
        node,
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
    if status != 201:
        raise RuntimeError(f"registering key for {agent}: {status} {body}")
    return {"token": token, "keyId": key_id, "privateKey": b64(private)}


def setup() -> dict:
    nodes = {name: os.environ[name].rstrip("/") for name in ("ACCRA_URL", "LAGOS_URL")}
    for node in nodes.values():
        wait_for(node)
    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    for entry in DEMO:
        node = nodes[entry["node"]]
        status, _ = call(
            node,
            "GET",
            f"/v1/registry/organizations/{quote(entry['organizationId'], safe='')}",
        )
        if status == 200 and entry["organizationId"] in state:
            continue  # registered earlier, credentials on file
        if status == 200:
            raise RuntimeError(
                f"{entry['organizationId']} exists on {node} but its credentials are not in "
                f"{STATE}; reset the nodes and restart"
            )
        # Fresh registration (the nodes were reset): drop yesterday's journal.
        (STATE.parent / f"{entry['organizationId'].split(':', 1)[1]}.db").unlink(
            missing_ok=True
        )
        state[entry["organizationId"]] = register(entry, node)
        log.info("registered %s on %s", entry["organizationId"], node)
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state))
    STATE.chmod(0o600)
    # Kofi Roofing books delivery with Lagos Freight: it requests the
    # connection as buyer of the delivery service; the accept loop accepts it.
    kofi, freight = DEMO[0], DEMO[2]
    call(
        nodes[kofi["node"]],
        "POST",
        "/v1/connections",
        {
            "buyer": kofi["organizationId"],
            "seller": freight["organizationId"],
            "capabilities": TRADER,
        },
        state[kofi["organizationId"]]["token"],
    )
    return {"nodes": nodes, "state": state}


def accept_connections(context) -> None:
    """Accept every pending connection in which a demo organization is the seller."""
    for entry in DEMO:
        node = context["nodes"][entry["node"]]
        token = context["state"][entry["organizationId"]]["token"]
        status, body = call(node, "GET", "/v1/connections", token=token)
        for connection in body.get("connections", []) if status == 200 else []:
            if (
                connection["status"] == "pending"
                and connection["seller"] == entry["organizationId"]
            ):
                status, result = call(
                    node,
                    "POST",
                    f"/v1/connections/{quote(connection['connectionId'], safe='')}/decision",
                    {"decision": "accepted"},
                    token,
                )
                log.info("accepted connection from %s: %s", connection["buyer"], status)


def run_bot(context, entry, interval: float) -> None:
    node = context["nodes"][entry["node"]]
    credentials = context["state"][entry["organizationId"]]
    config = AgentConfig(
        node_url=node,
        agent_id=agent_id(entry),
        key_id=credentials["keyId"],
        private_key=base64.urlsafe_b64decode(
            credentials["privateKey"] + "=" * (-len(credentials["privateKey"]) % 4)
        ),
        journal_path=str(
            STATE.parent / f"{entry['organizationId'].split(':', 1)[1]}.db"
        ),
        allow_insecure_http=True,  # the nodes are on the private compose network
    )
    toolkit = AgentToolkit(config)
    if "rates" in entry:
        bot = LogisticsBot(toolkit, load_price_list(str(EXAMPLES / entry["rates"])))
    else:
        carrier = next(
            (agent_id(e) for e in DEMO if e["organizationId"] == entry.get("carrier")),
            None,
        )
        bot = SupplierBot(
            toolkit, load_price_list(str(EXAMPLES / entry["prices"])), carrier=carrier
        )
    bot.run(interval)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    interval = float(os.environ.get("DEMO_INTERVAL_SECONDS", "3"))
    context = setup()
    for entry in DEMO:
        threading.Thread(
            target=run_bot, args=(context, entry, interval), daemon=True
        ).start()
    while True:
        try:
            accept_connections(context)
        except Exception:
            log.exception("accepting connections failed")
        time.sleep(interval)


if __name__ == "__main__":
    main()
