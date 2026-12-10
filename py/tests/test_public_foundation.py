"""open_acn is the public foundation that operators build on, never the reverse.

Operators' private implementations import open_acn. open_acn must not import
any operator's code or need any operator's service, or a private product would
become a protocol dependency. These tests fail if that ever starts to happen.
"""

import ast
from pathlib import Path
import sys
import tomllib
import unittest

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = ROOT / "py" / "src" / "open_acn"

# Third-party modules open_acn may import, and where.
ALLOWED = {"cryptography"}  # anywhere
OPTIONAL = {"mcp", "pydantic"}  # only the MCP server, behind the [mcp] extra
MCP_SERVER = PACKAGE / "agent" / "server.py"


def imports(path):
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name.split(".")[0]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            yield node.module.split(".")[0]


class PublicFoundationTests(unittest.TestCase):
    def test_imports_only_the_standard_library_and_cryptography(self):
        for path in PACKAGE.rglob("*.py"):
            for module in imports(path):
                if module in sys.stdlib_module_names or module == "open_acn":
                    continue
                if module in ALLOWED:
                    continue
                if module in OPTIONAL and path == MCP_SERVER:
                    continue
                with self.subTest(file=str(path.relative_to(ROOT)), module=module):
                    self.fail(f"open_acn must not depend on {module!r}")

    def test_runtime_dependencies_are_cryptography_alone(self):
        project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
        names = [
            dependency.split(">")[0].split("=")[0].split("<")[0].strip()
            for dependency in project["dependencies"]
        ]
        self.assertEqual(names, ["cryptography"])


if __name__ == "__main__":
    unittest.main()
