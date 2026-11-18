#!/usr/bin/env python3
"""Root-only complete Qingjuan backup. Never print credentials or subprocess diagnostics.

The database snapshot is taken before immutable media is copied into the archive.
Newer, unreferenced files may consequently be included; existing referenced files
are never deleted by this script. API source, original web and Pi static assets are archived;
dependency lockfiles and release pointers identify their reproducible environment.
Only the explicitly selected application operations files and unit states are copied.
Virtual environments are not duplicated in every backup.
"""

from __future__ import annotations

import datetime as dt
import fcntl
import hashlib
import io
import json
import os
import signal
import stat
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path
from uuid import uuid4

BASE = Path("/opt/qingjuan")
DATA = Path("/var/lib/qingjuan")
CONFIG = Path("/etc/qingjuan")
BACKUPS = Path("/var/backups/qingjuan")
CONTAINER = "qingjuan-database-postgres-1"
OPERATIONS_ROOT = Path("/")
OPERATIONS_UNITS = ("qingjuan.service", "qingjuan-backup.service", "qingjuan-backup.timer")


class BackupError(RuntimeError):
    """Only fixed, non-sensitive messages may be passed to this exception."""


def require_regular(path: Path) -> None:
    if not stat.S_ISREG(path.lstat().st_mode):
        raise BackupError("A required backup input is not a regular file")


def require_directory(path: Path) -> None:
    if not stat.S_ISDIR(path.lstat().st_mode):
        raise BackupError("A required backup input is not a directory")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def private_entry(info: tarfile.TarInfo) -> tarfile.TarInfo:
    # Do not silently back up a link to content outside the explicitly selected roots.
    if not (info.isdir() or info.isfile()):
        raise BackupError("Backup inputs contain a link or unsupported file type")
    info.uid = info.gid = 0
    info.uname = info.gname = "root"
    info.mode = 0o700 if info.isdir() else 0o600
    return info


def operations_path(logical: str) -> Path:
    """Only fixed absolute names and explicitly selected same-unit drop-ins enter here."""
    relative = Path(logical)
    if not relative.is_absolute() or ".." in relative.parts:
        raise BackupError("An operations backup path is outside its allowed scope")
    root = OPERATIONS_ROOT.resolve(strict=True)
    path = root / str(relative).lstrip("/")
    for parent in path.parents:
        if parent == root:
            break
        if parent.is_symlink():
            raise BackupError("An operations backup directory is a symbolic link")
    return path


