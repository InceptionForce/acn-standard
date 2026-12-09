"""Registry: organizations, agents and credentials homed on this node.

Normative text: `specification/registry.md`.

Registration is node administration: a node decides who may join it, the way
an email provider decides who may open an account. Resolution is protocol:
any party can fetch a signed agent record — capabilities, status and public
keys — from the agent's home node and verify signatures against it.
"""

from __future__ import annotations

from datetime import timedelta
import hashlib
import re
import secrets
from typing import Any

from ..capabilities import CAPABILITY_PATTERN, required_capability
from ..security import (
    parse_signature,
    verify_agent_proof_signature,
    verify_envelope_signature,
)
from ..validation import ContractError
from .errors import Conflict, Forbidden, Invalid, NotFound, Unauthenticated
from .identity import (
    NodeKey,
    parse_timestamp,
    sign_record,
    timestamp,
    unb64url,
    utc_now,
)
from .store import DocumentStore

ORGANIZATION_ID = re.compile(r"^org:[A-Za-z0-9._-]{3,120}$")
AGENT_ID = re.compile(r"^agent:[A-Za-z0-9._:-]{3,240}$")
KEY_ID = re.compile(r"^key:[A-Za-z0-9._:-]{3,240}$")
COUNTRY = re.compile(r"^[A-Z]{2}$")
CATEGORY = re.compile(r"^[a-z0-9][a-z0-9._/-]{0,99}$")
VERIFICATION_LEVELS = ("none", "self-declared", "node-verified")
ORGANIZATION_STATUSES = ("active", "suspended")


def _text(value: Any, field: str, maximum: int = 200) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > maximum:
        raise Invalid(f"{field} must be 1-{maximum} characters")
    return value.strip()


def _categories(value: Any) -> list[str]:
    if value is None:
        return []
    if (
        not isinstance(value, list)
        or len(value) > 100
        or not all(isinstance(item, str) and CATEGORY.fullmatch(item) for item in value)
    ):
        raise Invalid("productCategories must be up to 100 normalized category ids")
    return sorted(set(value))


