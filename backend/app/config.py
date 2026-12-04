"""Application configuration.

Values can be overridden via environment variables. We avoid pulling in
``pydantic-settings`` to keep the dependency footprint minimal.
"""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

# Load backend/.env (gitignored) so secrets such as the database password
# never live in code. Real environment variables still win over the file.
load_dotenv(Path(__file__).resolve().parents[1] / ".env", override=False)

BINANCE_REST = "https://api.binance.com"
BINANCE_WS_BASE = "wss://stream.binance.com:9443/stream"


class Settings:
    """Runtime settings resolved from the environment."""

    binance_rest: str
    binance_ws_base: str
    cors_origins: list[str]
    ml_api_url: str
    ml_log_retention_days: int
    ml_summary_retention_days: int
    database_url: str | None
    jwt_secret: str | None
    session_hours: int
    signup_code: str | None
    cookie_secure: bool
    app_env: str
    production: bool

    def __init__(self) -> None:
        self.binance_rest = os.environ.get("BINANCE_REST", BINANCE_REST)
        self.binance_ws_base = os.environ.get("BINANCE_WS_BASE", BINANCE_WS_BASE)
        # Vite dev server (5173) and Vite preview (3000).
        self.cors_origins = ["http://localhost:5173", "http://localhost:3000"]
        # LSTM prediction service (ML_Model/api/api/predictor.py). Runs on its
        # own port because this backend already uses 8000.
        self.ml_api_url = os.environ.get("ML_API_URL", "http://localhost:8001")
        # Live evaluation log (PostgreSQL tables ml_predictions / ml_daily_summary) trimming:
        #   detailed per-hour rows are kept this many days, then folded into
        #   one summary row per day; summaries are kept this many days.
        self.ml_log_retention_days = int(os.environ.get("ML_LOG_RETENTION_DAYS", "90"))
        self.ml_summary_retention_days = int(os.environ.get("ML_SUMMARY_RETENTION_DAYS", "730"))
        # PostgreSQL connection, e.g.
        #   postgresql://<user>:<password>@localhost:5432/<database>
        # Set it in backend/.env (see .env.example). Special characters in the
        # password must be URL-encoded (@ -> %40, # -> %23, : -> %3A, / -> %2F).
        self.database_url = os.environ.get("DATABASE_URL")
        # Authentication (see app/services/auth.py):
        #   JWT_SECRET    - long random string that signs login tokens. Required.
        #                   start_app.bat generates one in backend/.env if missing.
        #                   Changing it logs everyone out.
        #   SESSION_HOURS - how long a login lasts (default 7 days).
        #   SIGNUP_CODE   - invite code required to sign up. Empty = sign-up
        #                   disabled (add users with scripts/manage_users.py).
        #   COOKIE_SECURE - "true" when served over HTTPS (cookie sent only via https).
        self.jwt_secret = os.environ.get("JWT_SECRET") or None
        self.session_hours = int(os.environ.get("SESSION_HOURS", "168"))
        self.signup_code = os.environ.get("SIGNUP_CODE") or None
        # APP_ENV=production (set by docker-compose.yml): API docs pages off and
        # secure cookies on by default. Anything else = local development.
        self.app_env = os.environ.get("APP_ENV", "development").strip().lower()
        self.production = self.app_env == "production"
        self.cookie_secure = os.environ.get(
            "COOKIE_SECURE", "true" if self.production else "false"
        ).lower() in ("1", "true", "yes")


settings = Settings()
