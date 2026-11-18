#!/usr/bin/env python3
"""Build or verify the local release bundle for all three Qingjuan components."""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path, PurePosixPath

COMPONENTS = ("api", "web", "pi")
VERSION = re.compile(
    r"v(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)(?:-rc\.[1-9]\d*)?"
)
COMMIT = re.compile(r"[0-9a-f]{40}")
CHECKSUM = re.compile(r"[0-9a-f]{64}")
MIGRATION = re.compile(r"\d{3}_[a-z][a-z0-9_]*\.sql")
PUBLIC_FILES = {
    "frontend": {
        "favicon.svg",
        "templates/question-import-v1.zip",
        "templates/question-import-v3.zip",
    },
    "frontend-pi": {"device.json"},
}
WEB_PROJECT_FILES = {
    "index.html",
    "package.json",
    "package-lock.json",
    "tsconfig.json",
    "vite.config.ts",
}
API_PROJECT_FILES = {
    "backend/.python-version",
    "backend/pyproject.toml",
    "backend/uv.lock",
    "backend/app/main.py",
    "database/compose.yaml",
    "database/pg_hba.conf",
    "database/manage.py",
    "deploy/backup_cloud.py",
}
FRONTEND_BUILDS = {
    "web": ("frontend", "/qingjuan/"),
    "pi": ("frontend-pi", "/qingjuan/pi/"),
}


class ReleaseError(RuntimeError):
    """The input or produced bundle does not meet release requirements."""


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def git(source: Path, *args: str) -> bytes:
    result = subprocess.run(
        ["git", *args], cwd=source, capture_output=True, check=False
    )
    if result.returncode:
        raise ReleaseError("Unable to read the committed Git checkout")
    return result.stdout


def clean_commit(source: Path) -> str:
    root = Path(os.fsdecode(git(source, "rev-parse", "--show-toplevel").rstrip(b"\n")))
    if root.resolve() != source.resolve():
        raise ReleaseError("Source must be the root of a Git checkout")
    if git(source, "status", "--porcelain=v1", "--untracked-files=all"):
        raise ReleaseError(
            "The checkout has tracked or untracked changes; commit the candidate first"
        )
    commit = git(source, "rev-parse", "--verify", "HEAD^{commit}").decode().strip()
    if not COMMIT.fullmatch(commit):
        raise ReleaseError("Expected a full Git commit identifier")
    return commit


def runtime_api_input(relative: str) -> bool:
    path = PurePosixPath(relative)
    if relative in API_PROJECT_FILES:
        return True
    if path.parts[:2] == ("backend", "app"):
        return (
            path.suffix == ".py"
            and all(part.isidentifier() for part in path.parts[2:-1])
            and path.stem.isidentifier()
        )
    return path.parent == PurePosixPath("database/migrations") and bool(
        MIGRATION.fullmatch(path.name)
    )


def web_input(relative: str) -> bool:
    path = PurePosixPath(relative)
    project = path.parts[0]
    if project not in PUBLIC_FILES:
        return False
    if len(path.parts) == 2 and path.name in WEB_PROJECT_FILES:
        return True
    if path.parts[1:2] == ("src",):
        return path.suffix in {".css", ".ts", ".vue"} and not any(
            part.startswith(".") for part in path.parts
        )
    return (
        path.parts[1:2] == ("public",)
        and "/".join(path.parts[2:]) in PUBLIC_FILES[project]
    )


def require_neutral_device(path: Path) -> None:
    try:
        settings = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ReleaseError("The public Pi configuration is unreadable") from exc
    if settings != {"defaultLoginName": ""}:
        raise ReleaseError("The public Pi configuration must not prefill an account")


def export_build_inputs(source: Path, commit: str, build_root: Path) -> list[str]:
    """Read one commit so ignored local config and dependencies stay out of the build."""
    tracked = (
        os.fsdecode(name)
        for name in git(source, "ls-tree", "-r", "-z", "--name-only", commit).split(
            b"\0"
        )
        if name
    )
    selected = {name for name in tracked if runtime_api_input(name) or web_input(name)}
    required = (
        API_PROJECT_FILES
        | {
            f"{project}/{name}"
            for project in PUBLIC_FILES
            for name in WEB_PROJECT_FILES
        }
        | {
            f"{project}/public/{name}"
            for project, names in PUBLIC_FILES.items()
            for name in names
        }
    )
    if not required.issubset(selected) or not any(
        name.startswith("database/migrations/") for name in selected
    ):
        raise ReleaseError("The commit is missing required build inputs or migrations")

    archive = git(source, "archive", "--format=tar", commit, "--", *sorted(selected))
    written = set()
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as tree:
        for entry in tree:
            if entry.isdir():
                continue
            if entry.name not in selected or not entry.isreg() or entry.name in written:
                raise ReleaseError(
                    "An input in the Git archive is unexpected or is not a regular file"
                )
            content = tree.extractfile(entry)
            if content is None:
                raise ReleaseError("The Git archive is missing file content")
            target = build_root / entry.name
            target.parent.mkdir(parents=True, exist_ok=True)
            with content, target.open("xb") as output:
                shutil.copyfileobj(content, output)
            written.add(entry.name)
    if selected != written:
        raise ReleaseError("The Git archive omitted expected build inputs")
    require_neutral_device(build_root / "frontend-pi/public/device.json")
    return sorted(name for name in selected if runtime_api_input(name))


