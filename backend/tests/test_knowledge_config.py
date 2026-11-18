"""Maintenance authorization persists locally without loading admin credentials."""

from uuid import uuid4

from app import config


def prepare(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setenv(
        "QINGJUAN_DATABASE_URL",
        "host=127.0.0.1 dbname=qingjuan_verify_fixture user=qingjuan_app password=fictional",
    )
    monkeypatch.delenv("QINGJUAN_KNOWLEDGE_MAINTAINER_IDS", raising=False)
    monkeypatch.delenv("QINGJUAN_ALLOWED_ORIGINS", raising=False)
    monkeypatch.delenv("QINGJUAN_MEDIA_ROOT", raising=False)


def test_maintenance_defaults_to_no_authority_without_private_file(monkeypatch, tmp_path):
    prepare(monkeypatch, tmp_path)
    assert config.Settings.from_env().knowledge_maintainer_ids == ()


def test_only_whitelisted_local_key_is_read_and_explicit_env_overrides(monkeypatch, tmp_path):
    prepare(monkeypatch, tmp_path)
    stored, override = uuid4(), uuid4()
    folder = tmp_path / ".local-database"
    folder.mkdir()
    (folder / "knowledge-maintainers.env").write_text(
        "QINGJUAN_ADMIN_PASSWORD=must-not-be-read\nQINGJUAN_KNOWLEDGE_MAINTAINER_IDS="
        + str(stored)
        + "\n"
    )
    assert config.Settings.from_env().knowledge_maintainer_ids == (stored,)
    monkeypatch.setenv("QINGJUAN_KNOWLEDGE_MAINTAINER_IDS", str(override))
    assert config.Settings.from_env().knowledge_maintainer_ids == (override,)
    monkeypatch.setenv("QINGJUAN_KNOWLEDGE_MAINTAINER_IDS", "")
    assert config.Settings.from_env().knowledge_maintainer_ids == ()
