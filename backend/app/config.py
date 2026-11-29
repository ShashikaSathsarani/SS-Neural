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

    def __init__(self) -> None:
        self.binance_rest = os.environ.get("BINANCE_REST", BINANCE_REST)
        self.binance_ws_base = os.environ.get("BINANCE_WS_BASE", BINANCE_WS_BASE)
        # Vite dev server (5173) and Vite preview (3000).
        self.cors_origins = ["http://localhost:5173", "http://localhost:3000"]
        # LSTM prediction service (ML_Model/api/api/predictor.py). Runs on its
        # own port because this backend already uses 8000.
        self.ml_api_url = os.environ.get("ML_API_URL", "http://localhost:8001")


settings = Settings()