def capabilities(value: Any) -> list[str]:
    if not isinstance(value, list) or not value or len(value) > 100:
        raise Invalid("capabilities must be a non-empty array of up to 100")
    if len(set(value)) != len(value) or not all(
        isinstance(item, str) and CAPABILITY_PATTERN.fullmatch(item) for item in value
    ):
        raise Invalid("capabilities are invalid")
    return sorted(value)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class Registry:
    def __init__(
        self,
        store: DocumentStore,
        key: NodeKey,
        *,
        record_ttl_seconds: int = 60,
        max_skew_seconds: int = 300,
    ):
        self.store = store
        self.key = key
        self.node_id = key.node_id
        self.record_ttl = record_ttl_seconds
        self.max_skew = timedelta(seconds=max_skew_seconds)

    # --- registration ----------------------------------------------------

    def register_organization(self, value: dict[str, Any]) -> dict[str, Any]:
        allowed = {
            "organizationId",
            "displayName",
            "country",
            "description",
            "productCategories",
        }
        if not isinstance(value, dict) or set(value) - allowed:
            raise Invalid("organization has invalid fields")
        organization_id = value.get("organizationId")
        if not isinstance(organization_id, str) or not ORGANIZATION_ID.fullmatch(
            organization_id
        ):
            raise Invalid("organizationId must match org:<id>")
        country = value.get("country")
        if country is not None and (
            not isinstance(country, str) or not COUNTRY.fullmatch(country)
        ):
            raise Invalid("country must be an ISO 3166-1 alpha-2 code")
        token = "acn_org_" + secrets.token_urlsafe(32)
        document = {
            "organizationId": organization_id,
            "displayName": _text(value.get("displayName"), "displayName"),
            "status": "active",
            "homeNode": self.node_id,
            "productCategories": _categories(value.get("productCategories")),
            "verification": {"level": "none"},
            "tokenHash": token_hash(token),
            "createdAt": timestamp(utc_now()),
        }
        if country:
            document["country"] = country
        if value.get("description") is not None:
            document["description"] = _text(value["description"], "description", 1000)
        if not self.store.insert("organizations", organization_id, document):
            raise Conflict("organizationId is already registered on this node")
        return {
            "organization": self.organization_record(organization_id),
            "organizationToken": token,
        }

    def update_profile(self, organization_id: str, value: dict[str, Any]) -> dict:
        organization = self._local_organization(organization_id)
        allowed = {"displayName", "country", "description", "productCategories"}
        if not isinstance(value, dict) or not value or set(value) - allowed:
            raise Invalid("profile update has invalid fields")
        if "displayName" in value:
            organization["displayName"] = _text(value["displayName"], "displayName")
        if "description" in value:
            organization["description"] = _text(
                value["description"], "description", 1000
            )
        if "country" in value:
            if not isinstance(value["country"], str) or not COUNTRY.fullmatch(
                value["country"]
            ):
                raise Invalid("country must be an ISO 3166-1 alpha-2 code")
            organization["country"] = value["country"]
        if "productCategories" in value:
            organization["productCategories"] = _categories(value["productCategories"])
        self.store.put("organizations", organization_id, organization)
        return self.organization_record(organization_id)

    def set_organization_status(self, organization_id: str, status: Any) -> dict:
        if status not in ORGANIZATION_STATUSES:
            raise Invalid(f"status must be one of {', '.join(ORGANIZATION_STATUSES)}")
        organization = self._local_organization(organization_id)
        organization["status"] = status
        self.store.put("organizations", organization_id, organization)
        return self.organization_record(organization_id)

    def set_verification(self, organization_id: str, level: Any) -> dict:
        if level not in VERIFICATION_LEVELS:
            raise Invalid(f"level must be one of {', '.join(VERIFICATION_LEVELS)}")
        organization = self._local_organization(organization_id)
        organization["verification"] = {"level": level}
        if level == "node-verified":
            organization["verification"]["attestedBy"] = self.node_id
            organization["verification"]["attestedAt"] = timestamp(utc_now())
        self.store.put("organizations", organization_id, organization)
        return self.organization_record(organization_id)

    def register_agent(self, organization_id: str, value: dict[str, Any]) -> dict:
        required = {"agentId", "organizationId", "displayName", "capabilities"}
        if not isinstance(value, dict) or set(value) != required:
            raise Invalid(
                "agent requires exactly agentId, organizationId, displayName, capabilities"
            )
        if value["organizationId"] != organization_id:
            raise Forbidden(
                "organizationId does not match the authenticated organization"
            )
        organization = self._local_organization(organization_id)
        if organization["status"] != "active":
            raise Forbidden("organization is not active")
        agent_id = value["agentId"]
        if not isinstance(agent_id, str) or not AGENT_ID.fullmatch(agent_id):
            raise Invalid("agentId must match agent:<id>")
        document = {
            "agentId": agent_id,
            "organizationId": organization_id,
            "displayName": _text(value["displayName"], "displayName"),
            "capabilities": capabilities(value["capabilities"]),
            "status": "active",
            "homeNode": self.node_id,
            "createdAt": timestamp(utc_now()),
        }
        if not self.store.insert("agents", agent_id, document):
            raise Conflict("agentId is already registered on this node")
        return self.agent_record(agent_id)

    def add_credential(self, organization_id: str, agent_id: str, value: dict) -> dict:
        agent = self._owned_agent(organization_id, agent_id)
        required = {"keyId", "algorithm", "publicKey", "notBefore", "expiresAt"}
        if not isinstance(value, dict) or set(value) != required:
            raise Invalid(
                "credential requires keyId, algorithm, publicKey, notBefore, expiresAt"
            )
        if value["algorithm"] != "Ed25519":
            raise Invalid("algorithm must be Ed25519")
        if agent["status"] != "active":
            raise Forbidden("agent is not active")
        key_id = value["keyId"]
        if not isinstance(key_id, str) or not KEY_ID.fullmatch(key_id):
            raise Invalid("keyId must match key:<id>")
        try:
            public = unb64url(value["publicKey"])
            not_before = parse_timestamp(value["notBefore"])
            expires_at = parse_timestamp(value["expiresAt"])
        except (TypeError, ValueError) as exc:
            raise Invalid("publicKey or validity window is malformed") from exc
        if len(public) != 32:
            raise Invalid("publicKey must be a raw 32-byte Ed25519 key, base64url")
        if expires_at <= not_before:
            raise Invalid("expiresAt must follow notBefore")
        document = {
            "keyId": key_id,
            "agentId": agent_id,
            "organizationId": organization_id,
            "algorithm": "Ed25519",
            "publicKey": value["publicKey"],
            "notBefore": timestamp(not_before),
            "expiresAt": timestamp(expires_at),
            "status": "active",
        }
        if not self.store.insert("credentials", key_id, document):
            raise Conflict("keyId is already registered on this node")
        return self.agent_record(agent_id)

    def revoke_agent(self, organization_id: str, agent_id: str) -> dict:
        agent = self._owned_agent(organization_id, agent_id)
        agent["status"] = "revoked"
        self.store.put("agents", agent_id, agent)
        return self.agent_record(agent_id)

    def revoke_credential(self, organization_id: str, key_id: str) -> dict:
        credential = self.store.get("credentials", key_id)
        if not credential or credential["organizationId"] != organization_id:
            raise NotFound("credential was not found for this organization")
        credential["status"] = "revoked"
        self.store.put("credentials", key_id, credential)
        return self.agent_record(credential["agentId"])

    # --- authentication of organizations --------------------------------

    def organization_for_token(self, token: str | None) -> str:
        if not token:
            raise Unauthenticated("an organization bearer token is required")
        digest = token_hash(token)
        matches = self.store.find(
            "organizations", lambda item: item.get("tokenHash") == digest
        )
        if not matches:
            raise Unauthenticated("organization token is not recognized")
        return matches[0]["organizationId"]

    # --- public records --------------------------------------------------

    def has_organization(self, organization_id: str) -> bool:
        return self.store.get("organizations", organization_id) is not None

    def has_agent(self, agent_id: str) -> bool:
        return self.store.get("agents", agent_id) is not None

    def organization_record(self, organization_id: str) -> dict[str, Any]:
        organization = self._local_organization(organization_id)
        record = {
            key: item
            for key, item in organization.items()
            if key not in {"tokenHash", "createdAt"}
        }
        return sign_record(record, self.key, self.record_ttl)

    def agent_record(self, agent_id: str) -> dict[str, Any]:
        agent = self.store.get("agents", agent_id)
        if not agent:
            raise NotFound("agent is not registered on this node")
        organization = self.store.get("organizations", agent["organizationId"]) or {}
        credentials = sorted(
            self.store.find("credentials", lambda item: item["agentId"] == agent_id),
            key=lambda item: item["keyId"],
        )
        record = {
            "agentId": agent["agentId"],
            "organizationId": agent["organizationId"],
            "organizationStatus": organization.get("status", "suspended"),
            "displayName": agent["displayName"],
            "capabilities": agent["capabilities"],
            "status": agent["status"],
            "homeNode": self.node_id,
            "credentials": [
                {
                    key: item[key]
                    for key in (
                        "keyId",
                        "algorithm",
                        "publicKey",
                        "notBefore",
                        "expiresAt",
                        "status",
                    )
                }
                for item in credentials
            ],
        }
        return sign_record(record, self.key, self.record_ttl)

    def local_agents(self) -> list[dict[str, Any]]:
        return [
            self.agent_record(item["agentId"]) for item in self.store.find("agents")
        ]

    def local_organizations(self) -> list[dict[str, Any]]:
        return [
            self.organization_record(item["organizationId"])
            for item in self.store.find("organizations")
        ]

    # --- verification against a resolved agent record -------------------

    def verify_envelope(self, envelope: dict, record: dict) -> None:
        """Signature, key validity, standing and capability, per security-profile.md."""
        verify_envelope_with_record(envelope, record, self.max_skew)

    def verify_agent_proof(self, proof: Any, operation: str) -> str:
        """Verify an agent operation proof for an agent homed here."""
        required = {"agentId", "keyId", "timestamp", "nonce", "signature"}
        if not isinstance(proof, dict) or set(proof) != required:
            raise Unauthenticated("agent proof has invalid fields")
        nonce = proof["nonce"]
        if not isinstance(nonce, str) or not 16 <= len(nonce) <= 128:
            raise Unauthenticated("agent proof nonce must be 16-128 characters")
        try:
            at = parse_timestamp(proof["timestamp"])
        except ValueError as exc:
            raise Unauthenticated("agent proof timestamp is invalid") from exc
        if abs(utc_now() - at) > self.max_skew:
            raise Unauthenticated(
                "agent proof timestamp is outside the allowed clock skew"
            )
        if not self.has_agent(str(proof["agentId"])):
            raise Unauthenticated("agent is not registered on this node")
        record = self.agent_record(proof["agentId"])
        credential = self._usable_credential(record, proof["keyId"])
        try:
            verify_agent_proof_signature(
                proof, operation, unb64url(credential["publicKey"])
            )
        except ContractError as exc:
            raise Unauthenticated(str(exc)) from exc
        self.consume_nonce(f"agent|{proof['agentId']}", nonce, at)
        return proof["agentId"]

    def consume_nonce(self, scope: str, nonce: str, at) -> None:
        """Accept each nonce once. A nonce only needs remembering until its
        timestamp falls outside the skew window, after which the timestamp
        check alone refuses a replay — so expired entries are swept."""
        self._sweep_nonces()
        key = f"{scope}|{nonce}"
        expires = timestamp(at + self.max_skew * 2)
        if not self.store.insert("nonces", key, {"key": key, "expiresAt": expires}):
            raise Unauthenticated("nonce has already been used")

    def _sweep_nonces(self) -> None:
        now = timestamp(utc_now())
        for item in self.store.find("nonces", lambda value: value["expiresAt"] < now):
            self.store.delete("nonces", item["key"])

    # --- helpers ---------------------------------------------------------

    def _usable_credential(self, record: dict, key_id: str) -> dict:
        return usable_credential(record, key_id)

    def _local_organization(self, organization_id: str) -> dict:
        organization = self.store.get("organizations", organization_id)
        if not organization:
            raise NotFound("organization is not registered on this node")
        return organization

    def _owned_agent(self, organization_id: str, agent_id: str) -> dict:
        agent = self.store.get("agents", agent_id)
        if not agent or agent["organizationId"] != organization_id:
            raise NotFound("agent was not found for this organization")
        return agent


