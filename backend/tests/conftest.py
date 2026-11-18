from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

from .support import ORIGIN, seed_records, verification_database


@pytest.fixture(scope="session")
def database():
    with verification_database() as isolated:
        yield isolated


@pytest.fixture
def records(database):
    return seed_records(database)


@pytest.fixture
def settings(database, records, tmp_path):
    return Settings(
        db_dsn=database.app_dsn,
        knowledge_maintainer_ids=(records["teacher_a"],),
        allowed_origins=(ORIGIN,),
        cookie_secure=False,
        pool_min_size=1,
        pool_max_size=5,
        media_root=tmp_path / "media",
        recognition_root=tmp_path / "recognition",
        auto_submit_enabled=False,
    )


@pytest.fixture
def app(settings):
    return create_app(settings)


@pytest.fixture
def client(app):
    with TestClient(app, base_url=ORIGIN, raise_server_exceptions=False) as connection:
        yield connection
