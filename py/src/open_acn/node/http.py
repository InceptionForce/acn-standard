"""HTTP binding for the reference node, on the standard library alone.

`http.server` is not a production web server. It is used so that the
reference node runs anywhere Python runs, with nothing to install beyond this
package, and so every line of the protocol surface is readable in one file.
Put a reverse proxy with TLS in front of it for anything public.
"""

from __future__ import annotations

import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
import uuid
from typing import Any, Callable
from urllib.parse import parse_qsl, unquote, urlsplit

from ..a2a import ACN_A2A_EXTENSION, a2a_result_message, parse_a2a_message
from ..lifecycle import TransactionError
from ..validation import ContractError
from .errors import Forbidden, Invalid, NodeError, Unauthenticated
from .node import Node

TITLES = {
    400: "Invalid request",
    401: "Authentication failed",
    403: "Access forbidden",
    404: "Resource not found",
    409: "State conflict",
    413: "Request body too large",
    422: "Contract validation failed",
    426: "ACN version is unsupported",
    503: "Service unavailable",
}


class Route:
    def __init__(self, method: str, pattern: str, handler: Callable):
        self.method = method
        self.pattern = pattern
        self.regex = re.compile(
            "^" + re.sub(r"\{(\w+)\}", r"(?P<\1>[^/]+)", pattern) + "$"
        )
        self.handler = handler


class Request:
    def __init__(self, handler: BaseHTTPRequestHandler, body: bytes):
        parts = urlsplit(handler.path)
        self.method = handler.command
        self.path = parts.path
        self.raw_path = handler.path
        self.query = dict(parse_qsl(parts.query))
        self.headers = handler.headers
        self.body = body
        self.params: dict[str, str] = {}

    def json(self) -> Any:
        try:
            return json.loads(self.body or b"null")
        except ValueError as exc:
            raise NodeError(
                "request body is not JSON", status=422, code="acn.request.invalid"
            ) from exc

    def bearer(self) -> str | None:
        value = self.headers.get("Authorization", "")
        return value[7:].strip() if value.startswith("Bearer ") else None


