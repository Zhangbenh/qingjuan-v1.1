import hashlib
import json
from pathlib import Path

import pytest

from deploy import release_state as state
from deploy.release_candidate import bundle_files
from deploy.test_release_candidate import write_bundle_payload


def candidate(root: Path, version: str, migrations: int) -> tuple[Path, dict]:
    write_bundle_payload(root)
    (root / "components/api/database/migrations/001_initial.sql").unlink()
    (root / "components/api/backend/app/main.py").write_text(f"# {version}\n")
    web = root / "components/web/index.html"
    web.write_text(f"<!-- web {version} -->\n" + web.read_text())
    ledger = {}
    for index in range(1, migrations + 1):
        name = f"{index:03d}_fixture"
        content = f"-- migration {index}\n"
        (root / f"components/api/database/migrations/{name}.sql").write_text(content)
        ledger[name] = hashlib.sha256(content.encode()).hexdigest()
    manifest = {
        "formatVersion": 1,
        "version": version,
        "commit": "a" * 40,
        "files": bundle_files(root),
    }
    (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return root, ledger


def test_plan_supports_pending_009_and_010_and_rejects_nonprefix_ledger(tmp_path):
    artifact, ledger = candidate(tmp_path / "rc", "v1.0.0-rc.1", 10)
    manifest = state.verify_candidate(artifact)
    applied = dict(list(ledger.items())[:8])
    plan = state.migration_plan(manifest, applied)
    assert plan["applied"] == list(applied)
    assert plan["pending"] == [
        {"version": name, "sha256": digest} for name, digest in list(ledger.items())[8:]
    ]
    assert not state.migration_plan(manifest, ledger)["pending"]
    with pytest.raises(state.StageError, match="gap"):
        state.migration_plan(
            manifest,
            {name: value for name, value in applied.items() if name != "002_fixture"},
        )
    with pytest.raises(state.StageError, match="Applied migration changed"):
        state.migration_plan(manifest, {**applied, "008_fixture": "b" * 64})
    with pytest.raises(state.StageError, match="unknown migration"):
        state.migration_plan(manifest, {**applied, "011_fixture": "c" * 64})


def test_rejects_candidate_with_rewritten_or_unlisted_payload(tmp_path):
    artifact, ledger = candidate(tmp_path / "rc", "v1.0.0-rc.1", 2)
    stage = tmp_path / "stage"
    state.init_stage(stage)
    html = artifact / "components/web/index.html"
    original = html.read_bytes()
    html.write_text("changed", encoding="utf-8")
    with pytest.raises(RuntimeError):
        state.switch(stage, artifact, ledger, ["web"])
    assert not list((stage / "current").iterdir())
    html.write_bytes(original)
    (artifact / "components/web/unlisted.bin").write_text("extra", encoding="utf-8")
    with pytest.raises(RuntimeError):
        state.switch(stage, artifact, ledger, ["web"])
    assert not list((stage / "releases").iterdir())


def test_api_pointer_waits_for_migrations_without_moving_web(tmp_path):
    artifact, _ = candidate(tmp_path / "rc", "v1.0.0-rc.1", 10)
    _, current = candidate(tmp_path / "old", "v0.9.0", 8)
    stage = tmp_path / "stage"
    state.init_stage(stage)
    with pytest.raises(state.StageError, match="requires missing migrations"):
        state.switch(stage, artifact, current, ["web", "api"])
    assert not list((stage / "current").iterdir())
    assert not list((stage / "receipts").iterdir())


def test_switch_and_rollback_selected_components_preserve_other_files(tmp_path):
    old, old_ledger = candidate(tmp_path / "old", "v0.9.0", 8)
    new, ledger = candidate(tmp_path / "rc", "v1.0.0-rc.1", 10)
    stage = tmp_path / "stage"
    state.init_stage(stage)
    state.switch(stage, old, old_ledger, ["web", "api", "pi"])
    web, api, pi = (stage / "current" / key for key in ("web", "api", "pi"))
    before = [path.readlink() for path in (web, api, pi)]
    preserved = tmp_path / "answer-records.json"
    preserved.write_text('[{"answer": "new answer after upgrade"}]', encoding="utf-8")
    snapshot = preserved.read_bytes()

    result = state.switch(stage, new, ledger, ["api", "web"])
    receipt = Path(result["receipt"])
    assert (web / "index.html").read_bytes() == (
        new / "components/web/index.html"
    ).read_bytes()
    assert (api / "backend/app/main.py").read_text() == "# v1.0.0-rc.1\n"
    assert pi.readlink() == before[2]
    with pytest.raises(state.StageError, match="does not cover"):
        state.rollback(stage, receipt, ["pi"])
    state.rollback(stage, receipt, ["web"])
    assert web.readlink() == before[0]
    assert (api / "backend/app/main.py").read_text() == "# v1.0.0-rc.1\n"
    state.rollback(stage, receipt, ["api"])
    assert [path.readlink() for path in (web, api, pi)] == before
    assert preserved.read_bytes() == snapshot


def test_same_version_new_switch_generation_refuses_stale_receipt(tmp_path):
    new, ledger = candidate(tmp_path / "rc", "v1.0.0-rc.1", 10)
    stage = tmp_path / "stage"
    state.init_stage(stage)
    first = state.switch(stage, new, ledger, ["pi"])
    second = state.switch(stage, new, ledger, ["pi"])
    current = stage / "current/pi"
    assert current.is_symlink()
    before = current.readlink()
    with pytest.raises(state.StageError, match="pointer changed"):
        state.rollback(stage, Path(first["receipt"]), ["pi"])
    assert current.readlink() == before
    state.rollback(stage, Path(second["receipt"]), ["pi"])
    state.rollback(stage, Path(first["receipt"]), ["pi"])
    assert not current.is_symlink() and not current.exists()


def test_refuses_nonstage_directory_and_action_on_foreign_receipt(tmp_path):
    artifact, ledger = candidate(tmp_path / "rc", "v1.0.0-rc.1", 10)
    preserved = tmp_path / "shared"
    preserved.mkdir()
    (preserved / "index.html").write_text("existing content", encoding="utf-8")
    with pytest.raises(state.StageError, match="must be empty"):
        state.init_stage(preserved)
    with pytest.raises(state.StageError, match="regular JSON"):
        state.switch(preserved, artifact, ledger, ["web"])
    assert (preserved / "index.html").read_text() == "existing content"
    first, second = tmp_path / "stage1", tmp_path / "stage2"
    state.init_stage(first)
    state.init_stage(second)
    result = state.switch(first, artifact, ledger, ["web"])
    with pytest.raises(state.StageError, match="outside this stage"):
        state.rollback(second, Path(result["receipt"]), ["web"])


def test_partial_pointer_failure_restores_completed_changes(tmp_path, monkeypatch):
    artifact, ledger = candidate(tmp_path / "rc", "v1.0.0-rc.1", 10)
    stage = tmp_path / "stage"
    state.init_stage(stage)
    initial = state.switch(stage, artifact, ledger, ["web", "api"])
    before = [(stage / "current" / key).readlink() for key in ("web", "api")]
    set_target = state._set_target

    def fail_api(path, component, target):
        if component == "api":
            raise OSError("simulated atomic pointer update failure")
        set_target(path, component, target)

    with monkeypatch.context() as patch:
        patch.setattr(state, "_set_target", fail_api)
        with pytest.raises(OSError, match="simulated atomic"):
            state.switch(stage, artifact, ledger, ["web", "api"])
    assert [(stage / "current" / key).readlink() for key in ("web", "api")] == before
    state.rollback(stage, Path(initial["receipt"]), ["web", "api"])
    assert not list((stage / "current").iterdir())
