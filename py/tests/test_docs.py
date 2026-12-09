"""The documentation is tested like code.

An earlier guide's payload examples drifted from the schemas until none of
them validated. Here every example is compared with the corpus, every link
and anchor must resolve, the getting-started code runs — the agent guide
against a live node — and the signing test vectors are recomputed.
"""

import base64
import contextlib
from datetime import UTC, datetime, timedelta
import hashlib
import io
import json
import os
from pathlib import Path
import re
import socket
import tempfile
import threading
import unittest
from unittest import mock

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from acn_standard import (
    canonical_agent_proof,
    canonical_envelope,
    conformance_directory,
    generate_ed25519_keypair,
    load_scenarios,
)
from acn_standard.capabilities import BUYER_CAPABILITIES, SUPPLIER_CAPABILITIES
from acn_standard.lifecycle import HANDLERS

REPO = Path(__file__).resolve().parents[2]
DOCS = REPO / "docs"
CORPUS = conformance_directory()
MARKDOWN = sorted(
    [
        *REPO.glob("*.md"),
        REPO / "npm" / "README.md",
        REPO / "examples" / "README.md",
        REPO / "sandbox" / "README.md",
        *DOCS.rglob("*.md"),
        *(REPO / "specification").glob("*.md"),
    ]
)


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def anchors(path: Path) -> set[str]:
    """GitHub's heading anchors for a Markdown file."""
    found, seen, fence = set(), {}, False
    for line in read(path).splitlines():
        if line.startswith("```"):
            fence = not fence
        match = None if fence else re.match(r"^#{1,6} (.+)$", line)
        if not match:
            continue
        slug = re.sub(r"[^\w\- ]", "", match.group(1).strip().lower()).replace(" ", "-")
        count = seen.get(slug, 0)
        seen[slug] = count + 1
        found.add(slug if count == 0 else f"{slug}-{count}")
    return found


def links(path: Path):
    text = re.sub(r"```.*?```", "", read(path), flags=re.S)
    return re.findall(r"\]\(((?!https?:|mailto:)[^)\s]+)\)", text)


def blocks(text: str, tag: str):
    return re.findall(
        rf"<!-- docs-test: {tag} -->\n```python\n(.*?)\n```(?:\n\nOutput:\n\n```text\n(.*?)\n```)?",
        text,
        re.S,
    )


def run(code: str, namespace: dict) -> str:
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        exec(compile(code, "<docs>", "exec"), namespace)
    return out.getvalue()


class ReferenceTests(unittest.TestCase):
    DOCUMENTS = read(DOCS / "reference" / "documents.md")

    def test_document_examples_equal_their_fixtures(self):
        examples = re.findall(
            r"<!-- fixture: ([a-z0-9-]+) -->\n```json\n(.*?)\n```", self.DOCUMENTS, re.S
        )
        self.assertEqual(len(examples), len(HANDLERS) + 1)
        for name, block in examples:
            with self.subTest(fixture=name):
                fixture = json.loads((CORPUS / "valid" / f"{name}.json").read_text())
                self.assertEqual(json.loads(block), fixture["document"])

    def test_every_document_type_has_a_section(self):
        for document_type in set(HANDLERS) | {"request_for_quote"}:
            with self.subTest(document_type=document_type):
                self.assertRegex(self.DOCUMENTS, rf"(?m)^## \d+\. `{document_type}`")

    def test_every_scenario_is_listed(self):
        text = read(DOCS / "reference" / "scenarios.md")
        for scenario in load_scenarios():
            with self.subTest(scenario=scenario["id"]):
                self.assertIn(f"| `{scenario['id']}` |", text)


class LinkTests(unittest.TestCase):
    def test_every_relative_link_and_anchor_resolves(self):
        for path in MARKDOWN:
            for target in links(path):
                with self.subTest(file=str(path.relative_to(REPO)), link=target):
                    file, _, anchor = target.partition("#")
                    resolved = (path.parent / file).resolve() if file else path
                    self.assertTrue(resolved.exists(), f"{target} does not exist")
                    if anchor and resolved.suffix == ".md":
                        self.assertIn(
                            anchor, anchors(resolved), f"no heading #{anchor}"
                        )


