"""Application configuration.

Values can be overridden via environment variables. We avoid pulling in
``pydantic-settings`` to keep the dependency footprint minimal.
"""
from __future__ import annotations

import os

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

    def __init__(self) -> None:
        self.binance_rest = os.environ.get("BINANCE_REST", BINANCE_REST)
        self.binance_ws_base = os.environ.get("BINANCE_WS_BASE", BINANCE_WS_BASE)
        # Vite dev server (5173) and Vite preview (3000).
        self.cors_origins = ["http://localhost:5173", "http://localhost:3000"]
        # LSTM prediction service (ML_Model/api/api/predictor.py). Runs on its
        # own port because this backend already uses 8000.
        self.ml_api_url = os.environ.get("ML_API_URL", "http://localhost:8001")
        # Live evaluation log (backend/data/ml_eval.db) trimming:
        #   detailed per-hour rows are kept this many days, then folded into
        #   one summary row per day; summaries are kept this many days.
        self.ml_log_retention_days = int(os.environ.get("ML_LOG_RETENTION_DAYS", "90"))
        self.ml_summary_retention_days = int(os.environ.get("ML_SUMMARY_RETENTION_DAYS", "730"))


settings = Settings()