def operations_snapshot() -> tuple[dict, dict[str, bytes]]:
    """Freeze a bounded set of operations files; never recursively follow host config."""
    entries: dict[str, dict] = {}
    contents: dict[str, bytes] = {}

    def capture(logical: str, *, mask_allowed: bool = False, vhost: bool = False) -> dict:
        path = operations_path(logical)
        try:
            metadata = path.lstat()
        except FileNotFoundError:
            entry = {"path": logical, "type": "absent"}
            entries[logical] = entry
            return entry
        entry = {"path": logical, "realPath": str(path),
                 "mode": stat.S_IMODE(metadata.st_mode), "uid": metadata.st_uid,
                 "gid": metadata.st_gid, "sha256": None, "symlinkTarget": None}
        if stat.S_ISLNK(metadata.st_mode):
            target = os.readlink(path)
            entry.update({"type": "symlink", "symlinkTarget": target,
                          "linkSha256": hashlib.sha256(os.fsencode(target)).hexdigest()})
            if vhost:
                target_parts = Path(target).parts
                if (Path(target).is_absolute()
                        and Path(target).parent == Path("/etc/nginx/sites-available")):
                    selected = str(Path(target))
                elif len(target_parts) == 3 and target_parts[:2] == ("..", "sites-available"):
                    selected = "/etc/nginx/sites-available/" + target_parts[2]
                else:
                    raise BackupError("The shared vhost link is outside the allowed directory")
                selected_entry = capture(selected)
                if selected_entry["type"] != "file":
                    raise BackupError("The shared vhost target is not a regular file")
                entry["resolvedTarget"] = selected_entry["realPath"]
            elif not (mask_allowed and target == "/dev/null"):
                raise BackupError("An operations backup link is outside its allowed scope")
        elif stat.S_ISREG(metadata.st_mode):
            descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
            with os.fdopen(descriptor, "rb") as source:
                opened = os.fstat(source.fileno())
                value = source.read()
                after = os.fstat(source.fileno())
            attributes = ("st_dev", "st_ino", "st_mode", "st_uid", "st_gid", "st_size", "st_mtime_ns")
            if any(getattr(metadata, key) != getattr(opened, key)
                   or getattr(opened, key) != getattr(after, key) for key in attributes):
                raise BackupError("An operations backup input changed while being read")
            entry.update({"type": "file", "sizeBytes": len(value),
                          "sha256": hashlib.sha256(value).hexdigest(),
                          "archivePath": "operations/rootfs/" + logical.lstrip("/")})
            contents[logical] = value
        else:
            raise BackupError("An operations backup input is not a supported file")
        entries[logical] = entry
        return entry

    capture("/etc/nginx/qingjuan.locations.conf")
    capture("/etc/nginx/sites-enabled/xzs-test", vhost=True)
    capture("/opt/qingjuan/management/backup_cloud.py")
    enablement = {}
    allowed_states = {"enabled", "enabled-runtime", "disabled", "static", "indirect", "alias",
                      "linked", "linked-runtime", "masked", "masked-runtime", "generated",
                      "transient", "not-found", "bad"}
    for unit in OPERATIONS_UNITS:
        logical = "/etc/systemd/system/" + unit
        unit_entry = capture(logical, mask_allowed=True)
        dropin_name = logical + ".d"
        dropin = operations_path(dropin_name)
        try:
            metadata = dropin.lstat()
        except FileNotFoundError:
            entries[dropin_name] = {"path": dropin_name, "type": "absent"}
        else:
            if not stat.S_ISDIR(metadata.st_mode):
                raise BackupError("An operations drop-in directory is not a real directory")
            members = sorted(item.name for item in dropin.iterdir() if item.name.endswith(".conf"))
            entries[dropin_name] = {"path": dropin_name, "realPath": str(dropin), "type": "directory",
                                    "mode": stat.S_IMODE(metadata.st_mode), "uid": metadata.st_uid,
                                    "gid": metadata.st_gid, "members": members}
            for name in members:
                capture(dropin_name + "/" + name, mask_allowed=True)
        result = subprocess.run(["systemctl", "is-enabled", unit], capture_output=True,
                                text=True, timeout=15, check=False)
        state = result.stdout.strip()
        if not state and unit_entry["type"] == "absent" and result.returncode in (1, 4):
            state = "not-found"
        if state not in allowed_states or result.returncode not in (0, 1, 3, 4):
            raise BackupError("An operations unit enablement state could not be verified")
        enablement[unit] = state
    return {"formatVersion": 1, "entries": [entries[key] for key in sorted(entries)],
            "unitEnablement": enablement}, contents


def archive_operations(packed: tarfile.TarFile, manifest: dict, contents: dict[str, bytes]) -> None:
    values = {entry["archivePath"]: contents[entry["path"]] for entry in manifest["entries"]
              if entry["type"] == "file"}
    values["operations/manifest.json"] = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode()
    directories = {str(parent) for name in values for parent in Path(name).parents if str(parent) != "."}
    for name in sorted(directories, key=lambda value: (value.count("/"), value)):
        info = tarfile.TarInfo(name)
        info.type = tarfile.DIRTYPE
        packed.addfile(private_entry(info))
    for name, value in sorted(values.items()):
        info = tarfile.TarInfo(name)
        info.size = len(value)
        packed.addfile(private_entry(info), io.BytesIO(value))


def selected_release(current: Path, releases: Path) -> dict[str, str]:
    if not current.is_symlink():
        raise BackupError("The current code release is not a release pointer")
    release = current.resolve(strict=True)
    if (
        not release.is_relative_to(releases.resolve(strict=True))
        or not release.is_dir()
    ):
        raise BackupError("The code release pointer is outside the release directory")
    return {"link": os.readlink(current), "resolved": str(release)}


