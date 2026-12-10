"""Federation: how independently operated nodes find and trust each other.

Normative text: `specification/federation.md`.

A node is configured with the base URLs of its peers. It learns each peer's
`nodeId` and signing keys from the peer's `GET /.well-known/acn`, optionally
checked against a pinned key. After that:

- agent and organization records are resolved from their home node and
  accepted only if that node signed them;
- an organization is bound to the first node that proves it is its home, and
  a later claim from a different node is refused;
- requests between nodes carry an `ACN-Node-Proof` header.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta
import json
import threading
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen

from .errors import Conflict, NodeError, NotFound, Unauthenticated, Unavailable
from .identity import (
    NODE_ID_PATTERN,
    NODE_PROOF_HEADER,
    NodeKey,
    node_proof_header,
    parse_node_proof,
    parse_timestamp,
    unb64url,
    utc_now,
    verify_node_proof,
    verify_record,
)
from .store import DocumentStore

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


@dataclass
class Peer:
    url: str
    pinned_key: bytes | None = None
    node_id: str | None = None
    keys: dict[str, bytes] = field(default_factory=dict)


def parse_peer(entry: str, *, allow_insecure: bool = False) -> Peer:
    """`https://node.example` or `https://node.example#<base64url public key>`.

    Plain http is accepted for loopback addresses, or anywhere when
    `allow_insecure` is set — for nodes on one private network only.
    """
    url, _, pinned = entry.strip().partition("#")
    parts = urlsplit(url)
    if parts.scheme not in {"https", "http"} or not parts.netloc:
        raise ValueError(f"peer {entry!r} is not an absolute URL")
    if (
        parts.scheme == "http"
        and parts.hostname not in LOCAL_HOSTS
        and not allow_insecure
    ):
        raise ValueError(f"peer {entry!r} must use https")
    return Peer(url.rstrip("/"), unb64url(pinned) if pinned else None)


class Federation:
    def __init__(
        self,
        key: NodeKey,
        store: DocumentStore,
        peers: list[Peer],
        *,
        timeout_seconds: float = 10,
        max_skew_seconds: int = 300,
        consume_nonce=None,
    ):
        self.key = key
        self.store = store
        self.configured = peers
        self.timeout = timeout_seconds
        self.max_skew = timedelta(seconds=max_skew_seconds)
        self.consume_nonce = consume_nonce
        self._lock = threading.Lock()

    # --- peers -----------------------------------------------------------

    def discover(self, peer: Peer) -> Peer:
        status, body = self._request("GET", peer.url + "/.well-known/acn")
        if status != 200 or not isinstance(body, dict):
            raise Unavailable(f"peer {peer.url} discovery failed")
        node_id = body.get("nodeId")
        keys = body.get("nodeKeys")
        if not isinstance(node_id, str) or not NODE_ID_PATTERN.fullmatch(node_id):
            raise Unavailable(f"peer {peer.url} did not publish a valid nodeId")
        if node_id == self.key.node_id:
            raise Unavailable(f"peer {peer.url} claims this node's own nodeId")
        try:
            decoded = {item["keyId"]: unb64url(item["publicKey"]) for item in keys}
        except (TypeError, KeyError, ValueError) as exc:
            raise Unavailable(f"peer {peer.url} published invalid nodeKeys") from exc
        if peer.pinned_key and peer.pinned_key not in decoded.values():
            raise Unavailable(f"peer {peer.url} does not present its pinned key")
        with self._lock:
            peer.node_id, peer.keys = node_id, decoded
        return peer

    def peers(self) -> list[Peer]:
        """Configured peers that have been (or can now be) discovered."""
        ready = []
        for peer in self.configured:
            if not peer.node_id:
                try:
                    self.discover(peer)
                except NodeError:
                    continue
            ready.append(peer)
        return ready

    def peer(self, node_id: str) -> Peer:
        for peer in self.peers():
            if peer.node_id == node_id:
                return peer
        raise Unauthenticated(f"{node_id} is not a configured peer of this node")

    def describe_peers(self) -> list[dict[str, Any]]:
        return [
            {"nodeId": peer.node_id, "url": peer.url}
            for peer in self.configured
            if peer.node_id
        ]

    # --- inbound authentication -----------------------------------------

    def authenticate(self, headers, method: str, path: str, body: bytes) -> str:
        proof = parse_node_proof(headers.get(NODE_PROOF_HEADER))
        peer = self.peer(proof["nodeId"])
        public = peer.keys.get(proof["keyId"])
        if not public:
            # A peer may have rotated its key since discovery; look once more.
            self.discover(peer)
            public = peer.keys.get(proof["keyId"])
        if not public:
            raise Unauthenticated("node proof key is not published by that node")
        verify_node_proof(proof, method, path, body, public, self.max_skew)
        if self.consume_nonce:
            self.consume_nonce(
                f"node|{proof['nodeId']}",
                proof["nonce"],
                parse_timestamp(proof["timestamp"]),
            )
        return proof["nodeId"]

    # --- outbound --------------------------------------------------------

    def post(self, node_id: str, path: str, value: Any) -> tuple[int, Any]:
        peer = self.peer(node_id)
        body = json.dumps(value, separators=(",", ":")).encode()
        headers = {
            "Content-Type": "application/json",
            "ACN-Version": "0.1",
            NODE_PROOF_HEADER: node_proof_header(self.key, "POST", path, body),
        }
        status, response = self._request("POST", peer.url + path, body, headers)
        if status >= 500 or status == 429:
            raise Unavailable(f"peer {node_id} answered {status}; retry the request")
        return status, response

    def _request(self, method, url, body=None, headers=None) -> tuple[int, Any]:
        request = Request(url, data=body, method=method, headers=headers or {})
        try:
            with urlopen(request, timeout=self.timeout) as response:
                return response.status, json.load(response)
        except HTTPError as exc:
            try:
                return exc.code, json.load(exc)
            except ValueError:
                return exc.code, {}
        except (URLError, OSError, ValueError) as exc:
            raise Unavailable(f"peer at {url} is unreachable: {exc}") from exc

    # --- resolution ------------------------------------------------------

    def resolve_agent(self, agent_id: str, *, fresh: bool = False) -> dict[str, Any]:
        return self._resolve("agents", agent_id, fresh=fresh)

    def resolve_organization(self, organization_id: str) -> dict[str, Any]:
        return self._resolve("organizations", organization_id)

    def _resolve(
        self, kind: str, identifier: str, *, fresh: bool = False
    ) -> dict[str, Any]:
        cached = None if fresh else self.store.get(f"remote_{kind}", identifier)
        if cached and parse_timestamp(cached["validUntil"]) > utc_now():
            return cached
        found = []
        unreachable = 0
        for peer in self.peers():
            try:
                status, body = self._request(
                    "GET", f"{peer.url}/v1/registry/{kind}/{quote(identifier, safe='')}"
                )
            except Unavailable:
                unreachable += 1
                continue
            if status != 200:
                continue
            verify_record(body, peer.node_id, peer.keys)
            found.append(body)
        if len(found) > 1:
            raise Conflict(f"{identifier} is claimed by more than one node")
        if not found:
            if unreachable:
                raise Unavailable(
                    f"{identifier} could not be resolved; a peer is unreachable"
                )
            raise NotFound(f"{identifier} is not registered on this node or any peer")
        record = found[0]
        organization_id = record["organizationId"]
        self.bind(organization_id, record["homeNode"])
        self.store.put(f"remote_{kind}", identifier, record)
        return record

    def bind(self, organization_id: str, node_id: str) -> None:
        """First proven home wins; a different node claiming it later is refused."""
        binding = {"organizationId": organization_id, "nodeId": node_id}
        if self.store.insert("bindings", organization_id, binding):
            return
        existing = self.store.get("bindings", organization_id)
        if existing and existing["nodeId"] != node_id:
            raise Conflict(
                f"{organization_id} is already homed on {existing['nodeId']}, not {node_id}"
            )
