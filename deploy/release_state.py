#!/usr/bin/env python3
"""Check a release and rehearse code pointer changes in a local staging directory."""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import shutil
import stat
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

try:
    from .release_candidate import verify_candidate
except ImportError:  # direct script invocation
    from release_candidate import verify_candidate


COMPONENTS = ("web", "api", "pi")
MIGRATION_PREFIX = "components/api/database/migrations/"
MIGRATION_NAME = re.compile(r"([0-9]{3})_[a-z0-9_]+")
CHECKSUM = re.compile(r"[0-9a-f]{64}")
GENERATION = re.compile(r"[0-9a-f]{32}")
MARKER = ".qingjuan-release-stage.json"


class StageError(ValueError):
    pass


def _require(condition, message):
    if not condition:
        raise StageError(message)


def _unique_object(entries):
    result = {}
    for key, value in entries:
        _require(key not in result, "JSON contains a duplicate key")
        result[key] = value
    return result


def _read_json(path: Path):
    _require(not path.is_symlink() and path.is_file(), "Expected a regular JSON file")
    _require(path.stat().st_size <= 1024 * 1024, "JSON file exceeds the staging limit")
    return json.loads(
        path.read_text(encoding="utf-8"), object_pairs_hook=_unique_object
    )


def _write_json(path: Path, value) -> None:
    with path.open("x", encoding="utf-8") as handle:
        json.dump(value, handle, indent=2, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())


def migration_plan(manifest: dict, ledger: dict) -> dict:
    """Require the database ledger to be an exact prefix of the candidate."""
    migrations = {}
    for filename, checksum in sorted(manifest["files"].items()):
        if not filename.startswith(MIGRATION_PREFIX):
            continue
        name = filename.removeprefix(MIGRATION_PREFIX)
        version = name.removesuffix(".sql")
        match = MIGRATION_NAME.fullmatch(version)
        _require(
            name.endswith(".sql") and match, "Invalid migration filename in candidate"
        )
        _require(
            int(match[1]) == len(migrations) + 1, "Migration files must be sequential"
        )
        _require(CHECKSUM.fullmatch(checksum), "Invalid checksum in candidate")
        migrations[version] = checksum
    _require(migrations, "Candidate has no migrations")
    _require(isinstance(ledger, dict), "Migration ledger must be a JSON object")
    for version, checksum in ledger.items():
        _require(
            version in migrations, f"Ledger contains unknown migration {version!r}"
        )
        _require(
            isinstance(checksum, str) and CHECKSUM.fullmatch(checksum),
            f"Ledger checksum is invalid for {version}",
        )
        _require(
            checksum == migrations[version], f"Applied migration changed: {version}"
        )

    applied = list(migrations)[: len(ledger)]
    _require(set(ledger) == set(applied), "Migration ledger has a gap")
    pending = [
        {"version": key, "sha256": migrations[key]}
        for key in list(migrations)[len(ledger) :]
    ]
    return {"version": manifest["version"], "applied": applied, "pending": pending}


def init_stage(stage: Path) -> dict:
    _require(not stage.is_symlink(), "Staging directory cannot be a symbolic link")
    if stage.exists():
        _require(
            stage.is_dir() and not any(stage.iterdir()),
            "Staging directory must be empty",
        )
    else:
        stage.mkdir(mode=0o700)
    for directory in ("current", "receipts", "releases"):
        (stage / directory).mkdir(mode=0o700)
    marker = {"formatVersion": 1, "mode": "local-rehearsal", "stageId": uuid4().hex}
    _write_json(stage / MARKER, marker)
    return marker