def release_state() -> dict:
    """Keep the browser release and the actually running API release distinct.

    Older installations have only current. An incremental API installation also
    has api-current and an explicit service override; it must never make a daily
    backup claim that the old browser bundle is the active backend.
    """
    web = selected_release(BASE / "current", BASE / "releases")
    api_pointer = BASE / "api-current"
    api = (selected_release(api_pointer, BASE / "api-releases")
           if api_pointer.is_symlink() else web)
    if api_pointer.exists() and not api_pointer.is_symlink():
        raise BackupError("The API release pointer is not a symbolic link")
    service = subprocess.run(
        ["systemctl", "show", "qingjuan.service", "--property=WorkingDirectory", "--value"],
        capture_output=True, text=True, timeout=15, check=False,
    )
    if (service.returncode or not service.stdout.strip()
            or Path(service.stdout.strip()).resolve() != Path(api["resolved"]) / "backend"):
        raise BackupError("The running service configuration differs from the selected API release")
    process = subprocess.run(
        ["systemctl", "show", "qingjuan.service", "--property=MainPID", "--value"],
        capture_output=True, text=True, timeout=15, check=False,
    )
    if (process.returncode or not process.stdout.strip().isdigit()
            or int(process.stdout.strip()) <= 0
            or (Path("/proc") / process.stdout.strip() / "cwd").resolve(strict=True)
            != Path(api["resolved"]) / "backend"):
        raise BackupError("The running backend process differs from the selected API release")
    pi_pointer = BASE / "pi-client/current"
    pi = (selected_release(pi_pointer, BASE / "pi-client/releases")
          if pi_pointer.is_symlink() else None)
    if pi_pointer.exists() and not pi_pointer.is_symlink():
        raise BackupError("The Pi client release pointer is not a symbolic link")
    browser_pointer = Path("/var/www/qingjuan")
    if not browser_pointer.is_symlink():
        raise BackupError("The browser asset pointer is not a symbolic link")
    web_assets = Path(web["resolved"]) / "frontend/dist"
    require_directory(web_assets)
    if browser_pointer.resolve(strict=True) != web_assets:
        raise BackupError("The browser asset pointer differs from the selected web release")
    return {"web": web, "api": api, "piClient": pi,
            "apiUsesSeparatePointer": api_pointer.is_symlink(),
            "browserAssets": {"link": os.readlink(browser_pointer),
                              "resolved": str(browser_pointer.resolve(strict=True))}}


def dump_database(target: Path) -> None:
    with target.open("xb") as output:
        target.chmod(0o600)
        result = subprocess.run(
            [
                "docker",
                "exec",
                CONTAINER,
                "pg_dump",
                "--format=custom",
                "--username=qingjuan_admin",
                "--dbname=qingjuan",
                "--no-password",
            ],
            stdout=output,
            stderr=subprocess.PIPE,
            timeout=900,
            check=False,
        )
        output.flush()
        os.fsync(output.fileno())
    if result.returncode or target.stat().st_size == 0:
        raise BackupError("Database snapshot failed")
    with target.open("rb") as snapshot:
        if snapshot.read(5) != b"PGDMP":
            raise BackupError("Database snapshot format verification failed")


