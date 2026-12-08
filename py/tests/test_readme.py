"""The README is the reference implementers read, so it is tested like code.

The previous guide's payload examples drifted from the schemas until none of
them validated. These checks make that drift a test failure instead.
"""

import json
from pathlib import Path
import re
import unittest

from acn_standard import conformance_directory, load_scenarios
from acn_standard.lifecycle import HANDLERS

REPO = Path(__file__).resolve().parents[2]
README = (REPO / "README.md").read_text(encoding="utf-8")
CORPUS = conformance_directory()


class ReadmeTests(unittest.TestCase):
    def test_document_examples_equal_their_fixtures(self):
        examples = re.findall(
            r"<!-- fixture: ([a-z0-9-]+) -->\n```json\n(.*?)\n```", README, re.S
        )
        self.assertEqual(len(examples), len(HANDLERS) + 1)
        for name, block in examples:
            with self.subTest(fixture=name):
                fixture = json.loads((CORPUS / "valid" / f"{name}.json").read_text())
                self.assertEqual(json.loads(block), fixture["document"])

    def test_every_document_type_has_a_section(self):
        for document_type in set(HANDLERS) | {"request_for_quote"}:
            with self.subTest(document_type=document_type):
                self.assertRegex(README, rf"### \d+\. `{document_type}`")

    def test_every_scenario_is_listed(self):
        for scenario in load_scenarios():
            with self.subTest(scenario=scenario["id"]):
                self.assertIn(f"| `{scenario['id']}` |", README)

    def test_relative_links_resolve(self):
        for target in re.findall(r"\]\(((?!https?:|#)[^)\s]+)\)", README):
            with self.subTest(link=target):
                self.assertTrue((REPO / target.split("#")[0]).exists(), target)


if __name__ == "__main__":
    unittest.main()
