"""Runtime settings. The application never loads administrator credentials."""

import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from psycopg.conninfo import conninfo_to_dict, make_conninfo

ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    db_dsn: str = field(repr=False)
    allowed_origins: tuple[str, ...] = ("http://127.0.0.1:5173",)
    cookie_secure: bool = False
    anon_seconds: int = 900
    idle_seconds: int = 1800
    absolute_seconds: int = 43200
    rate_account_limit: int = 5
    rate_ip_limit: int = 30
    rate_window_seconds: int = 300
    rate_capacity: int = 10000
    pool_min_size: int = 1
    pool_max_size: int = 5
    pool_timeout: float = 3.0
    connect_timeout: int = 3
    max_body_bytes: int = 2 * 1024 * 1024
    upload_max_body_bytes: int = 6 * 1024 * 1024
    media_root: Path = field(default_factory=lambda: ROOT / ".local-media")

    def __post_init__(self):
        if not self.allowed_origins:
            raise ValueError("At least one exact allowed origin is required")
        for origin in self.allowed_origins:
            parsed = urlsplit(origin)
            if (
                parsed.scheme not in {"http", "https"}
                or not parsed.hostname
                or parsed.path
                or parsed.query
                or parsed.fragment
                or parsed.username
                or parsed.password
            ):
                raise ValueError("Allowed origins must be exact HTTP(S) origins")
            if not self.cookie_secure and parsed.hostname not in {"localhost", "127.0.0.1", "::1"}:
                raise ValueError("Insecure cookies are restricted to loopback development")
        for name in (
            "anon_seconds",
            "idle_seconds",
            "absolute_seconds",
            "rate_account_limit",
            "rate_ip_limit",
            "rate_window_seconds",
            "rate_capacity",
            "max_body_bytes",
            "upload_max_body_bytes",
        ):
            if getattr(self, name) <= 0:
                raise ValueError(f"{name} must be positive")
        if self.pool_max_size < max(self.pool_min_size, 1):
            raise ValueError("Invalid database pool size")
        object.__setattr__(self, "media_root", Path(self.media_root).expanduser().resolve())

    @property
    def cookie_name(self) -> str:
        return "__Host-qj_session" if self.cookie_secure else "qj_session"

    @classmethod
    def from_env(cls):
        # Whitelist individual application fields; never forward the admin password.
        dsn = os.getenv("QINGJUAN_DATABASE_URL")
        if not dsn:
            local = {}
            path = ROOT / ".local-database/credentials.env"
            if path.exists():
                for line in path.read_text().splitlines():
                    if line.startswith(("QINGJUAN_DB_PORT=", "QINGJUAN_APP_PASSWORD=")):
                        key, value = line.split("=", 1)
                        local[key] = value
            password = os.getenv("QINGJUAN_APP_PASSWORD", local.get("QINGJUAN_APP_PASSWORD"))
            if not password:
                raise ValueError("Application database credentials are not configured")
            dsn = make_conninfo(
                host=os.getenv("QINGJUAN_DB_HOST", "127.0.0.1"),
                port=os.getenv("QINGJUAN_DB_PORT", local.get("QINGJUAN_DB_PORT", "15433")),
                dbname=os.getenv("QINGJUAN_DB_NAME", "qingjuan"),
                user="qingjuan_app",
                password=password,
            )
        if conninfo_to_dict(dsn).get("user") != "qingjuan_app":
            raise ValueError("The service requires the restricted application database role")
        origins = tuple(
            x.strip()
            for x in os.getenv("QINGJUAN_ALLOWED_ORIGINS", "http://127.0.0.1:5173").split(",")
            if x.strip()
        )
        media_location = os.getenv("QINGJUAN_MEDIA_ROOT")
        if media_location is not None and not media_location.strip():
            raise ValueError("Media storage directory cannot be empty")
        return cls(
            db_dsn=dsn,
            allowed_origins=origins,
            cookie_secure=os.getenv("QINGJUAN_COOKIE_SECURE", "false").lower() == "true",
            media_root=Path(media_location)
            if media_location is not None
            else ROOT / ".local-media",
        )