def build_command(args: list[str], cwd: Path) -> None:
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.upper().startswith(("VITE_", "NPM_CONFIG_", "UV_"))
        and key not in {"NODE_ENV", "NODE_OPTIONS", "NODE_PATH"}
    }
    result = subprocess.run(args, cwd=cwd, env=env, check=False)
    if result.returncode:
        raise ReleaseError(f"{args[0]} exited with status {result.returncode}")


def validate_static(component: str, output: Path) -> None:
    project, base = FRONTEND_BUILDS[component]
    required = PUBLIC_FILES[project] | {"index.html"}
    if component == "pi":
        required.add("sw.js")
    payload = set()
    for file in output.rglob("*"):
        relative = file.relative_to(output).as_posix()
        if file.is_symlink():
            raise ReleaseError("Static output contains a symbolic link")
        if file.is_dir():
            continue
        if not file.is_file() or (
            relative not in required
            and not re.fullmatch(
                r"assets/[A-Za-z0-9_-][A-Za-z0-9_.-]*\.(?:css|js|woff2?)", relative
            )
        ):
            raise ReleaseError(
                f"Unexpected file in {component} static output: {relative}"
            )
        payload.add(relative)
    if not required.issubset(payload):
        raise ReleaseError(f"Missing required {component} static output")
    html = (output / "index.html").read_text(encoding="utf-8")
    scripts = re.findall(
        r'\bsrc="' + re.escape(base) + r'(assets/[A-Za-z0-9_.-]+\.js)"', html
    )
    if not scripts or not all(script in payload for script in scripts):
        raise ReleaseError(
            f"{component} entry page does not reference the expected public base and assets"
        )
    if component == "pi":
        require_neutral_device(output / "device.json")


def bundle_files(bundle: Path) -> dict[str, str]:
    files = {}
    for path in bundle.rglob("*"):
        relative = path.relative_to(bundle)
        if path.is_symlink():
            raise ReleaseError("The bundle contains a symbolic link")
        if relative.as_posix() == "manifest.json" and path.is_file():
            continue
        if relative.parts == ("components",) and path.is_dir():
            continue
        if (
            len(relative.parts) < 2
            or relative.parts[0] != "components"
            or relative.parts[1] not in COMPONENTS
        ):
            raise ReleaseError(
                "The bundle contains files outside the three release components"
            )
        if path.is_dir():
            continue
        if not path.is_file() or len(relative.parts) < 3:
            raise ReleaseError("The bundle contains an unsupported filesystem entry")
        files[relative.as_posix()] = sha256(path)
    if not all(
        any(name.startswith(f"components/{component}/") for name in files)
        for component in COMPONENTS
    ):
        raise ReleaseError("The bundle is missing a release component")
    return dict(sorted(files.items()))


def unique_fields(pairs: list[tuple[str, object]]) -> dict:
    data = {}
    for key, value in pairs:
        if key in data:
            raise ReleaseError("The manifest contains a repeated field")
        data[key] = value
    return data


