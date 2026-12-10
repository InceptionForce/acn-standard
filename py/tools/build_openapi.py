"""Build specification/openapi.json, the OpenAPI 3.1 description of the node API.

The description is generated so that the envelope and problem schemas come
straight from the JSON Schemas in the package, and so tests can check it
against the reference node's routes and real responses. Edit this file, not
the JSON, then run:

    python py/tools/build_openapi.py          # write
    python py/tools/build_openapi.py --check  # fail if the file is out of date
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
SCHEMAS = ROOT / "py" / "src" / "open_acn" / "schemas"
OUTPUT = ROOT / "specification" / "openapi.json"


def json_schema(relative: str) -> dict:
    value = json.loads((SCHEMAS / relative).read_text())
    value.pop("$schema", None)
    return value


def ref(name: str) -> dict:
    return {"$ref": f"#/components/schemas/{name}"}


def string(pattern: str | None = None, **extra) -> dict:
    value = {"type": "string", **extra}
    if pattern:
        value["pattern"] = pattern
    return value


def obj(required: list[str], properties: dict, *, open_: bool = True, **extra):
    """An object schema. Records stay open: a node may add fields."""
    value = {"type": "object", "required": required, "properties": properties}
    if not open_:
        value["additionalProperties"] = False
    value.update(extra)
    return value


def array(items: dict) -> dict:
    return {"type": "array", "items": items}


ORGANIZATION_ID = string(r"^org:[A-Za-z0-9._-]{3,120}$", examples=["org:company-a"])
AGENT_ID = string(
    r"^agent:[A-Za-z0-9._:-]{3,240}$", examples=["agent:company-a:procurement"]
)
KEY_ID = string(r"^key:[A-Za-z0-9._:-]{3,240}$", examples=["key:company-a:2026-01"])
NODE_ID = string(r"^node:[a-z0-9][a-z0-9._-]{1,118}$", examples=["node:accra-1"])
TIMESTAMP = string(format="date-time")
BASE64URL = string(r"^[A-Za-z0-9_-]+$", description="Unpadded base64url")
COUNTRY = string(r"^[A-Z]{2}$", description="ISO 3166-1 alpha-2")
CATEGORIES = array(string(examples=["construction/roofing"]))
CAPABILITIES = array(string(examples=["procurement.rfq"]))

SCHEMA_COMPONENTS = {
    "Envelope": json_schema("common/envelope.schema.json"),
    "Problem": json_schema("common/problem.schema.json"),
    "NodeKey": obj(
        ["keyId", "algorithm", "publicKey"],
        {"keyId": string(), "algorithm": {"const": "Ed25519"}, "publicKey": BASE64URL},
    ),
    "NodeProof": obj(
        ["nodeId", "keyId", "createdAt", "signature"],
        {
            "nodeId": NODE_ID,
            "keyId": string(),
            "createdAt": TIMESTAMP,
            "signature": BASE64URL,
        },
        description="The home node's signature over the record "
        "(specification/registry.md).",
    ),
    "AgentProof": obj(
        ["agentId", "keyId", "timestamp", "nonce", "signature"],
        {
            "agentId": AGENT_ID,
            "keyId": KEY_ID,
            "timestamp": TIMESTAMP,
            "nonce": string(),
            "signature": BASE64URL,
        },
        description="Signed by the agent for one operation, such as "
        "`delivery.claim` (docs/reference/security.md#agent-operation-proofs).",
    ),
    "Discovery": obj(
        [
            "nodeId",
            "nodeUrl",
            "nodeKeys",
            "supportedVersions",
            "defaultVersion",
            "profiles",
            "messageEndpoint",
            "documentTypes",
        ],
        {
            "network": string(examples=["Open Agentic Commerce Network"]),
            "nodeId": NODE_ID,
            "nodeUrl": string(format="uri"),
            "nodeKeys": array(ref("NodeKey")),
            "supportedVersions": array(string()),
            "defaultVersion": string(),
            "profiles": array(
                {
                    "enum": [
                        "document",
                        "transaction-execution",
                        "registry",
                        "directory",
                        "connections",
                        "inbox",
                        "federation",
                    ]
                }
            ),
            "transports": array(string()),
            "securityProfiles": array(string()),
            "messageEndpoint": string(),
            "documentTypes": array(string()),
            "maxCounteroffers": {"type": "integer", "minimum": 0},
            "registration": obj(["open"], {"open": {"type": "boolean"}}),
            "federation": obj(
                ["peers"],
                {
                    "peers": array(
                        obj(["nodeId", "url"], {"nodeId": NODE_ID, "url": string()})
                    )
                },
            ),
        },
    ),
    "SubmissionResult": obj(
        ["transaction_id", "message_id", "status", "duplicate"],
        {
            "transaction_id": string(),
            "message_id": string(),
            "status": string(description="Transaction status after the document"),
            "duplicate": {
                "type": "boolean",
                "description": "true when this was an identical retry",
            },
        },
    ),
    "OrganizationRegistration": obj(
        ["organizationId", "displayName"],
        {
            "organizationId": ORGANIZATION_ID,
            "displayName": string(minLength=1, maxLength=200),
            "country": COUNTRY,
            "description": string(maxLength=1000),
            "productCategories": CATEGORIES,
        },
        open_=False,
    ),
    "ProfileUpdate": obj(
        [],
        {
            "displayName": string(minLength=1, maxLength=200),
            "country": COUNTRY,
            "description": string(maxLength=1000),
            "productCategories": CATEGORIES,
        },
        open_=False,
        minProperties=1,
    ),
    "OrganizationRecord": obj(
        [
            "organizationId",
            "displayName",
            "status",
            "homeNode",
            "productCategories",
            "verification",
            "validUntil",
            "nodeProof",
        ],
        {
            "organizationId": ORGANIZATION_ID,
            "displayName": string(),
            "status": {"enum": ["active", "suspended"]},
            "homeNode": NODE_ID,
            "productCategories": CATEGORIES,
            "verification": obj(
                ["level"],
                {"level": {"enum": ["none", "self-declared", "node-verified"]}},
            ),
            "country": COUNTRY,
            "description": string(),
            "validUntil": TIMESTAMP,
            "nodeProof": ref("NodeProof"),
        },
        description="Signed by its home node; verify before trusting.",
    ),
    "OrganizationRegistered": obj(
        ["organization", "organizationToken"],
        {
            "organization": ref("OrganizationRecord"),
            "organizationToken": string(
                description="The organization's bearer token. Shown once."
            ),
        },
    ),
    "AgentRegistration": obj(
        ["agentId", "organizationId", "displayName", "capabilities"],
        {
            "agentId": AGENT_ID,
            "organizationId": ORGANIZATION_ID,
            "displayName": string(minLength=1, maxLength=200),
            "capabilities": CAPABILITIES,
        },
    ),
    "CredentialRegistration": obj(
        ["keyId", "algorithm", "publicKey", "notBefore", "expiresAt"],
        {
            "keyId": KEY_ID,
            "algorithm": {"const": "Ed25519"},
            "publicKey": {**BASE64URL, "description": "Raw 32-byte public key"},
            "notBefore": TIMESTAMP,
            "expiresAt": TIMESTAMP,
        },
    ),
    "Credential": obj(
        ["keyId", "algorithm", "publicKey", "notBefore", "expiresAt", "status"],
        {
            "keyId": KEY_ID,
            "algorithm": {"const": "Ed25519"},
            "publicKey": BASE64URL,
            "notBefore": TIMESTAMP,
            "expiresAt": TIMESTAMP,
            "status": {"enum": ["active", "revoked"]},
        },
    ),
    "AgentRecord": obj(
        [
            "agentId",
            "organizationId",
            "organizationStatus",
            "displayName",
            "capabilities",
            "status",
            "homeNode",
            "credentials",
            "validUntil",
            "nodeProof",
        ],
        {
            "agentId": AGENT_ID,
            "organizationId": ORGANIZATION_ID,
            "organizationStatus": {"enum": ["active", "suspended"]},
            "displayName": string(),
            "capabilities": CAPABILITIES,
            "status": {"enum": ["active", "revoked"]},
            "homeNode": NODE_ID,
            "credentials": array(ref("Credential")),
            "validUntil": TIMESTAMP,
            "nodeProof": ref("NodeProof"),
        },
        description="Signed by its home node; verify before trusting.",
    ),
    "DirectoryAgents": obj(
        ["agents", "nodes", "unreachableNodes"],
        {
            "agents": array(ref("AgentRecord")),
            "nodes": array(NODE_ID),
            "unreachableNodes": array(NODE_ID),
        },
    ),
    "DirectoryOrganizations": obj(
        ["organizations", "nodes", "unreachableNodes"],
        {
            "organizations": array(ref("OrganizationRecord")),
            "nodes": array(NODE_ID),
            "unreachableNodes": array(NODE_ID),
        },
    ),
    "ConnectionRequest": obj(
        ["buyer", "seller", "capabilities"],
        {
            "buyer": ORGANIZATION_ID,
            "seller": ORGANIZATION_ID,
            "capabilities": CAPABILITIES,
            "productCategories": CATEGORIES,
            "expiresInDays": {"type": "integer", "minimum": 1},
        },
    ),
    "ConnectionDecision": obj(
        ["decision"],
        {
            "decision": {"enum": ["accepted", "rejected", "revoked"]},
            "reason": string(),
        },
    ),
    "FederatedConnectionDecision": obj(
        ["decision", "decidedBy"],
        {
            "decision": {"enum": ["accepted", "rejected", "revoked"]},
            "decidedBy": ORGANIZATION_ID,
            "reason": string(),
        },
    ),
    "Connection": obj(
        [
            "connectionId",
            "buyer",
            "seller",
            "buyerNode",
            "sellerNode",
            "capabilities",
            "productCategories",
            "status",
            "createdAt",
            "expiresAt",
        ],
        {
            "connectionId": string(),
            "buyer": ORGANIZATION_ID,
            "seller": ORGANIZATION_ID,
            "buyerNode": NODE_ID,
            "sellerNode": NODE_ID,
            "capabilities": CAPABILITIES,
            "productCategories": CATEGORIES,
            "status": {
                "enum": ["pending", "accepted", "rejected", "revoked", "expired"]
            },
            "createdAt": TIMESTAMP,
            "expiresAt": TIMESTAMP,
            "decidedBy": ORGANIZATION_ID,
            "updatedAt": TIMESTAMP,
            "reason": string(),
        },
    ),
    "ConnectionList": obj(["connections"], {"connections": array(ref("Connection"))}),
    "ClaimRequest": obj(
        ["proof"],
        {
            "proof": ref("AgentProof"),
            "limit": {"type": "integer", "minimum": 1, "maximum": 100, "default": 10},
            "leaseSeconds": {"type": "integer", "minimum": 1, "maximum": 300},
        },
        description="`proof` is signed for operation `delivery.claim`.",
    ),
    "Delivery": obj(
        [
            "deliveryId",
            "messageId",
            "transactionId",
            "leaseId",
            "leaseUntil",
            "attempt",
            "envelope",
        ],
        {
            "deliveryId": string(),
            "messageId": string(),
            "transactionId": string(),
            "leaseId": string(),
            "leaseUntil": TIMESTAMP,
            "attempt": {"type": "integer", "minimum": 1},
            "envelope": ref("Envelope"),
        },
    ),
    "ClaimResponse": obj(["deliveries"], {"deliveries": array(ref("Delivery"))}),
    "AckRequest": obj(
        ["proof", "leaseId"],
        {"proof": ref("AgentProof"), "leaseId": string()},
        description="`proof` is signed for `delivery.ack:<deliveryId>:<leaseId>`.",
    ),
    "RejectRequest": obj(
        ["proof", "leaseId"],
        {"proof": ref("AgentProof"), "leaseId": string(), "reason": string()},
        description="`proof` is signed for `delivery.reject:<deliveryId>:<leaseId>`.",
    ),
    "DeliveryOutcome": obj(
        ["deliveryId", "status"],
        {
            "deliveryId": string(),
            "status": {"enum": ["acknowledged", "pending"]},
            "duplicate": {"type": "boolean"},
        },
    ),
    "TransactionStatusRequest": obj(
        ["proof"],
        {"proof": ref("AgentProof")},
        description="`proof` is signed for `transaction.read:<transactionId>`.",
    ),
    "TransactionStatus": obj(
        [
            "transactionId",
            "buyer",
            "supplier",
            "status",
            "negotiationRound",
            "messageIds",
        ],
        {
            "transactionId": string(),
            "buyer": AGENT_ID,
            "supplier": AGENT_ID,
            "currency": string(),
            "status": string(),
            "negotiationRound": {"type": "integer", "minimum": 0},
            "fulfillmentStatus": {"type": ["string", "null"]},
            "paymentStatus": {"type": ["string", "null"]},
            "settlementStatus": {"type": ["string", "null"]},
            "disputeStatus": {"type": ["string", "null"]},
            "returnStatus": {"type": ["string", "null"]},
            "messageIds": array(string()),
        },
    ),
    "A2AMessage": obj(
        ["message"],
        {
            "message": obj(
                ["messageId", "role", "parts"],
                {
                    "messageId": string(),
                    "contextId": string(),
                    "role": string(),
                    "parts": array(
                        obj(["mediaType", "data"], {"mediaType": string(), "data": {}})
                    ),
                    "extensions": array(string()),
                    "metadata": {"type": "object"},
                },
            )
        },
        description="An A2A 1.0 message carrying one ACN envelope "
        "(specification/a2a-binding.md).",
    ),
    "A2AError": obj(["error"], {"error": {"type": "object"}}),
    "Health": obj(["status", "nodeId"], {"status": {"const": "ok"}, "nodeId": NODE_ID}),
}

PROBLEMS = {
    "400": "Invalid request",
    "401": "Authentication failed: missing or wrong token, bad signature or proof",
    "403": "Authenticated but not allowed",
    "404": "No such resource",
    "409": "Conflicts with current state",
    "413": "Request body too large",
    "422": "Request or document invalid",
    "426": "Unsupported ACN-Version",
    "503": "A peer node could not be reached; nothing was committed",
}


def problem(code: str) -> dict:
    return {"$ref": f"#/components/responses/Problem{code}"}


def body(schema: str, content_type: str = "application/json") -> dict:
    return {"required": True, "content": {content_type: {"schema": ref(schema)}}}


def ok(schema: str, description: str, status: str = "200") -> dict:
    return {
        status: {
            "description": description,
            "content": {"application/json": {"schema": ref(schema)}},
        }
    }


def operation(
    operation_id: str,
    summary: str,
    tag: str,
    responses: dict,
    *,
    errors: tuple[str, ...] = (),
    security: list | None = None,
    request: dict | None = None,
    description: str | None = None,
    parameters: list | None = None,
) -> dict:
    value = {"operationId": operation_id, "summary": summary, "tags": [tag]}
    if description:
        value["description"] = description
    if parameters:
        value["parameters"] = parameters
    if request:
        value["requestBody"] = request
    value["security"] = security if security is not None else []
    value["responses"] = {**responses, **{code: problem(code) for code in errors}}
    return value


def path_param(name: str, description: str, example: str) -> dict:
    return {
        "name": name,
        "in": "path",
        "required": True,
        "description": description + " Percent-encode the colons.",
        "schema": {"type": "string"},
        "example": example,
    }


def query(name: str, description: str, **schema) -> dict:
    return {
        "name": name,
        "in": "query",
        "required": False,
        "description": description,
        "schema": {"type": "string", **schema},
    }


ADMIN = [{"adminToken": []}]
ORGANIZATION = [{"organizationToken": []}]
PEER = [{"nodeProof": []}]
ORG_PARAM = path_param(
    "organizationId", "The organization's identifier.", "org:company-a"
)
AGENT_PARAM = path_param(
    "agentId", "The agent's identifier.", "agent:company-a:procurement"
)
CONNECTION_PARAM = path_param(
    "connectionId", "The connection's identifier.", "connection:9f3c"
)
DELIVERY_PARAM = path_param("deliveryId", "The delivery's identifier.", "dlv_5f94")
SCOPE = query(
    "scope",
    "`local` (default): records homed on this node. `network`: also ask every "
    "peer and merge records whose signatures verify.",
    enum=["local", "network"],
)


def paths() -> dict:
    return {
        "/health": {
            "get": operation(
                "health", "Liveness", "Node", ok("Health", "The node is up")
            )
        },
        "/.well-known/acn": {
            "get": operation(
                "discovery",
                "Discovery: node id, keys, profiles and versions",
                "Node",
                ok("Discovery", "What this node is and serves"),
            )
        },
        "/.well-known/agent-card.json": {
            "get": operation(
                "agentCard",
                "A2A Agent Card",
                "A2A",
                {
                    "200": {
                        "description": "The node's A2A 1.0 Agent Card",
                        "content": {"application/json": {"schema": {"type": "object"}}},
                    }
                },
            )
        },
        "/v1/messages": {
            "post": operation(
                "submitMessage",
                "Submit a signed document",
                "Messages",
                {
                    **ok("SubmissionResult", "Accepted, or an identical retry"),
                    **ok(
                        "SubmissionResult",
                        "Accepted (some nodes, such as ACN Cloud, answer 202)",
                        "202",
                    ),
                },
                errors=("401", "403", "409", "413", "422", "426", "503"),
                request=body("Envelope"),
                description="The sender must be homed on this node and the "
                "envelope signed with one of its active keys. When the "
                "recipient is homed on a peer, the node forwards the document "
                "and commits only once the peer has accepted it. Retry 503 "
                "with the identical envelope; never retry 409 or 422 unchanged.",
            )
        },
        "/a2a/v1/message:send": {
            "post": operation(
                "a2aSend",
                "Submit a signed document inside an A2A 1.0 message",
                "A2A",
                {
                    "200": {
                        "description": "An A2A message carrying the ACN result",
                        "content": {"application/json": {"schema": ref("A2AMessage")}},
                    },
                    "400": {
                        "description": "A2A error: version, extension or content type",
                        "content": {"application/json": {"schema": ref("A2AError")}},
                    },
                },
                errors=("401", "403", "409", "422"),
                request=body("A2AMessage", "application/a2a+json"),
                parameters=[
                    {
                        "name": "A2A-Version",
                        "in": "header",
                        "required": True,
                        "schema": {"const": "1.0"},
                    },
                    {
                        "name": "A2A-Extensions",
                        "in": "header",
                        "required": True,
                        "schema": {
                            "type": "string",
                            "examples": [
                                "https://spec.agentcommerce.network/extensions/commerce/v0.1"
                            ],
                        },
                    },
                ],
            )
        },
        "/v1/registry/organizations": {
            "post": operation(
                "registerOrganization",
                "Register an organization (recommended interface)",
                "Registry",
                ok(
                    "OrganizationRegistered",
                    "Registered; the token is shown once",
                    "201",
                ),
                errors=("401", "409", "422"),
                security=ADMIN + [{}],
                request=body("OrganizationRegistration"),
                description="Needs the node administrator token unless the node "
                "has open registration (`registration.open` in discovery).",
            )
        },
        "/v1/registry/organizations/{organizationId}": {
            "get": operation(
                "getOrganization",
                "Signed organization record",
                "Registry",
                ok("OrganizationRecord", "The signed record"),
                errors=("404",),
                parameters=[ORG_PARAM],
            )
        },
        "/v1/registry/organizations/{organizationId}/profile": {
            "post": operation(
                "updateProfile",
                "Update the organization's public profile (recommended interface)",
                "Registry",
                ok("OrganizationRecord", "The updated signed record"),
                errors=("401", "403", "404", "422"),
                security=ORGANIZATION,
                request=body("ProfileUpdate"),
                parameters=[ORG_PARAM],
            )
        },
        "/v1/registry/organizations/{organizationId}/status": {
            "post": operation(
                "setOrganizationStatus",
                "Suspend or reactivate an organization (recommended interface)",
                "Registry",
                ok("OrganizationRecord", "The updated signed record"),
                errors=("401", "404", "422"),
                security=ADMIN,
                request={
                    "required": True,
                    "content": {
                        "application/json": {
                            "schema": obj(
                                ["status"],
                                {"status": {"enum": ["active", "suspended"]}},
                            )
                        }
                    },
                },
                parameters=[ORG_PARAM],
            )
        },
        "/v1/registry/organizations/{organizationId}/verification": {
            "post": operation(
                "setVerification",
                "Set an organization's verification level (recommended interface)",
                "Registry",
                ok("OrganizationRecord", "The updated signed record"),
                errors=("401", "404", "422"),
                security=ADMIN,
                request={
                    "required": True,
                    "content": {
                        "application/json": {
                            "schema": obj(
                                ["level"],
                                {
                                    "level": {
                                        "enum": [
                                            "none",
                                            "self-declared",
                                            "node-verified",
                                        ]
                                    }
                                },
                            )
                        }
                    },
                },
                description="How a node verifies a business is its own choice; "
                "the standard only carries the result.",
                parameters=[ORG_PARAM],
            )
        },
        "/v1/registry/agents": {
            "post": operation(
                "registerAgent",
                "Register an agent (recommended interface)",
                "Registry",
                ok("AgentRecord", "The signed agent record", "201"),
                errors=("401", "403", "409", "422"),
                security=ORGANIZATION,
                request=body("AgentRegistration"),
            )
        },
        "/v1/registry/agents/{agentId}": {
            "get": operation(
                "getAgent",
                "Signed agent record with its public keys",
                "Registry",
                ok("AgentRecord", "The signed record"),
                errors=("404",),
                parameters=[AGENT_PARAM],
            )
        },
        "/v1/registry/agents/{agentId}/credentials": {
            "post": operation(
                "addCredential",
                "Add a public key to an agent (recommended interface)",
                "Registry",
                ok("AgentRecord", "The updated signed agent record", "201"),
                errors=("401", "403", "404", "409", "422"),
                security=ORGANIZATION,
                request=body("CredentialRegistration"),
                description="Generate the key pair yourself; only the public "
                "key is sent.",
                parameters=[AGENT_PARAM],
            )
        },
        "/v1/registry/agents/{agentId}/revoke": {
            "post": operation(
                "revokeAgent",
                "Revoke an agent (recommended interface)",
                "Registry",
                ok("AgentRecord", "The updated signed agent record"),
                errors=("401", "403", "404"),
                security=ORGANIZATION,
                parameters=[AGENT_PARAM],
            )
        },
        "/v1/registry/credentials/{keyId}/revoke": {
            "post": operation(
                "revokeCredential",
                "Revoke a key (recommended interface)",
                "Registry",
                ok("AgentRecord", "The updated signed agent record"),
                errors=("401", "403", "404"),
                security=ORGANIZATION,
                parameters=[
                    path_param(
                        "keyId", "The key's identifier.", "key:company-a:2026-01"
                    )
                ],
            )
        },
        "/v1/directory/agents": {
            "get": operation(
                "findAgents",
                "Find agents",
                "Directory",
                ok("DirectoryAgents", "Matching signed agent records, unranked"),
                errors=("422",),
                parameters=[
                    query("capability", "Holds this capability"),
                    query("organizationId", "Belongs to this organization"),
                    query("q", "Free text"),
                    SCOPE,
                ],
            )
        },
        "/v1/directory/organizations": {
            "get": operation(
                "findOrganizations",
                "Find organizations",
                "Directory",
                ok(
                    "DirectoryOrganizations",
                    "Matching signed organization records, unranked",
                ),
                errors=("422",),
                parameters=[
                    query("category", "Sells in this product category"),
                    query("country", "ISO 3166-1 alpha-2 country"),
                    query("q", "Free text"),
                    SCOPE,
                ],
            )
        },
        "/v1/connections": {
            "post": operation(
                "requestConnection",
                "Request a trading connection (buyer)",
                "Connections",
                ok("Connection", "The pending connection", "201"),
                errors=("401", "403", "409", "422", "503"),
                security=ORGANIZATION,
                request=body("ConnectionRequest"),
                description="The seller may be homed on any peer node; the "
                "request is forwarded to it.",
            ),
            "get": operation(
                "listConnections",
                "List the organization's connections, newest first",
                "Connections",
                ok("ConnectionList", "The organization's connections"),
                errors=("401",),
                security=ORGANIZATION,
            ),
        },
        "/v1/connections/{connectionId}/decision": {
            "post": operation(
                "decideConnection",
                "Accept, reject or revoke a connection",
                "Connections",
                ok("Connection", "The connection after the decision"),
                errors=("401", "403", "404", "409", "422", "503"),
                security=ORGANIZATION,
                request=body("ConnectionDecision"),
                description="Only the seller accepts or rejects a pending "
                "request; either party revokes.",
                parameters=[CONNECTION_PARAM],
            )
        },
        "/v1/delivery/claims": {
            "post": operation(
                "claimDeliveries",
                "Lease inbound deliveries",
                "Inbox",
                ok("ClaimResponse", "Leased deliveries, possibly none"),
                errors=("401", "422"),
                request=body("ClaimRequest"),
                description="Delivery is at-least-once: an expired lease returns "
                "the delivery to the queue. Process by messageId.",
            )
        },
        "/v1/delivery/{deliveryId}/ack": {
            "post": operation(
                "acknowledgeDelivery",
                "Complete a delivery",
                "Inbox",
                ok("DeliveryOutcome", "Acknowledged"),
                errors=("401", "404", "409", "422"),
                request=body("AckRequest"),
                parameters=[DELIVERY_PARAM],
            )
        },
        "/v1/delivery/{deliveryId}/reject": {
            "post": operation(
                "rejectDelivery",
                "Return a delivery to the queue",
                "Inbox",
                ok("DeliveryOutcome", "Back in the queue"),
                errors=("401", "404", "409", "422"),
                request=body("RejectRequest"),
                parameters=[DELIVERY_PARAM],
            )
        },
        "/v1/transactions/{transactionId}/status": {
            "post": operation(
                "transactionStatus",
                "Read a transaction as one of its participants",
                "Inbox",
                ok("TransactionStatus", "The transaction's state"),
                errors=("401", "403", "404", "422"),
                request=body("TransactionStatusRequest"),
                description="In a federated transaction both home nodes return "
                "the same answer.",
                parameters=[
                    path_param(
                        "transactionId",
                        "The transaction's identifier.",
                        "txn_purchase0001",
                    )
                ],
            )
        },
        "/v1/federation/messages": {
            "post": operation(
                "federationMessage",
                "A peer forwards a document",
                "Federation",
                ok("SubmissionResult", "Accepted by this node"),
                errors=("401", "403", "409", "422"),
                security=PEER,
                request=body("Envelope"),
                description="Sent only by peer nodes. The receiver checks the "
                "node proof, that the sender is homed on the forwarding node, "
                "the envelope signature against that node's record, and "
                "authorization against its own copy of the connection.",
            )
        },
        "/v1/federation/connections": {
            "post": operation(
                "federationConnection",
                "A peer forwards a new connection request",
                "Federation",
                ok("Connection", "Recorded", "201"),
                errors=("401", "403", "409", "422"),
                security=PEER,
                request=body("Connection"),
            )
        },
        "/v1/federation/connections/{connectionId}/decision": {
            "post": operation(
                "federationConnectionDecision",
                "A peer forwards a connection decision",
                "Federation",
                ok("Connection", "The connection after the decision"),
                errors=("401", "403", "404", "409", "422"),
                security=PEER,
                request=body("FederatedConnectionDecision"),
                parameters=[CONNECTION_PARAM],
            )
        },
    }


def document() -> dict:
    return {
        "openapi": "3.1.0",
        "jsonSchemaDialect": "https://json-schema.org/draft/2020-12/schema",
        "info": {
            "title": "Open ACN node API",
            "version": "0.1",
            "summary": "The HTTP interface every Open ACN node serves.",
            "description": (
                "The node API of the Open Agentic Commerce Network, wire "
                "version 0.1. Operations marked *recommended interface* are "
                "node administration: nodes should offer them so tools work "
                "everywhere, but may register organizations and agents in "
                "their own way. Everything else is normative. The normative "
                "text is in `specification/`; where this description and the "
                "specification differ, the specification wins.\n\n"
                "Every `/v1` request may send `ACN-Version: 0.1` (the default); "
                "any other value is refused with 426. Every `/v1` response "
                "carries `ACN-Version`. Errors are `application/problem+json`. "
                "Agents prove who they are with a signed envelope or an agent "
                "proof in the body; nodes with the `ACN-Node-Proof` header.\n\n"
                "Generated by `py/tools/build_openapi.py`."
            ),
            "license": {"name": "Apache 2.0", "identifier": "Apache-2.0"},
        },
        "servers": [
            {"url": "http://127.0.0.1:8700", "description": "A local acn-node"}
        ],
        "tags": [
            {"name": "Node", "description": "Liveness and discovery"},
            {"name": "Messages", "description": "Submitting documents"},
            {"name": "Registry", "description": "Organizations, agents and keys"},
            {"name": "Directory", "description": "Finding agents and organizations"},
            {"name": "Connections", "description": "Who may trade with whom"},
            {"name": "Inbox", "description": "Receiving documents; reading state"},
            {"name": "Federation", "description": "Node-to-node; peers only"},
            {"name": "A2A", "description": "The A2A 1.0 binding"},
        ],
        "paths": paths(),
        "components": {
            "schemas": SCHEMA_COMPONENTS,
            "responses": {
                f"Problem{code}": {
                    "description": text,
                    "content": {"application/problem+json": {"schema": ref("Problem")}},
                }
                for code, text in PROBLEMS.items()
            },
            "securitySchemes": {
                "adminToken": {
                    "type": "http",
                    "scheme": "bearer",
                    "description": "The node administrator token "
                    "(ACN_NODE_ADMIN_TOKEN on the reference node).",
                },
                "organizationToken": {
                    "type": "http",
                    "scheme": "bearer",
                    "description": "The organizationToken returned at registration.",
                },
                "nodeProof": {
                    "type": "apiKey",
                    "in": "header",
                    "name": "ACN-Node-Proof",
                    "description": "A peer node's signature over the request "
                    "(specification/federation.md).",
                },
            },
        },
    }


def render() -> str:
    return json.dumps(document(), indent=2, ensure_ascii=False) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    text = render()
    if args.check:
        if not OUTPUT.exists() or OUTPUT.read_text() != text:
            print(
                f"{OUTPUT.relative_to(ROOT)} is out of date; run {Path(__file__).name}"
            )
            return 1
        print(f"{OUTPUT.relative_to(ROOT)} is up to date")
        return 0
    OUTPUT.write_text(text)
    print(f"wrote {OUTPUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
