from __future__ import annotations

from pathlib import Path

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", ".env.local", "../.env", "../.env.local"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Single unified SQLite database path (also honors legacy HISTORY_DB_PATH)
    portfolio_db_path: str = Field(
        default="data/portfolio.sqlite",
        validation_alias=AliasChoices("PORTFOLIO_DB_PATH", "HISTORY_DB_PATH"),
    )

    # SnapTrade Personal API key credentials
    snaptrade_client_id: str = ""
    snaptrade_consumer_key: str = ""

    # Single shared password (also honors legacy DASHBOARD_PASSWORD)
    app_password: str = Field(
        default="",
        validation_alias=AliasChoices("APP_PASSWORD", "DASHBOARD_PASSWORD"),
    )
    session_max_age_days: int = 30
    auth_cookie_secure: str = ""  # "", "true", or "false"

    # Background scheduler
    enable_scheduler: bool = True
    sync_timezone: str = "Asia/Tokyo"
    snapshot_utc_hour: int = 22

    # Optional cross-app navigation link to Cashflow UI
    cashflow_url: str = ""

    # HTTP timeouts
    snaptrade_timeout_seconds: float = 20.0
    yahoo_timeout_seconds: float = 8.0
    fx_timeout_seconds: float = 20.0

    def resolved_db_path(self) -> Path:
        p = Path(self.portfolio_db_path)
        if p.is_absolute():
            return p
        # Resolve relative to project root when running from backend/
        cwd_candidate = (Path.cwd() / p).resolve()
        if cwd_candidate.exists() or Path.cwd().name != "backend":
            return cwd_candidate
        return (Path.cwd().parent / p).resolve()


settings = Settings()