def verify_candidate(bundle: Path) -> dict:
    manifest_path = bundle / "manifest.json"
    if (
        bundle.is_symlink()
        or not bundle.is_dir()
        or manifest_path.is_symlink()
        or not manifest_path.is_file()
    ):
        raise ReleaseError("Expected a regular candidate bundle and manifest")
    try:
        manifest = json.loads(
            manifest_path.read_text(encoding="utf-8"), object_pairs_hook=unique_fields
        )
    except (OSError, ValueError) as exc:
        raise ReleaseError("Unable to read the candidate manifest") from exc
    if (
        not isinstance(manifest, dict)
        or type(manifest.get("formatVersion")) is not int
        or manifest["formatVersion"] != 1
    ):
        raise ReleaseError("Unsupported candidate manifest format")
    version, commit = manifest.get("version"), manifest.get("commit")
    if (
        not isinstance(version, str)
        or not VERSION.fullmatch(version)
        or not isinstance(commit, str)
        or not COMMIT.fullmatch(commit)
    ):
        raise ReleaseError("Invalid candidate version or Git commit")
    expected = manifest.get("files")
    if not isinstance(expected, dict) or any(
        not isinstance(value, str) or not CHECKSUM.fullmatch(value)
        for value in expected.values()
    ):
        raise ReleaseError("The manifest must record a SHA-256 hash for each file")
    try:
        actual = bundle_files(bundle)
    except OSError as exc:
        raise ReleaseError("Unable to read candidate payload") from exc
    if actual != expected:
        raise ReleaseError("Candidate payload and manifest differ")
    api_files = {
        name.removeprefix("components/api/")
        for name in actual
        if name.startswith("components/api/")
    }
    requirements = "backend/requirements-runtime.txt"
    if (
        not API_PROJECT_FILES | {requirements} <= api_files
        or any(not runtime_api_input(name) for name in api_files - {requirements})
        or not any(name.startswith("database/migrations/") for name in api_files)
    ):
        raise ReleaseError(
            "Candidate API payload is incomplete or contains unexpected files"
        )
    try:
        if "--hash=sha256:" not in (bundle / "components/api" / requirements).read_text(
            encoding="utf-8"
        ):
            raise ReleaseError("The runtime requirements export is missing hashes")
        for component in FRONTEND_BUILDS:
            validate_static(component, bundle / "components" / component)
    except (OSError, UnicodeError) as exc:
        raise ReleaseError("Unable to verify release component files") from exc
    return manifest


def build_candidate(source: Path, version: str, output: Path) -> dict:
    source = source.resolve(strict=True)
    output = output.parent.resolve(strict=True) / output.name
    if output.is_relative_to(source):
        raise ReleaseError("The output must be outside the source checkout")
    if not VERSION.fullmatch(version) or "-rc." not in version:
        raise ReleaseError("Expected a version such as v1.0.0-rc.1")
    commit = clean_commit(source)
    lock_file = output.parent / ".qingjuan-candidate-build.lock"
    descriptor = os.open(lock_file, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, "r+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if os.path.lexists(output):
            raise ReleaseError("The output already exists")
        with tempfile.TemporaryDirectory(
            prefix=".qingjuan-build-", dir=output.parent
        ) as directory:
            scratch = Path(directory)
            source_copy = scratch / "source"
            bundle = scratch / "candidate"
            npm = ["npm"]
            for kind in ("user", "global"):
                config_file = scratch / f"npm-{kind}.conf"
                config_file.touch()
                npm.extend([f"--{kind}config", str(config_file)])
            api_files = export_build_inputs(source, commit, source_copy)
            api = bundle / "components/api"
            for name in api_files:
                target = api / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source_copy / name, target)
            requirements = api / "backend/requirements-runtime.txt"
            build_command(
                [
                    "uv",
                    "export",
                    "--quiet",
                    "--locked",
                    "--no-dev",
                    "--no-emit-project",
                    "--no-header",
                    "--format",
                    "requirements.txt",
                    "--output-file",
                    str(requirements),
                ],
                source_copy / "backend",
            )

            for component, (project, base) in FRONTEND_BUILDS.items():
                frontend = source_copy / project
                build_command(
                    [
                        *npm,
                        "ci",
                        "--include=dev",
                        "--no-audit",
                        "--no-fund",
                    ],
                    frontend,
                )
                static = bundle / f"components/{component}"
                build_command(
                    [
                        *npm,
                        "run",
                        "build",
                        "--",
                        "--base",
                        base,
                        "--outDir",
                        str(static),
                    ],
                    frontend,
                )

            manifest = {
                "formatVersion": 1,
                "version": version,
                "commit": commit,
                "files": bundle_files(bundle),
            }
            (bundle / "manifest.json").write_text(
                json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
            )
            verify_candidate(bundle)
            if os.path.lexists(output):
                raise ReleaseError("The output already exists")
            bundle.rename(output)
            return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, help="Clean Git checkout to package")
    parser.add_argument("--version", help="Release candidate version")
    parser.add_argument(
        "--output", type=Path, help="New directory outside the checkout"
    )
    parser.add_argument(
        "--verify", type=Path, help="Check an existing candidate bundle"
    )
    args = parser.parse_args()
    if args.verify is not None:
        if any(value is not None for value in (args.source, args.version, args.output)):
            parser.error("--verify cannot be used with the build arguments")
    elif None in (args.source, args.version, args.output):
        parser.error("Use --source, --version and --output together, or use --verify")
    try:
        manifest = (
            verify_candidate(args.verify)
            if args.verify is not None
            else build_candidate(args.source, args.version, args.output)
        )
    except (ReleaseError, OSError, ValueError, tarfile.TarError) as exc:
        print(f"Release candidate check failed: {exc}", file=sys.stderr)
        return 1
    print(
        json.dumps(
            {
                "ok": True,
                "version": manifest["version"],
                "commit": manifest["commit"],
                "fileCount": len(manifest["files"]),
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