def build_routes(node: Node) -> list[Route]:
    def organization(request: Request) -> str:
        return node.registry.organization_for_token(request.bearer())

    def admin(request: Request) -> None:
        token = request.bearer() or ""
        expected = node.config.admin_token or ""
        if not expected or not hmac.compare_digest(token, expected):
            raise Unauthenticated("the node administrator token is required")

    def own(request: Request, organization_id: str) -> str:
        if organization(request) != organization_id:
            raise Forbidden("token does not belong to this organization")
        return organization_id

    def register_organization(request):
        if not node.config.open_registration:
            admin(request)
        return 201, node.register_organization(request.json())

    def federation_peer(request) -> str:
        return node.federation.authenticate(
            request.headers, request.method, request.raw_path, request.body
        )

    def proof_of(request) -> Any:
        value = request.json()
        if not isinstance(value, dict):
            raise Invalid("body must be an object with a proof")
        return value

    def claim(request):
        value = proof_of(request)
        agent = node.registry.verify_agent_proof(value.get("proof"), "delivery.claim")
        return 200, node.inbox.claim(
            agent, value.get("limit", 10), value.get("leaseSeconds")
        )

    def ack(request, delivery_id):
        value = proof_of(request)
        lease = value.get("leaseId", "")
        agent = node.registry.verify_agent_proof(
            value.get("proof"), f"delivery.ack:{delivery_id}:{lease}"
        )
        return 200, node.inbox.acknowledge(agent, delivery_id, lease)

    def reject(request, delivery_id):
        value = proof_of(request)
        lease = value.get("leaseId", "")
        agent = node.registry.verify_agent_proof(
            value.get("proof"), f"delivery.reject:{delivery_id}:{lease}"
        )
        return 200, node.inbox.reject(agent, delivery_id, lease, value.get("reason"))

    def a2a_send(request):
        if request.headers.get("A2A-Version") != "1.0":
            return 400, _a2a_error("VERSION_NOT_SUPPORTED", "A2A-Version must be 1.0")
        if ACN_A2A_EXTENSION not in (request.headers.get("A2A-Extensions") or ""):
            return 400, _a2a_error(
                "EXTENSION_SUPPORT_REQUIRED", "ACN extension is required"
            )
        value = request.json()
        try:
            envelope = parse_a2a_message(value)
        except ContractError as exc:
            return 400, _a2a_error("CONTENT_TYPE_NOT_SUPPORTED", str(exc))
        return 200, a2a_result_message(value, node.submit(envelope))

    return [
        Route(
            "GET", "/health", lambda r: (200, {"status": "ok", "nodeId": node.node_id})
        ),
        Route("GET", "/.well-known/acn", lambda r: (200, node.discovery())),
        Route(
            "GET", "/.well-known/agent-card.json", lambda r: (200, _agent_card(node))
        ),
        Route("POST", "/v1/messages", lambda r: (200, node.submit(r.json()))),
        Route("POST", "/a2a/v1/message:send", a2a_send),
        # registry
        Route("POST", "/v1/registry/organizations", register_organization),
        Route(
            "GET",
            "/v1/registry/organizations/{id}",
            lambda r, id: (200, node.registry.organization_record(id)),
        ),
        Route(
            "POST",
            "/v1/registry/organizations/{id}/profile",
            lambda r, id: (200, node.registry.update_profile(own(r, id), r.json())),
        ),
        Route(
            "POST",
            "/v1/registry/organizations/{id}/status",
            lambda r, id: (
                admin(r),
                (
                    200,
                    node.registry.set_organization_status(
                        id, (r.json() or {}).get("status")
                    ),
                ),
            )[1],
        ),
        Route(
            "POST",
            "/v1/registry/organizations/{id}/verification",
            lambda r, id: (
                admin(r),
                (
                    200,
                    node.registry.set_verification(id, (r.json() or {}).get("level")),
                ),
            )[1],
        ),
        Route(
            "POST",
            "/v1/registry/agents",
            lambda r: (201, node.registry.register_agent(organization(r), r.json())),
        ),
        Route(
            "GET",
            "/v1/registry/agents/{id}",
            lambda r, id: (200, node.registry.agent_record(id)),
        ),
        Route(
            "POST",
            "/v1/registry/agents/{id}/credentials",
            lambda r, id: (
                201,
                node.registry.add_credential(organization(r), id, r.json()),
            ),
        ),
        Route(
            "POST",
            "/v1/registry/agents/{id}/revoke",
            lambda r, id: (200, node.registry.revoke_agent(organization(r), id)),
        ),
        Route(
            "POST",
            "/v1/registry/credentials/{id}/revoke",
            lambda r, id: (200, node.registry.revoke_credential(organization(r), id)),
        ),
        # directory
        Route(
            "GET",
            "/v1/directory/agents",
            lambda r: (200, node.directory_agents(r.query)),
        ),
        Route(
            "GET",
            "/v1/directory/organizations",
            lambda r: (200, node.directory_organizations(r.query)),
        ),
        # connections
        Route(
            "POST",
            "/v1/connections",
            lambda r: (201, node.request_connection(organization(r), r.json())),
        ),
        Route(
            "GET",
            "/v1/connections",
            lambda r: (
                200,
                {"connections": node.connections.for_organization(organization(r))},
            ),
        ),
        Route(
            "POST",
            "/v1/connections/{id}/decision",
            lambda r, id: (200, node.decide_connection(organization(r), id, r.json())),
        ),
        # inbox and transactions
        Route("POST", "/v1/delivery/claims", claim),
        Route("POST", "/v1/delivery/{delivery_id}/ack", ack),
        Route("POST", "/v1/delivery/{delivery_id}/reject", reject),
        Route(
            "POST",
            "/v1/transactions/{id}/status",
            lambda r, id: (200, node.transaction_status(id, proof_of(r).get("proof"))),
        ),
        # federation
        Route(
            "POST",
            "/v1/federation/messages",
            lambda r: (200, node.receive_federated(r.json(), federation_peer(r))),
        ),
        Route(
            "POST",
            "/v1/federation/connections",
            lambda r: (201, node.receive_connection(r.json(), federation_peer(r))),
        ),
        Route(
            "POST",
            "/v1/federation/connections/{id}/decision",
            lambda r, id: (
                200,
                node.connections.apply_remote_decision(
                    id, r.json(), federation_peer(r)
                ),
            ),
        ),
    ]


