"""Offline guard checks. No cloud/Pi connection, packages or production writes."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
import types
import unittest
from unittest.mock import patch


def module(name, relative):
    path = Path(__file__).parent/relative
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


cloud = module("pi_cloud_guards", "cloud_release.py")
runtime = module("pi_runtime_guards", "kiosk_runtime.py")
pi_system = module("pi_system_guards", "pi_system.py")
backup = module("pi_backup_guards", "../backup_cloud.py")
acceptance = module("pi_acceptance_guards", "acceptance_cloud.py")


def backup_fixture(root):
    base, data, config, backups = [root/name for name in ("opt", "data", "config", "backups")]
    web = base/"releases/original"
    api = base/"api-releases/new"
    pi = base/"pi-client/releases/new"
    files = {
        web/"frontend/package.json": b"original web package",
        web/"frontend/package-lock.json": b"original web lock",
        web/"frontend/dist/index.html": b"original web HTML",
        web/"frontend/dist/assets/original.js": b"original web asset",
        api/"backend/pyproject.toml": b"new API project",
        api/"backend/uv.lock": b"new API lock",
        api/"backend/app/main.py": b"new API code",
        api/"database/compose.yaml": b"database compose",
        api/"database/pg_hba.conf": b"database authentication rules",
        api/"database/migrations/008_pi.sql": b"new migration",
        pi/"index.html": b"new Pi HTML",
        data/"media/image.png": b"immutable image",
        data/"recognitions/evidence.json": b"recognition evidence",
        data/"database-state/credentials.env": b"private fixture only",
        data/"deployment.json": b"{}",
        config/"app.env": b"private configuration fixture",
        root/"etc/nginx/qingjuan.locations.conf": b"application routes",
        root/"etc/nginx/sites-available/xzs-test": b"shared vhost configuration",
        root/"etc/systemd/system/qingjuan.service": b"application service",
        root/"etc/systemd/system/qingjuan.service.d/30-pi-api-release.conf": b"API release override",
        root/"etc/systemd/system/qingjuan-backup.service": b"backup service",
        root/"opt/qingjuan/management/backup_cloud.py": b"installed backup script",
        root/"etc/letsencrypt/live/example/privkey.pem": b"must not enter the archive",
        root/"etc/nginx/personal-site.env": b"must not enter the archive",
    }
    for path, content in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    enabled = root/"etc/nginx/sites-enabled/xzs-test"
    enabled.parent.mkdir(parents=True)
    enabled.symlink_to("../sites-available/xzs-test")
    pointer = {"web": {"link": "releases/original", "resolved": str(web)},
               "api": {"link": "api-releases/new", "resolved": str(api)},
               "piClient": {"link": "releases/new", "resolved": str(pi)},
               "apiUsesSeparatePointer": True,
               "browserAssets": {"link": str(web/"frontend/dist"),
                                 "resolved": str(web/"frontend/dist")}}
    return data, config, backups, pointer


def enablement_response(argv, **_kwargs):
    state = "not-found" if argv[-1] == "qingjuan-backup.timer" else "disabled"
    return types.SimpleNamespace(returncode=4 if state == "not-found" else 1, stdout=state + "\n")


class ReleaseGuards(unittest.TestCase):
    def test_complete_backup_archives_original_web_separately_from_new_api_and_pi(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            data, config, backups, pointer = backup_fixture(root)
            def fake_dump(path):
                path.write_bytes(b"PGDMP fixture database snapshot")
            with patch.object(backup, "DATA", data), patch.object(backup, "CONFIG", config), \
                    patch.object(backup, "BACKUPS", backups), patch.object(backup, "release_state", return_value=pointer), \
                    patch.object(backup, "OPERATIONS_ROOT", root), \
                    patch.object(backup.subprocess, "run", side_effect=enablement_response), \
                    patch.object(backup, "dump_database", side_effect=fake_dump):
                result = backup.build_backup()
            with tarfile.open(result["backup"], "r:gz") as archive:
                self.assertEqual(archive.extractfile("code/web-client/index.html").read(), b"original web HTML")
                self.assertEqual(archive.extractfile("code/web-client/assets/original.js").read(), b"original web asset")
                self.assertEqual(archive.extractfile("code/backend/app/main.py").read(), b"new API code")
                self.assertEqual(archive.extractfile("code/pi-client/index.html").read(), b"new Pi HTML")
                self.assertEqual(archive.extractfile("metadata/code/frontend/package-lock.json").read(), b"original web lock")
                self.assertEqual(archive.extractfile("metadata/code/backend/uv.lock").read(), b"new API lock")
                self.assertEqual(json.load(archive.extractfile("metadata/release.json"))["releasePointers"], pointer)
                self.assertEqual(archive.getmember("code/web-client").mode, 0o700)
                self.assertEqual(archive.getmember("code/web-client/index.html").mode, 0o600)
                manifest = json.load(archive.extractfile("operations/manifest.json"))
                records = {item["path"]: item for item in manifest["entries"]}
                for logical, record in records.items():
                    if record["type"] == "file":
                        value = archive.extractfile(record["archivePath"]).read()
                        self.assertEqual(hashlib.sha256(value).hexdigest(), record["sha256"])
                        self.assertEqual(archive.getmember(record["archivePath"]).mode, 0o600)
                        metadata = (root/logical.lstrip("/")).stat()
                        self.assertEqual((record["mode"], record["uid"], record["gid"]),
                                         (metadata.st_mode & 0o7777, metadata.st_uid, metadata.st_gid))
                self.assertEqual(records["/etc/nginx/sites-enabled/xzs-test"]["symlinkTarget"],
                                 "../sites-available/xzs-test")
                self.assertEqual(records["/etc/systemd/system/qingjuan-backup.timer"]["type"], "absent")
                self.assertEqual(manifest["unitEnablement"]["qingjuan-backup.service"], "disabled")
                self.assertNotIn("operations/rootfs/etc/nginx/personal-site.env", archive.getnames())
                self.assertFalse(any("privkey.pem" in name for name in archive.getnames()))

    def test_complete_backup_rejects_web_pointer_change_before_publishing_archive(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            data, config, backups, pointer = backup_fixture(root)
            changed = json.loads(json.dumps(pointer))
            changed["browserAssets"]["link"] = "another-web-release/frontend/dist"
            with patch.object(backup, "DATA", data), patch.object(backup, "CONFIG", config), \
                    patch.object(backup, "BACKUPS", backups), \
                    patch.object(backup, "OPERATIONS_ROOT", root), \
                    patch.object(backup.subprocess, "run", side_effect=enablement_response), \
                    patch.object(backup, "release_state", side_effect=[pointer, changed]), \
                    patch.object(backup, "dump_database", side_effect=lambda path: path.write_bytes(b"PGDMP fixture")):
                with self.assertRaises(backup.BackupError):
                    backup.build_backup()
            self.assertEqual(list(backups.glob("*.tar.gz")), [])
            self.assertEqual(list(backups.glob(".incomplete-*")), [])

    def test_operations_drift_and_new_dropin_prevent_success_archive(self):
        for change in ("file", "dropin", "enablement"):
            with self.subTest(change=change), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                data, config, backups, pointer = backup_fixture(root)
                enabled = False
                def fake_dump(path):
                    nonlocal enabled
                    path.write_bytes(b"PGDMP fixture")
                    if change == "file":
                        (root/"etc/nginx/qingjuan.locations.conf").write_bytes(b"changed routes")
                    elif change == "dropin":
                        (root/"etc/systemd/system/qingjuan.service.d/99-new.conf").write_bytes(b"new override")
                    else:
                        enabled = True
                def is_enabled(argv, **kwargs):
                    if enabled and argv[-1] == "qingjuan.service":
                        return types.SimpleNamespace(returncode=0, stdout="enabled\n")
                    return enablement_response(argv, **kwargs)
                with patch.object(backup, "DATA", data), patch.object(backup, "CONFIG", config), \
                        patch.object(backup, "BACKUPS", backups), patch.object(backup, "OPERATIONS_ROOT", root), \
                        patch.object(backup, "release_state", return_value=pointer), \
                        patch.object(backup.subprocess, "run", side_effect=is_enabled), \
                        patch.object(backup, "dump_database", side_effect=fake_dump):
                    with self.assertRaisesRegex(backup.BackupError, "operations configuration changed"):
                        backup.build_backup()
                self.assertEqual(list(backups.glob("*.tar.gz")), [])

    def test_operations_links_are_bounded_and_mask_is_metadata_only(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            backup_fixture(root)
            unit = root/"etc/systemd/system/qingjuan-backup.service"
            unit.unlink()
            unit.symlink_to("/dev/null")
            def masked_enablement(argv, **kwargs):
                if argv[-1] == "qingjuan-backup.service":
                    return types.SimpleNamespace(returncode=1, stdout="masked\n")
                return enablement_response(argv, **kwargs)
            with patch.object(backup, "OPERATIONS_ROOT", root), \
                    patch.object(backup.subprocess, "run", side_effect=masked_enablement):
                manifest, contents = backup.operations_snapshot()
                masked = next(row for row in manifest["entries"] if row["path"] == "/etc/systemd/system/qingjuan-backup.service")
                self.assertEqual(masked["symlinkTarget"], "/dev/null")
                self.assertNotIn(masked["path"], contents)
                self.assertEqual(manifest["unitEnablement"]["qingjuan-backup.service"], "masked")
                vhost = root/"etc/nginx/sites-enabled/xzs-test"
                vhost.unlink()
                vhost.symlink_to("/etc/nginx/sites-available/xzs-test")
                absolute, _ = backup.operations_snapshot()
                self.assertTrue(any(row["path"] == "/etc/nginx/sites-available/xzs-test"
                                    and row["type"] == "file" for row in absolute["entries"]))
                vhost.unlink()
                vhost.symlink_to("../../../letsencrypt/live/example/privkey.pem")
                with self.assertRaises(backup.BackupError):
                    backup.operations_snapshot()
                vhost.unlink()
                vhost.symlink_to("../sites-available/xzs-test")
                dropin = root/"etc/systemd/system/qingjuan.service.d/30-pi-api-release.conf"
                dropin.unlink()
                dropin.symlink_to("/etc/shadow")
                with self.assertRaises(backup.BackupError):
                    backup.operations_snapshot()

    def test_nginx_rollback_does_not_resurrect_cleaned_acceptance_or_remove_other_changes(self):
        before = "server-safe;\ninclude /etc/nginx/qingjuan.pi-acceptance-old.conf;\n"
        block = cloud.MARK_BEGIN + "\nnew-pi-rules;\n" + cloud.MARK_END + "\n"
        current = "server-safe;\n" + block + "other-chat-new-rule;\n"
        result = cloud.rollback_nginx_text(before, current)
        self.assertEqual(result, "server-safe;\nother-chat-new-rule;\n")
        self.assertNotIn("acceptance-old", result)

    def test_nginx_rollback_restores_only_previous_pi_block(self):
        old = cloud.MARK_BEGIN + "\nprevious-pi-rules;\n" + cloud.MARK_END + "\n"
        new = cloud.MARK_BEGIN + "\nnew-pi-rules;\n" + cloud.MARK_END + "\n"
        before = "unrelated-old;\n" + old + "removed-acceptance-include;\n"
        current = "unrelated-current;\n" + new + "new-other-chat-rule;\n"
        self.assertEqual(cloud.rollback_nginx_text(before, current),
                         "unrelated-current;\n" + old + "new-other-chat-rule;\n")

    def test_nginx_rollback_rejects_missing_duplicate_and_partial_markers(self):
        valid = cloud.MARK_BEGIN + "\npi;\n" + cloud.MARK_END + "\n"
        for broken in ("no-managed-block;\n", cloud.MARK_BEGIN + "\npi;\n", valid + valid,
                       cloud.MARK_END + "\n" + cloud.MARK_BEGIN + "\n", "prefix " + valid):
            with self.assertRaises(cloud.ReleaseError):
                cloud.rollback_nginx_text("before-without-pi;\n", broken)
        self.assertEqual(cloud.rollback_nginx_text("old;\n", "current;\n", require_current=False), "current;\n")

    def test_candidate_layout_is_scoped_and_all_previous_receipts_still_match(self):
        user = types.SimpleNamespace(pw_dir="/home/acceptance-user")
        self.assertIn(Path(user.pw_dir)/".local/share/onboard/layouts/QingjuanCandidates.svg", pi_system.managed(user))
        for selection in (pi_system.legacy_managed(user), pi_system.previous_managed(user),
                          pi_system.phone_managed(user), pi_system.managed(user)):
            self.assertTrue(pi_system.compatible_managed_paths({"managedPaths": [str(path) for path in selection]}, user))
        self.assertFalse(pi_system.compatible_managed_paths({"managedPaths": ["/etc/other"]}, user))

    def test_offline_inputs_require_the_original_lock_and_exclude_unlisted_wheels(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            old, new, wheels, audit = [root/name for name in ("old", "new", "wheels", "audit")]
            for path in (old, new, wheels, audit):
                path.mkdir()
            wheel = wheels/"runtime-1.0-py3-none-any.whl"
            wheel.write_bytes(b"hash-pinned runtime wheel fixture")
            checksum = hashlib.sha256(wheel.read_bytes()).hexdigest()
            lock = 'version = 1\nhash = "sha256:' + checksum + '"\n'
            (old/"uv.lock").write_text(lock); (new/"uv.lock").write_text(lock)
            requirements = root/"requirements.txt"
            requirements.write_text("runtime==1.0 --hash=sha256:" + checksum + "\n")
            (wheels/"unreviewed-1.0-py3-none-any.whl").write_bytes(b"not in lock or requirements")
            manifest = cloud.prepare_offline_artifacts(wheels, requirements, old, new, audit)
            self.assertEqual(len(manifest["files"]), 2)
            self.assertEqual(sum(row["usable"] for row in manifest["files"]), 1)
            self.assertTrue((Path(manifest["validatedWheelhouse"])/wheel.name).is_file())
            self.assertFalse((Path(manifest["validatedWheelhouse"])/"unreviewed-1.0-py3-none-any.whl").exists())
            (new/"uv.lock").write_text(lock + "changed=true\n")
            with self.assertRaises(cloud.ReleaseError):
                cloud.prepare_offline_artifacts(wheels, requirements, old, new, audit)

    def test_scoped_dconf_rollback_preserves_default_state_and_excludes_unrelated_preferences(self):
        dump = """[org/onboard]
