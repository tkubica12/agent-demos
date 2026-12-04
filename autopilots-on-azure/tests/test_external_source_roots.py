from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from scripts.application_releases import build_release, service_source_directory
from scripts.role_bundle import build_role_bundle, resolve_source_root
from scripts.setup_app_tfvars import build_tfvars


class ExternalSourceRootTests(unittest.TestCase):
    def test_build_role_bundle_reads_from_external_source_root_and_rejects_escape(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            external = Path(tmp) / "external-roles"
            role_dir = external / "blueprints" / "demo-role"
            (role_dir / "skills" / "role" / "demo").mkdir(parents=True)
            (role_dir / "SOUL.md").write_text("# Demo role\n", encoding="utf-8")
            (role_dir / "distribution.yaml").write_text(
                "role_blueprint: demo-role\nrole_release: 1.0.0\n", encoding="utf-8"
            )
            (role_dir / "skills" / "role" / "demo" / "SKILL.md").write_text("---\nname: demo\n---\n", encoding="utf-8")

            spec = {
                "blueprint": "demo-role",
                "path": "blueprints/demo-role",
                "release": "1.0.0",
                "commit": "a" * 40,
                "source_root": str(external),
            }
            files, digest = build_role_bundle(spec, verify=False)
            self.assertIn("blueprints/demo-role/SOUL.md", files)
            self.assertIn("role-release.json", files)

            verified_files, verified_digest = build_role_bundle({**spec, "bundle_sha256": digest}, verify=True)
            self.assertEqual(verified_digest, digest)
            self.assertEqual(set(verified_files), set(files))

            with self.assertRaises(ValueError):
                build_role_bundle({**spec, "path": "../outside"}, verify=False)

    def test_build_tfvars_records_external_role_source_root_and_computes_bundle_digest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            external = Path(tmp) / "external-project"
            role_dir = external / "blueprints" / "custom-role"
            role_dir.mkdir(parents=True)
            (role_dir / "SOUL.md").write_text("# Custom\n", encoding="utf-8")

            tfvars = build_tfvars(
                runtime="hermes",
                autopilot_name="worker-a",
                previous={},
                deployer_principal_id="11111111-1111-1111-1111-111111111111",
                role_blueprint="custom-role",
                role_blueprint_source="local",
                role_blueprint_path="blueprints/custom-role",
                role_source_root=str(external),
                role_release="1.0.0",
                role_release_commit="b" * 40,
            )
            self.assertEqual(tfvars["hermes_role_source_root"], str(external.resolve()))
            self.assertEqual(len(tfvars["hermes_role_bundle_sha256"]), 64)

            remote = build_tfvars(
                runtime="hermes",
                autopilot_name="worker-a",
                previous=tfvars,
                role_blueprint_source="https://github.com/example/roles.git",
            )
            self.assertNotIn("hermes_role_source_root", remote)
            self.assertNotIn("hermes_role_bundle_sha256", remote)

    def test_build_release_for_external_role_mcp_source_root(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            external = Path(tmp) / "external-mcp-repo"
            pkg_dir = external / "custom-mcp" / "custom_mcp"
            pkg_dir.mkdir(parents=True)
            (pkg_dir / "__init__.py").write_text("", encoding="utf-8")
            (pkg_dir / "server.py").write_text("def main():\n    pass\n", encoding="utf-8")

            fake_export = SimpleNamespace(stdout="fastmcp==3.4.11\n")
            with patch("scripts.application_releases.run", return_value=fake_export) as mocked_run:
                release = build_release(
                    "custom-mcp",
                    source={
                        "source_root": str(external),
                        "source_directory": "custom-mcp",
                        "package": "custom_mcp",
                    },
                )
            self.assertEqual(release.role, "custom-mcp")
            self.assertEqual(mocked_run.call_args.kwargs["cwd"], (external / "custom-mcp").resolve())

            with self.assertRaises(ValueError):
                service_source_directory(external, "../escape")
            with self.assertRaises(ValueError):
                resolve_source_root(str(external / "does-not-exist"))


if __name__ == "__main__":
    unittest.main()
