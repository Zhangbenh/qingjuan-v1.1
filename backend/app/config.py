"""Runtime settings. The application never loads administrator credentials."""

import math
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

from psycopg.conninfo import conninfo_to_dict, make_conninfo

ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    db_dsn: str = field(repr=False)
    allowed_origins: tuple[str, ...] = ("http://127.0.0.1:5173",)
    external_path_prefix: str = ""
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
    import_max_body_bytes: int = 51 * 1024 * 1024
    import_max_file_bytes: int = 50 * 1024 * 1024
    knowledge_maintainer_ids: tuple[UUID, ...] = ()
    auto_submit_enabled: bool = True
    auto_submit_interval_seconds: float = 5.0
    auto_submit_batch_size: int = 50
    ai_api_key: str = field(default="", repr=False)
    ai_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    ai_model: str = "qwen3-vl-plus"
    matching_enabled: bool = False
    matching_api_key: str = field(default="", repr=False)
    matching_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    matching_model: str = "qwen3-vl-plus"
    matching_timeout_seconds: float = 120.0
    matching_interval_seconds: float = 2.0
    # Release archive boundary. Re-enabling requires a reviewed code change.
    recognition_archived: bool = True
    recognition_enabled: bool = True
    recognition_interval_seconds: float = 2.0
    recognition_max_body_bytes: int = 51 * 1024 * 1024
    recognition_max_file_bytes: int = 10 * 1024 * 1024
    provider_timeout: float = 120.0
    recognition_quality_budget_seconds: float = 180.0
    recognition_root: Path = field(default_factory=lambda: ROOT / ".local-recognitions")
    media_root: Path = field(default_factory=lambda: ROOT / ".local-media")

    def __post_init__(self):
        if not isinstance(self.external_path_prefix, str) or (
            self.external_path_prefix
            and (
                len(self.external_path_prefix) > 200
                or not re.fullmatch(r"(?:/[A-Za-z0-9_-]+)+", self.external_path_prefix)
            )
        ):
            raise ValueError(
                "External path prefix must be empty or an absolute path without a trailing slash"
            )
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
            "import_max_body_bytes",
            "import_max_file_bytes",
            "auto_submit_batch_size",
            "recognition_max_body_bytes",
            "recognition_max_file_bytes",
        ):
            if getattr(self, name) <= 0:
                raise ValueError(f"{name} must be positive")
        if self.pool_max_size < max(self.pool_min_size, 1):
            raise ValueError("Invalid database pool size")
        if (
            not math.isfinite(self.auto_submit_interval_seconds)
            or self.auto_submit_interval_seconds <= 0
        ):
            raise ValueError("Auto-submit interval must be positive")
        object.__setattr__(self, "media_root", Path(self.media_root).expanduser().resolve())
        object.__setattr__(
            self, "recognition_root", Path(self.recognition_root).expanduser().resolve()
        )
        if (
            not math.isfinite(self.recognition_interval_seconds)
            or self.recognition_interval_seconds <= 0
        ):
            raise ValueError("Recognition interval must be positive")
        if not math.isfinite(self.provider_timeout) or self.provider_timeout <= 0:
            raise ValueError("AI timeout must be positive")
        if (
            not math.isfinite(self.recognition_quality_budget_seconds)
            or not 1 <= self.recognition_quality_budget_seconds <= 600
        ):
            raise ValueError("Quality review budget must be between 1 and 600 seconds")
        endpoint = urlsplit(self.ai_base_url)
        if (
            endpoint.scheme != "https"
            or not endpoint.hostname
            or endpoint.username
            or endpoint.password
            or endpoint.query
            or endpoint.fragment
        ):
            raise ValueError("AI endpoint must be a credential-free HTTPS URL")
        if not self.ai_model.strip():
            raise ValueError("AI model is required")
        endpoint = urlsplit(self.matching_base_url)
        if (
            endpoint.scheme != "https"
            or not endpoint.hostname
            or endpoint.username
            or endpoint.password
            or endpoint.query
            or endpoint.fragment
        ):
            raise ValueError("Matching endpoint must be a credential-free HTTPS URL")
        if not self.matching_model.strip() or len(self.matching_model) > 100:
            raise ValueError("Matching model is required")
        if any(
            not math.isfinite(value) or value <= 0
            for value in (self.matching_timeout_seconds, self.matching_interval_seconds)
        ):
            raise ValueError("Matching timing must be positive")

    @property
    def cookie_name(self) -> str:
        return "__Host-qj_session" if self.cookie_secure else "qj_session"

    @property
    def pi_cookie_name(self) -> str:
        return "__Host-qj_pi_session" if self.cookie_secure else "qj_pi_session"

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
        maintainer_ids = os.getenv("QINGJUAN_KNOWLEDGE_MAINTAINER_IDS")
        if maintainer_ids is None:
            maintainer_ids = ""
            maintainer_path = ROOT / ".local-database/knowledge-maintainers.env"
            if maintainer_path.exists():
                for line in maintainer_path.read_text().splitlines():
                    if line.startswith("QINGJUAN_KNOWLEDGE_MAINTAINER_IDS="):
                        maintainer_ids = line.split("=", 1)[1]
        origins = tuple(
            x.strip()
            for x in os.getenv("QINGJUAN_ALLOWED_ORIGINS", "http://127.0.0.1:5173").split(",")
            if x.strip()
        )
        media_location = os.getenv("QINGJUAN_MEDIA_ROOT")
        if media_location is not None and not media_location.strip():
            raise ValueError("Media storage directory cannot be empty")
        # Archived recognition never reads provider credentials or provider-specific environment.
        # The preserved options loader is only for an explicit future release restoration.
        recognition_options = (
            {"recognition_enabled": False}
            if cls.__dataclass_fields__["recognition_archived"].default
            else _recognition_options()
        )
        return cls(
            db_dsn=dsn,
            **recognition_options,
            **_matching_options(),
            auto_submit_enabled=os.getenv("QINGJUAN_AUTO_SUBMIT_ENABLED", "true").lower() == "true",
            auto_submit_interval_seconds=float(
                os.getenv("QINGJUAN_AUTO_SUBMIT_INTERVAL_SECONDS", "5")
            ),
            auto_submit_batch_size=int(os.getenv("QINGJUAN_AUTO_SUBMIT_BATCH_SIZE", "50")),
            knowledge_maintainer_ids=tuple(
                UUID(value.strip()) for value in maintainer_ids.split(",") if value.strip()
            ),
            allowed_origins=origins,
            external_path_prefix=os.getenv("QINGJUAN_EXTERNAL_PATH_PREFIX", ""),
            rate_ip_limit=int(os.getenv("QINGJUAN_RATE_IP_LIMIT", "30")),
            rate_account_limit=int(os.getenv("QINGJUAN_RATE_ACCOUNT_LIMIT", "5")),
            rate_window_seconds=int(os.getenv("QINGJUAN_RATE_WINDOW_SECONDS", "300")),
            cookie_secure=os.getenv("QINGJUAN_COOKIE_SECURE", "false").lower() == "true",
            media_root=Path(media_location)
            if media_location is not None
            else ROOT / ".local-media",
        )


