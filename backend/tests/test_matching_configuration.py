"""Provider configuration remains separate from the archived recognition release."""

import pytest

from app import config


@pytest.fixture
def private_root(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "ROOT", tmp_path)
    for name in list(config.os.environ):
        if name.startswith(("QINGJUAN_MATCHING_", "QINGJUAN_AI_")):
            monkeypatch.delenv(name)
    root = tmp_path / ".local-database"
    root.mkdir()
    return root


def write_private(path, text):
    path.write_text(text)
    path.chmod(0o600)


def test_independent_matching_config_and_explicit_legacy_key_reuse(private_root):
    write_private(
        private_root / "ai.env",
        "QINGJUAN_AI_API_KEY=fixture-not-a-real-key\nQINGJUAN_AI_MODEL=qwen3-vl-plus\n",
    )
    assert config._matching_options()["matching_api_key"] == ""
    write_private(
        private_root / "knowledge-matching.env", "QINGJUAN_MATCHING_USE_EXISTING_AI=true\n"
    )
    options = config._matching_options()
    assert options["matching_api_key"] == "fixture-not-a-real-key"
    assert options["matching_enabled"] and options["matching_model"] == "qwen3.7-plus"
    assert config.Settings.__dataclass_fields__["recognition_archived"].default is True
    assert "recognition_enabled" not in options


def test_zip_model_default_and_matching_override_keep_archived_vision_independent(
    private_root, monkeypatch
):
    assert config.Settings(db_dsn="").matching_model == "qwen3.7-plus"
    assert config.Settings(db_dsn="").ai_model == "qwen3-vl-plus"
    assert config._matching_options()["matching_model"] == "qwen3.7-plus"
    write_private(
        private_root / "knowledge-matching.env",
        "QINGJUAN_MATCHING_MODEL=fixture-configured-model\n",
    )
    assert config._matching_options()["matching_model"] == "fixture-configured-model"
    monkeypatch.setenv("QINGJUAN_MATCHING_MODEL", "fixture-runtime-model")
    assert config._matching_options()["matching_model"] == "fixture-runtime-model"


def test_unsafe_private_file_rejected_and_explicit_disabled_never_loads_keys(
    private_root, monkeypatch
):
    path = private_root / "knowledge-matching.env"
    write_private(path, "QINGJUAN_MATCHING_API_KEY=fixture-only\n")
    path.chmod(0o644)
    with pytest.raises(ValueError, match="owner-only"):
        config._matching_options()
    monkeypatch.setenv("QINGJUAN_MATCHING_ENABLED", "false")
    assert config._matching_options() == {"matching_enabled": False}


def test_private_key_never_in_settings_representation(settings, private_root):
    from dataclasses import replace

    safe = replace(settings, matching_api_key="private-fixture-value")
    assert "private-fixture-value" not in repr(safe)
    with pytest.raises(ValueError, match="HTTPS"):
        replace(settings, matching_base_url="https://secret@example.com/api")
    with pytest.raises(ValueError, match="positive"):
        replace(settings, matching_timeout_seconds=float("inf"))
