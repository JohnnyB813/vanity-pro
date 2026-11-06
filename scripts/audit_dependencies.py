"""Audit dependencies after checking the reviewed public-arithmetic exception.

RUSTSEC-2026-0387 requires secret integer operands. The pinned k256 field
implementation is used only on public search data. Any change to the reviewed
boundary, enabled features, or affected dependency graph requires fresh triage.
"""

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tomllib


ROOT = Path(__file__).resolve().parents[1]
ADVISORY = "RUSTSEC-2026-0387"
POLICY = "packaging/public-arithmetic-audit.json"
REVIEWED_FILES = {
    "src/backend/public_batch.rs", "src/backend/cpu.rs", "src/backend/mod.rs",
    "src/crypto.rs", "src/key_manager.rs", "src/key_manager/multichain.rs",
    "src/key_manager/ed_batch.rs", "src/key_manager/probability.rs", "src/key_manager/warthog_dapp.rs",
    "src/model.rs", "src/lib.rs",
}


def require(condition, message):
    if not condition:
        raise ValueError("Dependency audit exception requires re-review: " + message)


def validate_boundary(root=ROOT):
    policy = json.loads((root / POLICY).read_text(encoding="utf-8"))
    require(policy["advisory"] == ADVISORY and policy["schema"] == 1, "unknown policy")
    require(set(policy["reviewed_files_sha256"]) == REVIEWED_FILES, "reviewed source set changed")
    require(set(policy["dependency_graph"]) == {"crypto-bigint", "elliptic-curve", "ecdsa", "k256"},
            "reviewed dependency set changed")
    manifest = tomllib.loads((root / "Cargo.toml").read_text(encoding="utf-8"))
    require(manifest["dependencies"]["k256"] == {
        "version": "=0.13.4", "default-features": False,
        "features": ["arithmetic", "expose-field", "std"],
    }, "k256 version or features changed")

    def check_tables(table):
        for name, value in table.items():
            if isinstance(value, dict):
                require(value.get("package") != "k256", "aliased k256 dependency")
                if name == "k256":
                    require(value == manifest["dependencies"]["k256"], "extra k256 declaration")
                check_tables(value)
    check_tables(manifest)
    require(not any("k256" in item for values in manifest.get("features", {}).values()
                    for item in values), "feature forwarding to k256")
    packages = tomllib.loads((root / "Cargo.lock").read_text(encoding="utf-8"))["package"]
    for component, expected in policy["dependency_graph"].items():
        matches = [p for p in packages if p["name"] == component]
        require(len(matches) == 1 and matches[0]["version"] == expected["version"],
                component + " version set changed")
        parents = {p["name"] for p in packages if any(
            dependency.split()[0] == component for dependency in p.get("dependencies", []))}
        require(parents == set(expected["parents"]), component + " has different consumers")
    for name, expected in policy["reviewed_files_sha256"].items():
        require(hashlib.sha256((root / name).read_bytes()).hexdigest() == expected,
                name + " changed")
    allowed = {"src/backend/public_batch.rs", "src/backend/cpu.rs", "src/backend/mod.rs"}
    for path in (root / "src").rglob("*.rs"):
        if re.search(r"\b(?:k256|public_batch)\b", path.read_text(encoding="utf-8")):
            require(path.relative_to(root).as_posix() in allowed,
                    "additional public arithmetic consumer: " + path.relative_to(root).as_posix())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-only", action="store_true")
    args = parser.parse_args()
    validate_boundary()
    print(ADVISORY + ": reviewed public-only boundary matches; all other advisories remain enforced",
          flush=True)
    if not args.check_only:
        subprocess.run(["cargo", "audit", "--ignore", ADVISORY], cwd=ROOT, check=True)


if __name__ == "__main__":
    main()