def build_backup() -> dict[str, str | int]:
    if BACKUPS.is_symlink():
        raise BackupError("The backup directory must not be a symbolic link")
    BACKUPS.mkdir(parents=True, exist_ok=True, mode=0o700)
    require_directory(BACKUPS)
    if BACKUPS.stat().st_uid != os.geteuid():
        raise BackupError("The backup directory is owned by a different user")
    BACKUPS.chmod(0o700)
    # A persistent lock prevents scheduled and manual runs from doubling disk usage.
    descriptor = os.open(
        BACKUPS / ".backup.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600
    )
    with os.fdopen(descriptor, "a+b") as lock:
        os.fchmod(lock.fileno(), 0o600)
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise BackupError("Another Qingjuan backup is already running") from None

        media = DATA / "media"
        recognitions = DATA / "recognitions"
        credentials = DATA / "database-state/credentials.env"
        deployment = DATA / "deployment.json"
        for directory in (media, recognitions, CONFIG):
            require_directory(directory)
        for path in (credentials, deployment):
            require_regular(path)
        pointer = release_state()
        operations, operation_contents = operations_snapshot()
        deployment_digest = sha256(deployment)
        created = dt.datetime.now(dt.UTC)
        stamp = created.strftime("%Y%m%dT%H%M%SZ")
        name = f"qingjuan-{stamp}-{uuid4().hex[:12]}.tar.gz"
        target = BACKUPS / name

        # TemporaryDirectory removes only this run's newly created private directory.
        # A killed process can leave an .incomplete-* directory, never a success archive.
        with tempfile.TemporaryDirectory(
            prefix=".incomplete-", dir=BACKUPS, ignore_cleanup_errors=True
        ) as temporary:
            staging = Path(temporary)
            staging.chmod(0o700)
            snapshot = staging / "qingjuan.dump"
            dump_database(snapshot)
            metadata = staging / "release.json"
            metadata.write_text(
                json.dumps(
                    {
                        "formatVersion": 2,
                        "createdAtUtc": created.isoformat(),
                        "currentLink": pointer["web"]["link"],
                        "resolvedRelease": pointer["web"]["resolved"],
                        "actualBackendRelease": pointer["api"]["resolved"],
                        "releasePointers": pointer,
                        "databaseContainer": CONTAINER,
                        "database": "qingjuan",
                        "databaseDumpSha256": sha256(snapshot),
                        "mediaPolicy": "database snapshot first; immutable files may include newer extras",
                        "restoreRequires": [
                            "matching code release",
                            "restore validation",
                            "session revocation",
                        ],
                    },
                    ensure_ascii=False,
                    indent=2,
                )
                + "\n"
            )
            metadata.chmod(0o600)
            archive = staging / name
            with archive.open("xb") as output:
                archive.chmod(0o600)
                with tarfile.open(
                    fileobj=output, mode="w:gz", dereference=False
                ) as packed:
                    for directory in (
                        "database",
                        "data",
                        "database-state",
                        "metadata",
                        "metadata/code",
                        "metadata/code/backend",
                        "metadata/code/frontend",
                        "metadata/code/database",
                    ):
                        entry = tarfile.TarInfo(directory)
                        entry.type = tarfile.DIRTYPE
                        packed.addfile(private_entry(entry))
                    for source, destination in (
                        (snapshot, "database/qingjuan.dump"),
                        (media, "data/media"),
                        (recognitions, "data/recognitions"),
                        (CONFIG, "config"),
                        (credentials, "database-state/credentials.env"),
                        (deployment, "metadata/deployment.json"),
                        (metadata, "metadata/release.json"),
                    ):
                        packed.add(source, arcname=destination, filter=private_entry)
                    api_release = Path(pointer["api"]["resolved"])
                    web_release = Path(pointer["web"]["resolved"])
                    for relative, release in (
                        ("backend/pyproject.toml", api_release),
                        ("backend/uv.lock", api_release),
                        ("frontend/package.json", web_release),
                        ("frontend/package-lock.json", web_release),
                        ("database/compose.yaml", api_release),
                        ("database/pg_hba.conf", api_release),
                        ("database/migrations", api_release),
                    ):
                        source = release / relative
                        if not source.exists():
                            raise BackupError("Code release metadata is incomplete")
                        packed.add(
                            source,
                            arcname="metadata/code/" + relative,
                            filter=private_entry,
                        )
                    packed.add(api_release / "backend/app", arcname="code/backend/app",
                               filter=private_entry)
                    packed.add(web_release / "frontend/dist", arcname="code/web-client",
                               filter=private_entry)
                    if pointer["piClient"] is not None:
                        packed.add(Path(pointer["piClient"]["resolved"]),
                                   arcname="code/pi-client", filter=private_entry)
                    archive_operations(packed, operations, operation_contents)
                output.flush()
                os.fsync(output.fileno())
            if release_state() != pointer or sha256(deployment) != deployment_digest:
                raise BackupError(
                    "The selected deployment changed during backup; run again"
                )
            if operations_snapshot()[0] != operations:
                raise BackupError("The operations configuration changed during backup; run again")
            result = {
                "backup": str(target),
                "sha256": sha256(archive),
                "sizeBytes": archive.stat().st_size,
            }
            if target.exists():
                raise BackupError("A backup with the selected name already exists")
            # The completed archive becomes visible in one rename on the same filesystem.
            os.replace(archive, target)
        return result


def interrupted(_signum, _frame):
    raise InterruptedError


def main() -> int:
    if os.geteuid() != 0:
        print("Qingjuan backup requires root.", file=sys.stderr)
        return 1
    os.umask(0o077)
    signal.signal(signal.SIGTERM, interrupted)
    try:
        result = build_backup()
    except BackupError as error:
        print(str(error), file=sys.stderr)
        return 1
    except (Exception, KeyboardInterrupt):  # noqa: BLE001 -- redact diagnostics and credentials
        print(
            "Qingjuan backup failed; no completed archive was published.",
            file=sys.stderr,
        )
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