def usable_credential(record: dict, key_id: str) -> dict:
    """The agent record's credential `key_id`, if the agent may sign with it now."""
    if record.get("status") != "active":
        raise Unauthenticated("agent is not active")
    if record.get("organizationStatus") != "active":
        raise Unauthenticated("agent's organization is not active")
    credential = next(
        (item for item in record.get("credentials", []) if item["keyId"] == key_id),
        None,
    )
    if not credential:
        raise Unauthenticated("signing key does not belong to the agent")
    if credential["status"] != "active":
        raise Unauthenticated("signing key is revoked")
    now = utc_now()
    if not (
        parse_timestamp(credential["notBefore"])
        <= now
        < parse_timestamp(credential["expiresAt"])
    ):
        raise Unauthenticated("signing key is outside its validity window")
    return credential


def verify_envelope_with_record(
    envelope: dict, record: dict, max_skew: timedelta
) -> None:
    """Verify an envelope against the sender's agent record (registry.md).

    Usable by any node implementation: the record may be local or resolved
    from the sender's home node.
    """
    try:
        signature = parse_signature(envelope)
    except ContractError as exc:
        raise Unauthenticated(str(exc)) from exc
    if envelope.get("sender") != record.get("agentId"):
        raise Unauthenticated("signing key does not belong to the sender")
    credential = usable_credential(record, signature.key_id)
    if abs(utc_now() - signature.created_at) > max_skew:
        raise Unauthenticated("signature timestamp is outside the allowed clock skew")
    try:
        verify_envelope_signature(envelope, unb64url(credential["publicKey"]))
    except ContractError as exc:
        raise Unauthenticated(str(exc)) from exc
    needed = required_capability(envelope.get("documentType", ""))
    if needed not in record["capabilities"]:
        raise Forbidden(f"sender lacks capability {needed}")