def _private_options(path):
    """Only owner-readable regular private files may supply provider credentials."""
    import stat

    if not path.exists():
        return {}
    info = path.lstat()
    if (
        path.is_symlink()
        or not stat.S_ISREG(info.st_mode)
        or info.st_uid != os.getuid()
        or info.st_mode & 0o077
    ):
        raise ValueError("Matching configuration must be a private owner-only regular file")
    return dict(
        line.split("=", 1)
        for line in path.read_text().splitlines()
        if line.startswith("QINGJUAN_") and "=" in line
    )


def _matching_options():
    if os.getenv("QINGJUAN_MATCHING_ENABLED", "").lower() == "false":
        return {"matching_enabled": False}
    local = _private_options(ROOT / ".local-database/knowledge-matching.env")

    def option(name, default=""):
        return os.getenv(name, local.get(name, default))

    # Credential reuse is opt-in and never changes the archived recognition switch.
    inherited = {}
    if option("QINGJUAN_MATCHING_USE_EXISTING_AI", "false").lower() == "true":
        inherited = _private_options(ROOT / ".local-database/ai.env")
    reuse = option("QINGJUAN_MATCHING_USE_EXISTING_AI", "false").lower() == "true"
    key = option(
        "QINGJUAN_MATCHING_API_KEY",
        os.getenv("QINGJUAN_AI_API_KEY", inherited.get("QINGJUAN_AI_API_KEY", "")) if reuse else "",
    )
    return {
        "matching_enabled": option("QINGJUAN_MATCHING_ENABLED", "true").lower() == "true",
        "matching_api_key": key,
        "matching_base_url": option(
            "QINGJUAN_MATCHING_BASE_URL",
            inherited.get(
                "QINGJUAN_AI_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1"
            ),
        ),
        "matching_model": option(
            "QINGJUAN_MATCHING_MODEL", inherited.get("QINGJUAN_AI_MODEL", "qwen3-vl-plus")
        ),
        "matching_timeout_seconds": float(option("QINGJUAN_MATCHING_TIMEOUT_SECONDS", "120")),
        "matching_interval_seconds": float(option("QINGJUAN_MATCHING_INTERVAL_SECONDS", "2")),
    }


def _recognition_options():
    """Preserved archived configuration loader; ordinary service startup does not call it."""
    ai_local = {}
    ai_path = ROOT / ".local-database/ai.env"
    if ai_path.exists():
        for line in ai_path.read_text().splitlines():
            if line.startswith(
                ("QINGJUAN_AI_API_KEY=", "QINGJUAN_AI_BASE_URL=", "QINGJUAN_AI_MODEL=")
            ):
                key, value = line.split("=", 1)
                ai_local[key] = value
    return {
        "ai_api_key": os.getenv(
            "QINGJUAN_AI_API_KEY",
            os.getenv("DASHSCOPE_API_KEY", ai_local.get("QINGJUAN_AI_API_KEY", "")),
        ),
        "ai_base_url": os.getenv(
            "QINGJUAN_AI_BASE_URL",
            ai_local.get(
                "QINGJUAN_AI_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1"
            ),
        ),
        "ai_model": os.getenv(
            "QINGJUAN_AI_MODEL", ai_local.get("QINGJUAN_AI_MODEL", "qwen3-vl-plus")
        ),
        "recognition_enabled": os.getenv("QINGJUAN_RECOGNITION_ENABLED", "true").lower() == "true",
        "recognition_interval_seconds": float(
            os.getenv("QINGJUAN_RECOGNITION_INTERVAL_SECONDS", "2")
        ),
        "recognition_root": Path(
            os.getenv("QINGJUAN_RECOGNITION_ROOT", str(ROOT / ".local-recognitions"))
        ),
        "provider_timeout": float(os.getenv("QINGJUAN_AI_TIMEOUT_SECONDS", "120")),
        "recognition_quality_budget_seconds": float(
            os.getenv("QINGJUAN_AI_QUALITY_BUDGET_SECONDS", "180")
        ),
    }
