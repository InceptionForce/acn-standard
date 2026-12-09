"""`acn-node` / `python -m acn_standard.node`: run a reference node."""

from __future__ import annotations

import argparse
import json
import sys

from .http import serve
from .node import Node, NodeConfig


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="acn-node",
        description="Run an ACN reference node. Configuration comes from ACN_NODE_* "
        "environment variables; see docs/reference/configuration.md.",
    )
    parser.add_argument(
        "--print-config",
        action="store_true",
        help="print the effective configuration (secrets redacted) and exit",
    )
    args = parser.parse_args(argv)
    config = NodeConfig.from_environment()
    if args.print_config:
        shown = dict(config.__dict__)
        if shown.get("admin_token"):
            shown["admin_token"] = "<redacted>"
        print(json.dumps(shown, indent=2))
        return 0
    try:
        node = Node(config)
    except ValueError as exc:
        print(f"acn-node: {exc}", file=sys.stderr)
        return 2
    server = serve(node)
    print(
        f"acn-node {config.node_id} listening on {config.host}:{config.port} "
        f"(public URL {config.url}, {'SQLite ' + config.database if config.database else 'in-memory'}"
        f", {len(config.peers)} peer(s))",
        file=sys.stderr,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
