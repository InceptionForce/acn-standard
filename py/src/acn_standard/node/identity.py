"""Node identity: the node's own key, signed records, and node request proofs.

Normative text: `specification/federation.md`.

A node signs two things with its Ed25519 key:

- **records it is authoritative for** — the organizations and agents homed on
  it — so a peer can cache or relay a record and still prove where it came
  from (`sign_record`, `verify_record`);
- **requests it sends to peers**, so the receiving node knows which node is
  speaking (`node_proof_header`, `verify_node_proof`).
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
import hashlib
import json
import os
from pathlib import Path
import re
import uuid
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

from .errors import Unauthenticated

NODE_ID_PATTERN = re.compile(r"^node:[a-z0-9][a-z0-9.-]{2,100}$")
NODE_PROOF_HEADER = "ACN-Node-Proof"


def b64url(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")


def unb64url(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def utc_now() -> datetime:
    return datetime.now(UTC)


def timestamp(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def parse_timestamp(value: Any) -> datetime:
    if not isinstance(value, str):
        raise ValueError("timestamp must be a string")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("timestamp must include a timezone")
    return parsed.astimezone(UTC)


def canonical(value: dict[str, Any], *, without: str) -> bytes:
    unsigned = {key: item for key, item in value.items() if key != without}
    return json.dumps(
        unsigned, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


@dataclass(frozen=True)
class NodeKey:
    node_id: str
    key_id: str
    private_key: Ed25519PrivateKey

    @property
    def public_bytes(self) -> bytes:
        return self.private_key.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw
        )

    def public(self) -> dict[str, str]:
        return {
            "keyId": self.key_id,
            "algorithm": "Ed25519",
            "publicKey": b64url(self.public_bytes),
        }

    def sign(self, data: bytes) -> str:
        return b64url(self.private_key.sign(data))


def load_or_create_node_key(node_id: str, path: str | None) -> NodeKey:
    """The node's signing key, generated on first start.

    With no path the key lives only in memory — fine for tests, wrong for a
    node peers have pinned, since a restart would change its identity.
    """
    key_id = f"key:{node_id}"
    if not path:
        return NodeKey(node_id, key_id, Ed25519PrivateKey.generate())
    file = Path(path)
    if file.exists():
        raw = unb64url(file.read_text().strip())
        return NodeKey(node_id, key_id, Ed25519PrivateKey.from_private_bytes(raw))
    private = Ed25519PrivateKey.generate()
    raw = private.private_bytes(
        serialization.Encoding.Raw,
        serialization.PrivateFormat.Raw,
        serialization.NoEncryption(),
    )
    file.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w") as handle:
        handle.write(b64url(raw) + "\n")
    return NodeKey(node_id, key_id, private)


# --- signed records ----------------------------------------------------------


def sign_record(
    record: dict[str, Any], key: NodeKey, ttl_seconds: int
) -> dict[str, Any]:
    now = utc_now()
    signed = dict(record)
    signed["validUntil"] = timestamp(now + timedelta(seconds=ttl_seconds))
    signed.pop("nodeProof", None)
    signed["nodeProof"] = {
        "nodeId": key.node_id,
        "keyId": key.key_id,
        "createdAt": timestamp(now),
        "signature": key.sign(canonical(signed, without="nodeProof")),
    }
    return signed


def verify_record(
    record: dict[str, Any], node_id: str, public_keys: dict[str, bytes]
) -> None:
    """Raise Unauthenticated unless `node_id` signed this unexpired record."""
    proof = record.get("nodeProof")
    if not isinstance(proof, dict) or proof.get("nodeId") != node_id:
        raise Unauthenticated("record is not signed by its home node")
    if record.get("homeNode") != node_id:
        raise Unauthenticated("record homeNode does not match its signer")
    public = public_keys.get(proof.get("keyId", ""))
    if not public:
        raise Unauthenticated("record signing key is unknown")
    try:
        Ed25519PublicKey.from_public_bytes(public).verify(
            unb64url(proof["signature"]), canonical(record, without="nodeProof")
        )
        valid_until = parse_timestamp(record.get("validUntil"))
    except (InvalidSignature, ValueError, KeyError, TypeError) as exc:
        raise Unauthenticated("record signature is invalid") from exc
    if valid_until <= utc_now():
        raise Unauthenticated("record has expired")


# --- node request proofs -----------------------------------------------------


def _proof_bytes(method, path, node_id, at, nonce, body: bytes) -> bytes:
    digest = hashlib.sha256(body).hexdigest()
    return f"acn-node-proof-v1\n{method}\n{path}\n{node_id}\n{at}\n{nonce}\n{digest}".encode()


def node_proof_header(key: NodeKey, method: str, path: str, body: bytes) -> str:
    at, nonce = timestamp(utc_now()), uuid.uuid4().hex
    proof = {
        "nodeId": key.node_id,
        "keyId": key.key_id,
        "timestamp": at,
        "nonce": nonce,
        "signature": key.sign(_proof_bytes(method, path, key.node_id, at, nonce, body)),
    }
    return b64url(json.dumps(proof, separators=(",", ":")).encode())


def parse_node_proof(header: str | None) -> dict[str, str]:
    if not header:
        raise Unauthenticated(f"{NODE_PROOF_HEADER} header is required")
    try:
        proof = json.loads(unb64url(header))
    except (ValueError, TypeError) as exc:
        raise Unauthenticated("node proof is not valid base64url JSON") from exc
    if not isinstance(proof, dict) or set(proof) != {
        "nodeId",
        "keyId",
        "timestamp",
        "nonce",
        "signature",
    }:
        raise Unauthenticated("node proof has invalid fields")
    if not isinstance(proof["nonce"], str) or not 16 <= len(proof["nonce"]) <= 128:
        raise Unauthenticated("node proof nonce must be 16-128 characters")
    return proof


def verify_node_proof(
    proof: dict[str, str],
    method: str,
    path: str,
    body: bytes,
    public_key: bytes,
    max_skew: timedelta,
) -> None:
    try:
        at = parse_timestamp(proof["timestamp"])
    except ValueError as exc:
        raise Unauthenticated("node proof timestamp is invalid") from exc
    if abs(utc_now() - at) > max_skew:
        raise Unauthenticated("node proof timestamp is outside the allowed clock skew")
    try:
        Ed25519PublicKey.from_public_bytes(public_key).verify(
            unb64url(proof["signature"]),
            _proof_bytes(
                method, path, proof["nodeId"], proof["timestamp"], proof["nonce"], body
            ),
        )
    except (InvalidSignature, ValueError, TypeError) as exc:
        raise Unauthenticated("node proof signature is invalid") from exc
