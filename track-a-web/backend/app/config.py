"""Runtime configuration read from the environment (never from the browser bundle)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


@dataclass(frozen=True)
class Settings:
    app_mode: str = field(default_factory=lambda: _env("APP_MODE", "demo"))
    database_url: str = field(
        default_factory=lambda: _env(
            "DATABASE_URL", "postgresql+psycopg://relief:relief@localhost:5432/relief"
        )
    )
    migration_database_url: str = field(default_factory=lambda: _env("MIGRATION_DATABASE_URL"))
    migrate_on_start: bool = field(default_factory=lambda: _env("MIGRATE_ON_START", "true").lower() == "true")
    allowed_origins: tuple[str, ...] = field(default_factory=lambda: tuple(
        part.strip() for part in _env("ALLOWED_FRONTEND_ORIGINS").split(",") if part.strip()))
    session_secret: str = field(default_factory=lambda: _env("SESSION_SECRET", "dev-only-secret"))
    session_hours: int = field(default_factory=lambda: int(_env("SESSION_HOURS", "12")))
    secure_cookies: bool = field(
        default_factory=lambda: _env("SECURE_COOKIES", "false").lower() == "true"
    )
    demo_password: str = field(default_factory=lambda: _env("DEMO_PASSWORD", ""))
    static_dir: str = field(default_factory=lambda: _env("STATIC_DIR", "/app/static"))

    llm_mode: str = field(default_factory=lambda: _env("LLM_MODE", "auto").lower())
    aigrid_api_key: str = field(default_factory=lambda: _env("AIGRID_API_KEY"))
    aigrid_base_url: str = field(
        default_factory=lambda: _env("AIGRID_BASE_URL", "https://app.ai-grid.io/v1")
    )
    aigrid_model: str = field(default_factory=lambda: _env("AIGRID_MODEL", "Qwen/Qwen3.8-27B"))
    local_llm_base_url: str = field(
        default_factory=lambda: _env("LOCAL_LLM_BASE_URL", "http://llm:8080/v1")
    )
    local_llm_model: str = field(default_factory=lambda: _env("LOCAL_LLM_MODEL", "relief-local"))
    llm_timeout_seconds: float = field(
        default_factory=lambda: float(_env("LLM_TIMEOUT_SECONDS", "10"))
    )
    rate_limit_enabled: bool = field(
        default_factory=lambda: _env("RATE_LIMIT_ENABLED", "true").lower() == "true"
    )

    def validate_server(self):
        from urllib.parse import urlsplit
        for origin in self.allowed_origins:
            parts = urlsplit(origin)
            if parts.scheme not in ("https","http") or not parts.netloc or parts.path or parts.query or parts.fragment or parts.username or "*" in origin:
                raise ValueError("Use exact frontend origins in ALLOWED_FRONTEND_ORIGINS.")
        if self.app_mode in ("production", "staging"):
            if len(self.session_secret) < 32 or not self.secure_cookies:
                raise ValueError("Hosted modes require a strong SESSION_SECRET and SECURE_COOKIES=true.")

    @property
    def migration_url(self):
        return self.migration_database_url or self.database_url

    # Business limits (prototype decisions).
    max_text_chars: int = 4000
    planner_time_budget_s: float = 2.0
    plan_ttl_minutes: int = 15
    stale_event_hours: int = 24
    default_page_size: int = 25
    max_page_size: int = 100


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings


def reset_settings() -> None:
    """Re-read the environment (used by tests)."""
    global _settings
    _settings = None