@contextmanager
def _locked_stage(stage: Path):
    _require(
        stage.is_dir() and not stage.is_symlink(),
        "Expected an initialized staging directory",
    )
    stage = stage.resolve(strict=True)
    marker = _read_json(stage / MARKER)
    _require(
        isinstance(marker, dict)
        and marker.get("formatVersion") == 1
        and marker.get("mode") == "local-rehearsal"
        and GENERATION.fullmatch(str(marker.get("stageId"))),
        "Invalid staging marker",
    )
    for name in ("current", "receipts", "releases"):
        path = stage / name
        _require(
            path.is_dir() and not path.is_symlink(), "Invalid staging directory layout"
        )
    descriptor = os.open(stage / ".lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, "rb") as handle:
        _require(
            stat.S_ISREG(os.fstat(handle.fileno()).st_mode), "Invalid staging lock"
        )
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield stage, marker["stageId"]


def _components(requested) -> tuple[str, ...]:
    selected = tuple(requested)
    _require(
        selected
        and len(set(selected)) == len(selected)
        and set(selected) <= set(COMPONENTS),
        "Select one or more different components",
    )
    return selected


def _release_target(generation: str, component: str) -> str:
    return f"../releases/{generation}/components/{component}"


def _target_generation(target, component: str) -> str:
    _require(isinstance(target, str), "Invalid release pointer")
    match = re.fullmatch(
        rf"\.\./releases/([0-9a-f]{{32}})/components/{component}", target
    )
    _require(match, "Release pointer escapes the staging releases")
    return match[1]


def _current_target(stage: Path, component: str) -> str | None:
    pointer = stage / "current" / component
    if pointer.is_symlink():
        target = os.readlink(pointer)
        _target_generation(target, component)
        return target
    _require(not pointer.exists(), "Current release path is not a symbolic link")
    return None


def _check_targets(stage: Path, targets: dict) -> None:
    releases = {
        _target_generation(value, key)
        for key, value in targets.items()
        if value is not None
    }
    for generation in sorted(releases):
        verify_candidate(stage / "releases" / generation)


def _set_target(stage: Path, component: str, target: str | None) -> None:
    pointer = stage / "current" / component
    if target is None:
        pointer.unlink(missing_ok=True)
        return
    temporary = pointer.with_name(f".{pointer.name}-{uuid4().hex}")
    temporary.symlink_to(target)
    try:
        os.replace(temporary, pointer)
    finally:
        temporary.unlink(missing_ok=True)


def _change_targets(stage: Path, old: dict, new: dict) -> None:
    for component, target in old.items():
        _require(
            _current_target(stage, component) == target, f"{component} pointer changed"
        )
    changed = []
    try:
        for component, target in new.items():
            _set_target(stage, component, target)
            changed.append(component)
    except OSError:
        for component in reversed(changed):
            _set_target(stage, component, old[component])
        raise


def switch(stage_path: Path, artifact: Path, ledger: dict, requested) -> dict:
    """Copy a verified candidate and atomically replace each selected pointer."""
    selected = _components(requested)
    manifest = verify_candidate(artifact)
    plan = migration_plan(manifest, ledger)
    _require(
        "api" not in selected or not plan["pending"],
        "Candidate API requires missing migrations",
    )
    with _locked_stage(stage_path) as (stage, stage_id):
        old = {key: _current_target(stage, key) for key in selected}
        _check_targets(stage, old)
        generation = uuid4().hex
        releases = stage / "releases"
        with tempfile.TemporaryDirectory(prefix=".copy-", dir=releases) as directory:
            copy = Path(directory) / "candidate"
            shutil.copytree(artifact, copy, symlinks=True)
            _require(
                verify_candidate(copy) == manifest, "Candidate changed while copying"
            )
            os.rename(copy, releases / generation)
        new = {key: _release_target(generation, key) for key in selected}
        receipt_path = stage / "receipts" / f"switch-{generation}.json"
        receipt = {"formatVersion": 1, "stageId": stage_id, "from": old, "to": new}
        _write_json(receipt_path, receipt)
        _change_targets(stage, old, new)
        return {
            "mode": "local-rehearsal",
            "version": manifest["version"],
            "receipt": str(receipt_path),
            "components": selected,
        }


def rollback(stage_path: Path, receipt_path: Path, requested) -> dict:
    """Restore only selected pointers recorded by this stage's switch receipt."""
    selected = _components(requested)
    with _locked_stage(stage_path) as (stage, stage_id):
        _require(not receipt_path.is_symlink(), "Receipt cannot be a symbolic link")
        receipt_path = receipt_path.resolve(strict=True)
        match = re.fullmatch(r"switch-([0-9a-f]{32})\.json", receipt_path.name)
        _require(
            receipt_path.parent == stage / "receipts" and match,
            "Receipt is outside this stage",
        )
        receipt = _read_json(receipt_path)
        _require(
            isinstance(receipt, dict)
            and receipt.get("formatVersion") == 1
            and receipt.get("stageId") == stage_id,
            "Receipt belongs to a different stage",
        )
        previous, switched = receipt.get("from"), receipt.get("to")
        _require(
            isinstance(previous, dict)
            and isinstance(switched, dict)
            and set(selected) <= previous.keys() == switched.keys() <= set(COMPONENTS),
            "Receipt does not cover the selected components",
        )
        old = {key: switched[key] for key in selected}
        new = {key: previous[key] for key in selected}
        _require(
            all(value == _release_target(match[1], key) for key, value in old.items()),
            "Receipt does not match its switch generation",
        )
        _check_targets(stage, new)
        _change_targets(stage, old, new)
        return {"mode": "local-rehearsal", "restored": new}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("verify", "plan", "init", "switch", "rollback"):
        command = commands.add_parser(action)
        if action in ("verify", "plan", "switch"):
            command.add_argument("--artifact", type=Path, required=True)
        if action in ("plan", "switch"):
            command.add_argument("--ledger", type=Path, required=True)
        if action in ("init", "switch", "rollback"):
            command.add_argument("--stage", type=Path, required=True)
        if action in ("switch", "rollback"):
            command.add_argument(
                "--component", choices=COMPONENTS, action="append", required=True
            )
        if action == "rollback":
            command.add_argument("--receipt", type=Path, required=True)
    args = parser.parse_args()
    try:
        match args.action:
            case "verify":
                manifest = verify_candidate(args.artifact)
                result = {
                    "version": manifest["version"],
                    "commit": manifest["commit"],
                    "verifiedFiles": len(manifest["files"]),
                }
            case "plan":
                result = migration_plan(
                    verify_candidate(args.artifact), _read_json(args.ledger)
                )
            case "init":
                result = init_stage(args.stage)
            case "switch":
                result = switch(
                    args.stage, args.artifact, _read_json(args.ledger), args.component
                )
            case "rollback":
                result = rollback(args.stage, args.receipt, args.component)
    except (ValueError, RuntimeError, OSError) as error:
        print(f"Release rehearsal refused: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
