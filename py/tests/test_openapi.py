"""specification/openapi.json against the reference node.

The description is only useful if it is true. These tests fail when a node
route is missing from it (or the reverse), when the file is out of date with
its generator, or when a real response from a node does not match the schema
the description gives for it. The responses come from the full live
conformance run across two federated nodes.
"""

from datetime import UTC, datetime, timedelta
import json
from pathlib import Path
import re
import socket
import subprocess
import sys
import threading
import unittest
from unittest import mock
import uuid
from urllib.parse import quote

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from open_acn import harness
from open_acn.harness import run_node_conformance
from open_acn.node import Node, NodeConfig
from open_acn.node.http import build_routes, serve
from open_acn.sdk import generate_ed25519_keypair, sign_agent_proof

ROOT = Path(__file__).resolve().parents[2]
SPEC = ROOT / "specification" / "openapi.json"
ADMIN = "openapi-admin-token"
METHODS = {"get", "post", "put", "patch", "delete"}

try:
    from jsonschema import Draft202012Validator
    from referencing import Registry, Resource
except ImportError:  # the [test] extra
    Draft202012Validator = None
try:
    from openapi_spec_validator import validate as validate_openapi
except ImportError:  # the [test] extra
    validate_openapi = None


def openapi():
    return json.loads(SPEC.read_text())


def shape(path: str) -> str:
    return re.sub(r"\{[^}]+\}", "{}", path)


def free_port() -> int:
    with socket.socket() as handle:
        handle.bind(("127.0.0.1", 0))
        return handle.getsockname()[1]