layout='Phone'
[org/onboard/window]
docking-enabled=false
[org/gnome/desktop/interface]
color-scheme='prefer-dark'
[org/gnome/desktop/background]
picture-uri='file:///original-wallpaper.jpg'
"""
        plan = pi_system.scoped_dconf_plan(dump)
        self.assertIn("[/]\nlayout='Phone'", plan["onboardIni"])
        self.assertIn("[window]\ndocking-enabled=false", plan["onboardIni"])
        self.assertNotIn("wallpaper", plan["onboardIni"])
        self.assertNotIn("color-scheme", plan["onboardIni"])
        self.assertIsNone(plan["toolkitAccessibility"])
        self.assertTrue(plan["toolkitDefault"])
        explicit = pi_system.scoped_dconf_plan("[org/gnome/desktop/interface]\ntoolkit-accessibility=false\n")
        self.assertEqual(explicit["toolkitAccessibility"], "false")
        self.assertFalse(explicit["toolkitDefault"])

    def test_early_package_list_is_retained_and_hashed_separately(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            early = root/"early.tsv"
            early.write_text("base-files\t13.8\nchromium:arm64\t154.0-1\n")
            result = pi_system.package_baseline(early, root)
            self.assertNotEqual(Path(result["path"]), early)
            self.assertEqual(result["sha256"], hashlib.sha256(early.read_bytes()).hexdigest())
            self.assertEqual(Path(result["path"]).stat().st_mode & 0o777, 0o600)
            self.assertNotIn("fcitx5\t", Path(result["path"]).read_text())

    def test_acceptance_database_guard_rejects_production_before_execution(self):
        with patch.object(acceptance, "run") as execute:
            for database in ("qingjuan", "postgres", "qingjuan_verify_load_other", "qingjuan_verify_pi_x;DROP"):
                with self.assertRaises(acceptance.CLOUD.ReleaseError):
                    acceptance.clone_sql("UPDATE auth.sessions SET revoked_at=now()", database, Path("unused"))
            execute.assert_not_called()

    def test_acceptance_nginx_routes_only_its_unique_prefix(self):
        state = {"prefix": "/qingjuan/__pi_acceptance_guard", "source": "/opt/qingjuan/pi-acceptance/guard/source",
                 "port": 18105, "token": "20261113abcdef12"}
        text = acceptance.nginx_text(state)
        self.assertIn("location ^~ /qingjuan/__pi_acceptance_guard/api/v1/", text)
        self.assertIn("proxy_pass http://127.0.0.1:18105/api/v1/", text)
        self.assertNotIn("location ^~ /qingjuan/api/v1/", text)
        self.assertNotIn("18081", text)
        self.assertIn("try_files $uri =404", text)

    def test_pi_root_uses_exact_index_without_directory_rewrite(self):
        state = {"prefix": "/qingjuan/__pi_acceptance_guard", "source": "/opt/qingjuan/pi-acceptance/guard/source",
                 "port": 18105, "token": "20261113abcdef12"}
        cases = [(cloud.nginx_block(), "/qingjuan/pi/"),
                 (acceptance.nginx_text(state), state["prefix"] + "/pi/")]
        for text, prefix in cases:
            exact = text.split("location = " + prefix + " {", 1)[1].split("}", 1)[0]
            self.assertIn("try_files /index.html =404;", exact)
            self.assertNotIn("rewrite", exact)
            self.assertNotIn("try_files $uri", exact)

    def test_reload_acceptance_polls_until_selected_html_is_active(self):
        with patch.object(cloud, "request", side_effect=[(b"old website", {}), (b"new client", {})]) as request, patch.object(cloud.time, "sleep"):
            body, _ = cloud.wait_for_html("https://example.org/qingjuan/pi/", b"new client")
            self.assertEqual(body, b"new client")
            self.assertEqual(request.call_count, 2)

    def test_password_saving_is_disabled_only_in_the_dedicated_profile(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            profile = root/"kiosk"
            sibling = root/"other/Default"
            sibling.mkdir(parents=True)
            sibling_file = sibling/"Preferences"
            sibling_file.write_text('{"credentials_enable_service":true}')
            runtime.disable_profile_password_saving(profile)
            value = json.loads((profile/"Default/Preferences").read_text())
            self.assertFalse(value["credentials_enable_service"])
            self.assertFalse(value["profile"]["password_manager_enabled"])
            self.assertEqual((profile/"Default").stat().st_mode & 0o777, 0o700)
            self.assertEqual((profile/"Default/Preferences").stat().st_mode & 0o777, 0o600)
            self.assertEqual(sibling_file.read_text(), '{"credentials_enable_service":true}')

    def test_service_and_nginx_runtime_directories_remain_traversable_under_private_umask(self):
        with tempfile.TemporaryDirectory() as temporary:
            original = os.umask(0o077)
            try:
                for index, helper in enumerate((pi_system.public_directory, cloud.public_directory)):
                    path = Path(temporary)/str(index)
                    helper(path)
                    self.assertEqual(path.stat().st_mode & 0o777, 0o755)
            finally:
                os.umask(original)

    def test_unknown_pending_migration_and_checksum_drift_are_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary)
            migration = source/"database/migrations"
            migration.mkdir(parents=True)
            first = migration/"001_initial.sql"
            first.write_text("CREATE SCHEMA example;\n")
            eight = migration/"008_pi.sql"
            eight.write_text("CREATE TABLE example.pi_devices(id uuid);\n")
            ledger = "001_initial|" + hashlib.sha256(first.read_bytes()).hexdigest()
            with patch.object(cloud, "sql", return_value=ledger):
                self.assertEqual(cloud.migration_plan(source, Path("unused"))[2], ["008_pi"])
                (migration/"009_unreviewed.sql").write_text("SELECT 1;")
                with self.assertRaises(cloud.ReleaseError):
                    cloud.migration_plan(source, Path("unused"))
                (migration/"009_unreviewed.sql").unlink()
                first.write_text("CREATE SCHEMA changed;")
                with self.assertRaises(cloud.ReleaseError):
                    cloud.migration_plan(source, Path("unused"))

    def test_atomic_pointer_keeps_unselected_releases_and_supports_absence(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            old = root/"old"; old.mkdir()
            new = root/"new"; new.mkdir()
            current = root/"current"; current.symlink_to(old)
            cloud.switch(current, str(new))
            self.assertEqual(current.resolve(), new.resolve())
            self.assertTrue(old.is_dir())
            cloud.switch(current, str(old))
            self.assertEqual(current.resolve(), old.resolve())
            cloud.switch(current, None)
            self.assertFalse(current.is_symlink())
            self.assertTrue(old.is_dir() and new.is_dir())

    def test_missing_asset_route_cannot_fall_back_to_browser_spa(self):
        block = cloud.nginx_block()
        assets = block.split("location ^~ /qingjuan/pi/assets/", 1)[1].split("}", 1)[0]
        self.assertIn("try_files $uri =404", assets)
        self.assertNotIn("index.html", assets)
        self.assertIn("/opt/qingjuan/pi-client/current", block)
        self.assertNotIn("root /var/www", block)
        self.assertNotIn("proxy_pass", block)

    def test_runtime_configuration_rejects_credentials_and_invalid_mode(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary)/"kiosk.json"
            good = {"url": "https://example.org/qingjuan/pi/", "inputMode": "native"}
            path.write_text(json.dumps(good))
            self.assertEqual(runtime.load(path), good)
            for url in ["http://example.org/", "https://user:secret@example.org/", "https://example.org/?token=secret"]:
                path.write_text(json.dumps(dict(good, url=url)))
                with self.assertRaises(RuntimeError):
                    runtime.load(path)

    def test_backup_separates_old_web_actual_api_and_pi(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)/"opt"
            old = base/"releases/old"; (old/"backend").mkdir(parents=True)
            (old/"frontend/dist").mkdir(parents=True)
            api = base/"api-releases/new"; (api/"backend").mkdir(parents=True)
            pi = base/"pi-client/releases/new"; pi.mkdir(parents=True)
            (base/"current").symlink_to(old)
            (base/"api-current").symlink_to(api)
            (base/"pi-client/current").symlink_to(pi)
            fake_assets = base/"browser"; fake_assets.symlink_to(old/"frontend/dist")
            fake_proc = base/"proc/1234"; fake_proc.mkdir(parents=True)
            (fake_proc/"cwd").symlink_to(api/"backend")
            original_path = backup.Path
            def redirected(value):
                if str(value) == "/var/www/qingjuan":
                    return fake_assets
                if str(value) == "/proc":
                    return base/"proc"
                return original_path(value)
            response = types.SimpleNamespace(returncode=0, stdout=str(api/"backend") + "\n")
            def service_response(argv, **_kwargs):
                return (types.SimpleNamespace(returncode=0, stdout="1234\n")
                        if "--property=MainPID" in argv else response)
            with patch.object(backup, "BASE", base), patch.object(backup, "Path", side_effect=redirected), patch.object(backup.subprocess, "run", side_effect=service_response):
                state = backup.release_state()
                self.assertEqual(state["web"]["resolved"], str(old.resolve()))
                self.assertEqual(state["api"]["resolved"], str(api.resolve()))
                self.assertEqual(state["piClient"]["resolved"], str(pi.resolve()))
                self.assertEqual(state["browserAssets"]["resolved"], str((old/"frontend/dist").resolve()))
                fake_assets.unlink()
                fake_assets.symlink_to(api)
                with self.assertRaises(backup.BackupError):
                    backup.release_state()
                fake_assets.unlink()
                fake_assets.symlink_to(old/"frontend/dist")
                (old/"frontend/dist").rmdir()
                (old/"frontend/dist").symlink_to(pi)
                with self.assertRaises(backup.BackupError):
                    backup.release_state()
                (old/"frontend/dist").unlink()
                (old/"frontend/dist").mkdir()
                response.stdout = str(old/"backend") + "\n"
                with self.assertRaises(backup.BackupError):
                    backup.release_state()


if __name__ == "__main__":
    unittest.main()
