"""Reference ACN node.

    ACN_NODE_ID=node:accra-1 ACN_NODE_ADMIN_TOKEN=... acn-node

A complete, dependency-free implementation of every ACN profile — documents,
transaction execution, registry, directory, connections, inbox and
federation — so that anyone can run an independent node without ACN Cloud.
Guide: docs/getting-started/private-node.md. Settings:
docs/reference/configuration.md.
"""

from .errors import NodeError
from .node import Node, NodeConfig

__all__ = ["Node", "NodeConfig", "NodeError"]
