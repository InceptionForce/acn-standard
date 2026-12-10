#!/usr/bin/env python3
"""Generate a minimal CycloneDX SBOM for the Python package and the npm SDK.

Both are called open-acn, so every component is identified by a package URL
that names its ecosystem (pkg:pypi/... or pkg:npm/...).
"""

import json
from pathlib import Path
import re
import sys
import tomllib
import uuid

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent
sys.path.insert(0, str(ROOT / "src"))
from open_acn import __version__ as VERSION  # noqa: E402


def component(ecosystem, name, version, kind="library"):
    return {
        "type": kind,
        "name": name,
        "version": version,
        "purl": f"pkg:{ecosystem}/{name}@{version}",
        "bom-ref": f"pkg:{ecosystem}/{name}@{version}",
    }


items = []
project = tomllib.loads((REPO / "pyproject.toml").read_text())["project"]
items.append(component("pypi", project["name"], VERSION, "application"))
dependencies = [*project.get("dependencies", [])]
for optional in project.get("optional-dependencies", {}).values():
    dependencies.extend(optional)
for dependency in dependencies:
    match = re.match(r"([A-Za-z0-9_.-]+)(?:\[[^]]+\])?\s*(.*)", dependency)
    items.append(component("pypi", match.group(1), match.group(2) or "unspecified"))

npm = json.loads((REPO / "npm" / "package.json").read_text())
items.append(component("npm", npm["name"], npm["version"], "application"))
for name, version in npm.get("devDependencies", {}).items():
    items.append(component("npm", name, version))

items = sorted(
    {item["bom-ref"]: item for item in items}.values(), key=lambda item: item["bom-ref"]
)
sbom = {
    "bomFormat": "CycloneDX",
    "specVersion": "1.6",
    "serialNumber": f"urn:uuid:{uuid.uuid4()}",
    "version": 1,
    "metadata": {"component": component("pypi", "open-acn", VERSION, "application")},
    "components": items,
}
output = ROOT / "dist" / "acn-sbom.cdx.json"
output.parent.mkdir(parents=True, exist_ok=True)
output.write_text(json.dumps(sbom, indent=2) + "\n")
print(output)
