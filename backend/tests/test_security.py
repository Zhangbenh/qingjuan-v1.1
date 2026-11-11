from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Barrier
from unittest.mock import Mock

import psycopg
import pytest

from app.config import Settings
from app.db import Database
from app.errors import ApiError
from app.security import LoginLimiter, check_csrf, check_origin

from .support import ORIGIN


@pytest.mark.parametrize("supplied", [None, "", "wrong", "é" * 43, " " * 43])
def test_invalid_csrf_is_a_public_rejection(supplied):
    with pytest.raises(ApiError) as rejected:
        check_csrf({"csrf_token": "A" * 43}, supplied)
    assert rejected.value.code == "CSRF_INVALID"


def test_valid_csrf_and_exact_origin():
    check_csrf({"csrf_token": "A" * 43}, "A" * 43)
    check_origin({"origin": ORIGIN}, (ORIGIN,))
    check_origin({"referer": ORIGIN + "/live/account"}, (ORIGIN,))
    for request_headers in [
        {},
        {"origin": "null"},
        {"origin": ORIGIN + ".evil.invalid"},
        {"origin": "https://evil.invalid", "referer": ORIGIN + "/live/account"},
    ]:
        with pytest.raises(ApiError) as rejected:
            check_origin(request_headers, (ORIGIN,))
        assert rejected.value.code == "ORIGIN_NOT_ALLOWED"


def test_concurrent_ip_limit_has_atomic_capacity():
    settings = Settings(db_dsn="dbname=unused", rate_ip_limit=5)
    limiter = LoginLimiter(settings, clock=lambda: 0.0)

    def attempt(index):
        try:
            limiter.before(f"account.{index}", "same-client")
            return True
        except ApiError as rejected:
            assert rejected.code == "RATE_LIMITED"
            return False

    with ThreadPoolExecutor(max_workers=16) as executor:
        accepted = list(executor.map(attempt, range(16)))
    assert sum(accepted) == 5


def test_concurrent_same_account_uses_one_limit_across_different_ips():
    settings = Settings(db_dsn="dbname=unused", rate_account_limit=5)
    limiter = LoginLimiter(settings, clock=lambda: 0.0)
    barrier = Barrier(16)

    def attempt(index):
        barrier.wait(timeout=5)
        try:
            limiter.before("same.account", f"192.0.2.{index + 1}")
            return True
        except ApiError as rejected:
            assert rejected.code == "RATE_LIMITED"
            return False

    with ThreadPoolExecutor(max_workers=16) as executor:
        accepted = list(executor.map(attempt, range(16)))
    assert sum(accepted) == 5


def test_cancelled_login_releases_exactly_one_account_slot():
    settings = Settings(db_dsn="dbname=unused", rate_account_limit=5)
    limiter = LoginLimiter(settings, clock=lambda: 0.0)
    for index in range(5):
        limiter.before("same.account", f"192.0.2.{index + 1}")
    with pytest.raises(ApiError) as rejected:
        limiter.before("same.account", "198.51.100.1")
    assert rejected.value.code == "RATE_LIMITED"
    limiter.cancelled("same.account")
    limiter.before("same.account", "198.51.100.2")
    with pytest.raises(ApiError) as rejected_again:
        limiter.before("same.account", "198.51.100.3")
    assert rejected_again.value.code == "RATE_LIMITED"


def test_limiter_capacity_does_not_evict_unexpired_records():
    clock = [0.0]
    settings = Settings(db_dsn="dbname=unused", rate_capacity=1)
    limiter = LoginLimiter(settings, clock=lambda: clock[0])
    limiter.before("first", "client-a")
    limiter.failed("first")
    with pytest.raises(ApiError) as rejected:
        limiter.before("second", "client-b")
    assert rejected.value.code == "RATE_LIMITED"
    clock[0] = 301.0
    limiter.before("second", "client-b")
    limiter.failed("second")


def test_runtime_settings_repr_hides_credentials_and_insecure_mode_is_local():
    settings = Settings(db_dsn="password=do-not-print-this")
    assert "do-not-print-this" not in repr(settings)
    with pytest.raises(ValueError):
        replace(settings, allowed_origins=("http://school.example",))
    secure = replace(settings, allowed_origins=("https://school.example",), cookie_secure=True)
    assert secure.cookie_name == "__Host-qj_session"


@pytest.mark.parametrize(
    "dsn",
    [
        "dbname=not_used user=qingjuan_admin password=fictional-config-only",
        "postgresql://qingjuan_admin:fictional-config-only@127.0.0.1/not_used",
    ],
)
def test_environment_rejects_administrator_dsn_without_disclosing_it(monkeypatch, dsn):
    monkeypatch.setenv("QINGJUAN_DATABASE_URL", dsn)
    with pytest.raises(ValueError) as rejected:
        Settings.from_env()
    assert dsn not in str(rejected.value)
    assert "fictional-config-only" not in str(rejected.value)


@pytest.mark.parametrize(
    "changed",
    [
        {"username": "qingjuan_admin"},
        {"rolsuper": True},
        {"rolcreatedb": True},
        {"rolcreaterole": True},
        {"infra_access": True},
    ],
)
def test_pool_rejects_unsafe_database_identity(changed):
    identity = {
        "username": "qingjuan_app",
        "rolsuper": False,
        "rolcreatedb": False,
        "rolcreaterole": False,
        "infra_access": False,
        **changed,
    }
    connection = Mock()
    connection.execute.return_value.fetchone.return_value = identity
    with pytest.raises(psycopg.OperationalError):
        Database.configure(connection)


def test_pool_accepts_only_restricted_application_identity():
    connection = Mock()
    connection.execute.return_value.fetchone.return_value = {
        "username": "qingjuan_app",
        "rolsuper": False,
        "rolcreatedb": False,
        "rolcreaterole": False,
        "infra_access": False,
    }
    Database.configure(connection)
