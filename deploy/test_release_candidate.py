"""Test candidate input isolation and file integrity without a database or build tools."""

import json
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from deploy import release_candidate as candidate


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=root, capture_output=True, check=True)


def write_bundle_payload(bundle: Path) -> None:
    api = bundle / "components/api"
    for relative in candidate.API_PROJECT_FILES:
        path = api / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("fixture")
    (api / "backend/requirements-runtime.txt").write_text(
        "somepkg==1 --hash=sha256:" + "a" * 64
    )
    migrations = api / "database/migrations"
    migrations.mkdir()
    (migrations / "001_initial.sql").write_text("SELECT 1;\n")
    for component, (project, base) in candidate.FRONTEND_BUILDS.items():
        static = bundle / "components" / component
        for relative in candidate.PUBLIC_FILES[project] | {"assets/index-a.js"}:
            path = static / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("fixture")
        (static / "index.html").write_text(
            f'<script src="{base}assets/index-a.js"></script>'
        )
    (bundle / "components/pi/device.json").write_text('{"defaultLoginName":""}')
    (bundle / "components/pi/sw.js").write_text("fixture")


class CandidateTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.checkout = self.root / "checkout"
        self.checkout.mkdir()
        git(self.checkout, "init")
        git(self.checkout, "config", "user.name", "Release test")
        git(self.checkout, "config", "user.email", "release@example.test")
        files = (
            candidate.API_PROJECT_FILES
            | {
                f"{project}/{name}"
                for project in candidate.PUBLIC_FILES
                for name in candidate.WEB_PROJECT_FILES
            }
            | {
                f"{project}/public/{name}"
                for project, names in candidate.PUBLIC_FILES.items()
                for name in names
            }
            | {
                "database/migrations/010_question_import_matching.sql",
                "frontend/src/main.ts",
                "backend/tests/test_fixture.py",
                "frontend/public/private-account.json",
                "accounts.xlsx",
                ".gitignore",
            }
        )
        for relative in files:
            path = self.checkout / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("fixture")
        (self.checkout / "frontend-pi/public/device.json").write_text(
            '{"defaultLoginName":""}'
        )
        (self.checkout / ".gitignore").write_text(".env\nnode_modules/\n")
        git(self.checkout, "add", ".")
        git(self.checkout, "commit", "-m", "Release fixture")

    def test_committed_build_inputs_exclude_private_and_ignored_files(self):
        (self.checkout / "frontend/.env").write_text("VITE_UNEXPECTED=private")
        node_modules = self.checkout / "frontend/node_modules"
        node_modules.mkdir()
        (node_modules / "unexpected.js").write_text("private")
        output = self.root / "inputs"
        commit = candidate.clean_commit(self.checkout)
        api_files = candidate.export_build_inputs(self.checkout, commit, output)
        self.assertIn("database/migrations/010_question_import_matching.sql", api_files)
        self.assertIn("backend/app/main.py", api_files)
        self.assertTrue((output / "frontend/src/main.ts").is_file())
        for unused in (
            "frontend/.env",
            "frontend/node_modules",
            "frontend/public/private-account.json",
            "backend/tests",
            "accounts.xlsx",
        ):
            self.assertFalse((output / unused).exists(), unused)

    def test_dirty_input_and_existing_bundle_are_rejected(self):
        output = self.root / "published"
        output.mkdir()
        marker = output / "unchanged"
        marker.write_text("keep")
        with self.assertRaisesRegex(candidate.ReleaseError, "already exists"):
            candidate.build_candidate(self.checkout, "v1.0.0-rc.1", output)
        self.assertEqual(marker.read_text(), "keep")
        (self.checkout / "untracked.txt").write_text("local material")
        with self.assertRaisesRegex(
            candidate.ReleaseError, "tracked or untracked changes"
        ):
            candidate.build_candidate(self.checkout, "v1.0.0-rc.1", self.root / "new")
        self.assertFalse((self.root / "new").exists())

    def test_prefilled_public_device_is_rejected(self):
        (self.checkout / "frontend-pi/public/device.json").write_text(
            '{"defaultLoginName":"example-user"}'
        )
        git(self.checkout, "add", "frontend-pi/public/device.json")
        git(self.checkout, "commit", "-m", "Unsafe fixture")
        with self.assertRaisesRegex(candidate.ReleaseError, "must not prefill"):
            candidate.export_build_inputs(
                self.checkout,
                candidate.clean_commit(self.checkout),
                self.root / "inputs",
            )

    def test_manifest_verifies_all_component_payload_and_rejects_changes(self):
        bundle = self.root / "bundle"
        write_bundle_payload(bundle)
        manifest = {
            "formatVersion": 1,
            "version": "v1.0.0-rc.1",
            "commit": candidate.clean_commit(self.checkout),
            "files": candidate.bundle_files(bundle),
        }
        (bundle / "manifest.json").write_text(json.dumps(manifest))
        self.assertEqual(candidate.verify_candidate(bundle), manifest)
        extra = bundle / "components/web/extra.json"
        extra.write_text("unlisted")
        with self.assertRaisesRegex(
            candidate.ReleaseError, "payload and manifest differ"
        ):
            candidate.verify_candidate(bundle)
        manifest["files"]["components/web/extra.json"] = candidate.sha256(extra)
        (bundle / "manifest.json").write_text(json.dumps(manifest))
        with self.assertRaisesRegex(candidate.ReleaseError, "Unexpected file"):
            candidate.verify_candidate(bundle)
        del manifest["files"]["components/web/extra.json"]
        (bundle / "manifest.json").write_text(json.dumps(manifest))
        extra.unlink()
        (bundle / "components/web/assets/index-a.js").write_text("tampered")
        with self.assertRaisesRegex(
            candidate.ReleaseError, "payload and manifest differ"
        ):
            candidate.verify_candidate(bundle)


if __name__ == "__main__":
    unittest.main()
