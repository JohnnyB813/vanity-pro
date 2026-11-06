"""Reject changes that invalidate the single public-arithmetic audit exception."""

import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import audit_dependencies as audit


class PublicArithmeticAuditTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        policy = json.loads((ROOT / audit.POLICY).read_text())
        for name in ["Cargo.toml", "Cargo.lock", audit.POLICY, *policy["reviewed_files_sha256"]]:
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes((ROOT / name).read_bytes())

    def test_reviewed_boundary_is_accepted(self):
        audit.validate_boundary(self.root)

    def test_incomplete_policy_requires_review(self):
        path = self.root / audit.POLICY
        original = path.read_text()
        for field, member in [("reviewed_files_sha256", "src/key_manager.rs"),
                              ("dependency_graph", "crypto-bigint")]:
            with self.subTest(field=field):
                value = json.loads(original)
                del value[field][member]
                path.write_text(json.dumps(value))
                with self.assertRaisesRegex(ValueError, "set changed"):
                    audit.validate_boundary(self.root)

    def test_secret_signing_feature_requires_review(self):
        path = self.root / "Cargo.toml"
        path.write_text(path.read_text().replace('"arithmetic", "expose-field", "std"',
                                                '"arithmetic", "expose-field", "std", "ecdsa"'))
        with self.assertRaisesRegex(ValueError, "features changed"):
            audit.validate_boundary(self.root)

    def test_new_private_key_consumer_requires_review(self):
        path = self.root / "src/key_manager/new_signer.rs"
        path.parent.mkdir(exist_ok=True)
        for source in ["use k256::SecretKey;\n",
                       "use crate::backend::public_batch::PublicPoint;\n"]:
            with self.subTest(source=source):
                path.write_text(source)
                with self.assertRaisesRegex(ValueError, "additional public arithmetic consumer"):
                    audit.validate_boundary(self.root)

    def test_changed_private_key_boundary_requires_review(self):
        path = self.root / "src/key_manager.rs"
        path.write_bytes(path.read_bytes() + b"\n// boundary changed\n")
        with self.assertRaisesRegex(ValueError, "src/key_manager.rs changed"):
            audit.validate_boundary(self.root)

    def test_new_transitive_consumer_requires_review(self):
        path = self.root / "Cargo.lock"
        path.write_text(path.read_text() + '\n[[package]]\nname = "new-signer"\n'
                        'version = "0.1.0"\ndependencies = ["crypto-bigint"]\n')
        with self.assertRaisesRegex(ValueError, "different consumers"):
            audit.validate_boundary(self.root)

    def test_aliased_dependency_requires_review(self):
        path = self.root / "Cargo.toml"
        path.write_text(path.read_text().replace('[dependencies]', '[dependencies]\n'
                        'private_curve = { package = "k256", version = "0.13.4" }'))
        with self.assertRaisesRegex(ValueError, "aliased k256"):
            audit.validate_boundary(self.root)


if __name__ == "__main__":
    unittest.main()