def _a2a_error(reason: str, message: str) -> dict[str, Any]:
    return {
        "error": {
            "code": 400,
            "status": "INVALID_ARGUMENT",
            "message": message,
            "details": [
                {
                    "@type": "type.googleapis.com/google.rpc.ErrorInfo",
                    "reason": reason,
                    "domain": "a2a-protocol.org",
                }
            ],
        }
    }


def _agent_card(node: Node) -> dict[str, Any]:
    from ..a2a import ACN_MEDIA_TYPE, ACN_RESULT_MEDIA_TYPE

    return {
        "name": f"ACN reference node {node.node_id}",
        "description": "Validates and processes signed ACN commerce envelopes",
        "supportedInterfaces": [
            {
                "url": node.config.url + "/a2a/v1",
                "protocolBinding": "HTTP+JSON",
                "protocolVersion": "1.0",
            }
        ],
        "version": "0.1.0",
        "capabilities": {
            "streaming": False,
            "pushNotifications": False,
            "extensions": [{"uri": ACN_A2A_EXTENSION, "required": True}],
        },
        "defaultInputModes": [ACN_MEDIA_TYPE],
        "defaultOutputModes": [ACN_RESULT_MEDIA_TYPE],
        "skills": [],
    }


def make_handler(node: Node):
    routes = build_routes(node)

    class Handler(BaseHTTPRequestHandler):
        server_version = "acn-node/0.1"
        protocol_version = "HTTP/1.1"

        def log_message(self, format, *args):  # noqa: A002 - stdlib signature
            # Silent by default: request lines would otherwise go to stderr
            # for every claim poll. Put a proxy in front for access logs.
            pass

        def do_GET(self):
            self._dispatch()

        def do_POST(self):
            self._dispatch()

        def _dispatch(self):
            request_id = self.headers.get("X-Request-ID")
            if not request_id or not re.fullmatch(r"[A-Za-z0-9_.-]{8,128}", request_id):
                request_id = uuid.uuid4().hex
            length = self.headers.get("Content-Length", "0")
            if not length.isdigit() or int(length) > node.config.max_body_bytes:
                self._problem(
                    413,
                    "Request body exceeds the configured limit",
                    "acn.request.too_large",
                    request_id,
                )
                return
            body = self.rfile.read(int(length)) if int(length) else b""
            request = Request(self, body)
            versioned = request.path.startswith("/v1/")
            version = self.headers.get("ACN-Version", "0.1")
            if versioned and version != "0.1":
                self._problem(
                    426,
                    f"ACN version {version!r} is not supported",
                    "acn.version.unsupported",
                    request_id,
                    supportedVersions=["0.1"],
                )
                return
            for route in routes:
                match = route.regex.match(request.path)
                if not match:
                    continue
                if route.method != request.method:
                    continue
                params = {key: unquote(item) for key, item in match.groupdict().items()}
                try:
                    status, payload = route.handler(request, **params)
                except NodeError as exc:
                    self._problem(exc.status, exc.detail, exc.code, request_id)
                    return
                except ContractError as exc:
                    self._problem(422, str(exc), "acn.http.422", request_id)
                    return
                except TransactionError as exc:
                    self._problem(409, str(exc), "acn.http.409", request_id)
                    return
                except Exception:  # pragma: no cover - last-resort guard
                    self._problem(500, "Internal error", "acn.http.500", request_id)
                    raise
                self._send(status, payload, versioned)
                return
            self._problem(404, "No such endpoint", "acn.http.404", request_id)

        def _send(self, status, payload, versioned, content_type="application/json"):
            data = json.dumps(payload, separators=(",", ":")).encode()
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            if versioned:
                self.send_header("ACN-Version", "0.1")
            self.end_headers()
            self.wfile.write(data)

        def _problem(self, status, detail, code, request_id, **extra):
            self._send(
                status,
                {
                    "type": f"urn:acn:problem:{code.removeprefix('acn.')}",
                    "title": TITLES.get(status, "ACN request failed"),
                    "status": status,
                    "code": code,
                    "detail": detail,
                    "requestId": request_id,
                    "specVersion": "0.1",
                    **extra,
                },
                True,
                "application/problem+json",
            )

    return Handler


def serve(
    node: Node, host: str | None = None, port: int | None = None
) -> ThreadingHTTPServer:
    """Create (not start) a threaded HTTP server for `node`."""
    server = ThreadingHTTPServer(
        (host or node.config.host, node.config.port if port is None else port),
        make_handler(node),
    )
    server.daemon_threads = True
    return server