class GuideTests(unittest.TestCase):
    def test_library_guide_runs_and_prints_what_it_says(self):
        text = read(DOCS / "getting-started" / "library.md")
        found = blocks(text, "run")
        self.assertGreaterEqual(len(found), 4)
        for code, expected in found:
            with self.subTest(block=code.splitlines()[0]):
                output = run(code, {})
                if expected:
                    self.assertEqual(output.strip(), expected.strip())

    def test_agent_guide_trades_against_a_live_node(self):
        from acn_standard.node import Node, NodeConfig
        from acn_standard.node.http import serve

        with socket.socket() as handle:
            handle.bind(("127.0.0.1", 0))
            port = handle.getsockname()[1]
        node = Node(
            NodeConfig(
                node_id="node:docs",
                url=f"http://localhost:{port}",
                port=port,
                key_file=None,
                admin_token="docs-admin-token-0001",
            )
        )
        server = serve(node)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        temporary = Path(tempfile.mkdtemp())
        environments = {}
        for role, capabilities, categories in (
            ("buyer", BUYER_CAPABILITIES, []),
            ("supplier", SUPPLIER_CAPABILITIES, ["construction/roofing"]),
        ):
            organization = f"org:{role}-docs"
            agent, key_id = f"agent:{role}-docs:main", f"key:{role}-docs:1"
            node.register_organization(
                {
                    "organizationId": organization,
                    "displayName": role,
                    "productCategories": categories,
                }
            )
            node.registry.register_agent(
                organization,
                {
                    "agentId": agent,
                    "organizationId": organization,
                    "displayName": role,
                    "capabilities": list(capabilities),
                },
            )
            private, public = generate_ed25519_keypair()
            encode = lambda raw: base64.urlsafe_b64encode(raw).decode().rstrip("=")
            now = datetime.now(UTC)
            node.registry.add_credential(
                organization,
                agent,
                {
                    "keyId": key_id,
                    "algorithm": "Ed25519",
                    "publicKey": encode(public),
                    "notBefore": (now - timedelta(minutes=1)).isoformat(),
                    "expiresAt": (now + timedelta(days=1)).isoformat(),
                },
            )
            (temporary / f"{role}.key").write_text(encode(private))
            environments[role] = {
                "ACN_NODE_URL": node.config.url,
                "ACN_AGENT_ID": agent,
                "ACN_KEY_ID": key_id,
                "ACN_PRIVATE_KEY_FILE": str(temporary / f"{role}.key"),
                "ACN_JOURNAL": str(temporary / f"{role}.db"),
            }
        record = node.connections.create(
            "org:buyer-docs",
            "org:supplier-docs",
            "node:docs",
            "node:docs",
            {
                "buyer": "org:buyer-docs",
                "seller": "org:supplier-docs",
                "capabilities": sorted(
                    set(BUYER_CAPABILITIES) | set(SUPPLIER_CAPABILITIES)
                ),
            },
        )
        node.connections.save(record)
        node.documents.put(
            "connections",
            record["connectionId"],
            node.connections.decide(
                record["connectionId"], "org:supplier-docs", "accepted"
            ),
        )
        text = read(DOCS / "getting-started" / "agent-on-a-node.md")
        steps = re.findall(
            r"<!-- docs-test: (buyer|supplier) -->\n```python\n(.*?)\n```", text, re.S
        )
        self.assertEqual([role for role, _ in steps], ["buyer", "supplier", "buyer"])
        namespaces, outputs = {"buyer": {}, "supplier": {}}, []
        for role, code in steps:
            with mock.patch.dict(os.environ, environments[role]):
                outputs.append(run(code, namespaces[role]))
        self.assertEqual(outputs[0].split()[0], "rfq_open")
        self.assertTrue(outputs[1].strip().endswith("quoted"), outputs[1])
        self.assertEqual(outputs[2].split()[:2], ["quote_accepted", "approved"])
        self.assertIn("ordered", outputs[2])
        self.assertIn("42500.00", outputs[2])


class VectorTests(unittest.TestCase):
    TEXT = read(DOCS / "getting-started" / "other-languages.md")
    KEY = Ed25519PrivateKey.from_private_bytes(bytes(range(32)))

    @staticmethod
    def b64(raw: bytes) -> str:
        return base64.urlsafe_b64encode(raw).decode().rstrip("=")

    def assertPublished(self, value: str):
        self.assertIn(f"`{value}`", self.TEXT)

    def test_signing_vectors_are_correct(self):
        public = self.KEY.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw
        )
        self.assertPublished(self.b64(bytes(range(32))))
        self.assertPublished(self.b64(public))
        rfq = json.loads((CORPUS / "valid" / "request-for-quote.json").read_text())
        canonical = canonical_envelope(rfq)
        self.assertIn(f"{len(canonical)} bytes", self.TEXT)
        self.assertPublished(hashlib.sha256(canonical).hexdigest())
        self.assertPublished(self.b64(self.KEY.sign(canonical)))
        self.assertIn(canonical[:120].decode(), self.TEXT)
        proof = canonical_agent_proof(
            "delivery.claim",
            "agent:company-b:sales",
            "2026-08-15T10:31:00Z",
            "0123456789abcdef0123456789abcdef",
        )
        self.assertPublished(self.b64(self.KEY.sign(proof)))
        body = json.dumps(rfq, separators=(",", ":")).encode()
        digest = hashlib.sha256(body).hexdigest()
        self.assertPublished(digest)
        node_proof = (
            "acn-node-proof-v1\nPOST\n/v1/federation/messages\nnode:accra-1\n"
            f"2026-08-15T10:31:00Z\nfedcba9876543210fedcba9876543210\n{digest}"
        ).encode()
        self.assertPublished(self.b64(self.KEY.sign(node_proof)))


if __name__ == "__main__":
    unittest.main()