class RoutesTests(unittest.TestCase):
    def test_every_node_route_is_described_and_nothing_else(self):
        node = Node(
            NodeConfig(
                node_id="node:openapi", url="http://127.0.0.1:8700", admin_token=ADMIN
            )
        )
        served = {
            (route.method.lower(), shape(route.pattern)) for route in build_routes(node)
        }
        described = {
            (method, shape(path))
            for path, item in openapi()["paths"].items()
            for method in item
            if method in METHODS
        }
        self.assertEqual(served - described, set(), "served but not described")
        self.assertEqual(described - served, set(), "described but not served")

    @unittest.skipIf(validate_openapi is None, "needs openapi-spec-validator")
    def test_the_file_is_a_valid_openapi_3_1_document(self):
        validate_openapi(openapi())

    def test_the_file_is_generated_from_the_current_tool(self):
        result = subprocess.run(
            [
                sys.executable,
                str(ROOT / "py" / "tools" / "build_openapi.py"),
                "--check",
            ],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_every_operation_has_an_id_a_tag_and_a_success_response(self):
        ids = []
        for path, item in openapi()["paths"].items():
            for method, value in item.items():
                with self.subTest(operation=f"{method.upper()} {path}"):
                    ids.append(value["operationId"])
                    self.assertTrue(value["tags"])
                    self.assertTrue(
                        any(code.startswith("2") for code in value["responses"])
                    )
        self.assertEqual(len(ids), len(set(ids)), "operationIds must be unique")


@unittest.skipIf(Draft202012Validator is None, "needs jsonschema (the [test] extra)")
class ResponsesTests(unittest.TestCase):
    """Every response in a live two-node conformance run matches the description."""

    @classmethod
    def setUpClass(cls):
        ports = [free_port(), free_port()]
        cls.servers = []
        for index, port in enumerate(ports):
            peer = ports[1 - index]
            node = Node(
                NodeConfig(
                    node_id=f"node:openapi-{index}",
                    url=f"http://127.0.0.1:{port}",
                    port=port,
                    admin_token=ADMIN,
                    peers=[f"http://127.0.0.1:{peer}"],
                )
            )
            server = serve(node)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            cls.servers.append(server)
        calls = []
        original = harness.Http.call

        def recording(self, method, path, *args, **kwargs):
            status, headers, payload = original(self, method, path, *args, **kwargs)
            calls.append((method, path, status, headers, payload))
            return status, headers, payload

        with mock.patch.object(harness.Http, "call", recording):
            cls.report = run_node_conformance(
                f"http://127.0.0.1:{ports[0]}",
                ADMIN,
                f"http://127.0.0.1:{ports[1]}",
                ADMIN,
            )
            cls.exercise_the_rest(harness.Http(f"http://127.0.0.1:{ports[0]}"))
        cls.calls = calls

    @staticmethod
    def exercise_the_rest(http):
        """Public operations the conformance run does not reach."""
        http.call("GET", "/health")
        http.call("GET", "/.well-known/agent-card.json")
        organization, agent = "org:openapi-extra", "agent:openapi-extra:sales"
        _, _, body = http.call(
            "POST",
            "/v1/registry/organizations",
            {"organizationId": organization, "displayName": "OpenAPI extra"},
            token=ADMIN,
        )
        token = body["organizationToken"]
        org_path = f"/v1/registry/organizations/{quote(organization, safe='')}"
        http.call("GET", org_path)
        http.call("POST", org_path + "/profile", {"country": "GH"}, token=token)
        http.call(
            "POST", org_path + "/verification", {"level": "self-declared"}, token=ADMIN
        )
        http.call("POST", org_path + "/status", {"status": "active"}, token=ADMIN)
        http.call(
            "POST",
            "/v1/registry/agents",
            {
                "agentId": agent,
                "organizationId": organization,
                "displayName": "Sales",
                "capabilities": ["procurement.quotation"],
            },
            token=token,
        )
        private_raw, public_raw = generate_ed25519_keypair()
        now = datetime.now(UTC)
        stamp = lambda moment: moment.strftime("%Y-%m-%dT%H:%M:%SZ")  # noqa: E731
        http.call(
            "POST",
            f"/v1/registry/agents/{quote(agent, safe='')}/credentials",
            {
                "keyId": "key:openapi-extra:1",
                "algorithm": "Ed25519",
                "publicKey": harness._b64(public_raw),
                "notBefore": stamp(now - timedelta(minutes=5)),
                "expiresAt": stamp(now + timedelta(days=1)),
            },
            token=token,
        )
        lease = "lease_00000000000000000000000000000000"
        proof = sign_agent_proof(
            f"delivery.reject:dlv_missing:{lease}",
            agent,
            "key:openapi-extra:1",
            Ed25519PrivateKey.from_private_bytes(private_raw),
            timestamp=stamp(now),
            nonce=uuid.uuid4().hex,
        )
        http.call(
            "POST",
            "/v1/delivery/dlv_missing/reject",
            {"proof": proof, "leaseId": lease},
        )
        http.call(
            "POST",
            "/a2a/v1/message:send",
            {"message": {}},
            headers={"A2A-Version": "0.3", "Content-Type": "application/a2a+json"},
        )
        http.call(
            "POST", f"/v1/registry/agents/{quote(agent, safe='')}/revoke", token=token
        )

    @classmethod
    def tearDownClass(cls):
        for server in cls.servers:
            server.shutdown()
            server.server_close()

    def operation(self, spec, method, path):
        path = path.split("?")[0]
        for template, item in spec["paths"].items():
            pattern = (
                "^"
                + re.sub(
                    r"\{[^}]+\}",
                    "[^/]+",
                    re.escape(template).replace(r"\{", "{").replace(r"\}", "}"),
                )
                + "$"
            )
            if re.match(pattern, path) and method.lower() in item:
                return template, item[method.lower()]
        return None, None

    def test_the_run_was_conformant(self):
        self.assertTrue(self.report.conformant)

    def test_every_response_matches_its_schema(self):
        spec = openapi()
        resource = Resource.opaque(spec)
        registry = Registry().with_resource("urn:open-acn:openapi", resource)
        checked = set()
        for method, path, status, headers, payload in self.calls:
            template, operation = self.operation(spec, method, path)
            label = f"{method} {path} -> {status}"
            with self.subTest(call=label):
                self.assertIsNotNone(operation, f"{label}: not in the description")
                responses = operation["responses"]
                self.assertIn(str(status), responses, f"{label}: status not described")
                response = responses[str(status)]
                if "$ref" in response:
                    response = spec["components"]["responses"][
                        response["$ref"].rsplit("/", 1)[1]
                    ]
                content = response.get("content", {})
                media = (headers.get("Content-Type") or "").split(";")[0]
                self.assertIn(media, content, f"{label}: {media} not described")
                schema = content[media]["schema"]
                if "$ref" in schema:
                    schema = {"$ref": "urn:open-acn:openapi" + schema["$ref"]}
                validator = Draft202012Validator(schema, registry=registry)
                errors = [
                    f"{'/'.join(map(str, error.absolute_path)) or '(root)'}: "
                    f"{error.message}"
                    for error in validator.iter_errors(payload)
                ]
                self.assertEqual(errors, [], label)
                checked.add((method, template))
        # Everything but the three peer-only federation endpoints, which nodes
        # call on each other rather than through the harness.
        public = {
            (method.upper(), path)
            for path, item in spec["paths"].items()
            for method in item
            if not path.startswith("/v1/federation/")
        }
        self.assertEqual(public - checked, set(), "operations no response exercised")


if __name__ == "__main__":
    unittest.main()
