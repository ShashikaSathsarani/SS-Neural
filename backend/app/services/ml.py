"""ML prediction client.

The LSTM direction model runs as its own FastAPI service
(``ML_Model/api/api/predictor.py``, default http://localhost:8001). It is kept
separate because it needs TensorFlow, which is heavy and would slow down and
bloat this backend.

This module is the backend's only link to that service. It:
  * calls the predictor's /predict, /health and /model_info endpoints;
  * caches /predict per closed hourly candle, so many browser tabs polling the
    web app trigger at most one Binance fetch + LSTM run per hour;
  * turns connection failures into a clear "predictor offline" error instead
    of a crash.

The ML output is shown in the UI only. It is deliberately NOT blended into the
rule-based strategy or the paper-trading bot: the model's README notes that
transaction fees exceed its ~54% edge.
"""
from __future__ import annotations

import asyncio
import time
from datetime import datetime, timezone
from typing import Any, Dict, Optional

import httpx

from ..config import settings


class MLServiceError(Exception):
    """Raised when the predictor can't be reached or returns an error."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


_client: Optional[httpx.AsyncClient] = None
_cache: Dict[str, Any] = {"hour": None, "data": None}
_lock = asyncio.Lock()
_RETRY_AFTER_ERROR_S = 60  # don't hammer an offline predictor
_last_error_at = 0.0
_last_error: Optional[MLServiceError] = None


def _get_client() -> httpx.AsyncClient:
    global _client
    if _client is None:
        # /predict fetches 1000 candles from Binance and runs the LSTM,
        # so allow more time than a normal REST call.
        # 60 s leaves room for a slow first Binance fetch on Windows.
        _client = httpx.AsyncClient(base_url=settings.ml_api_url, timeout=60.0)
    return _client


async def close() -> None:
    """Close the shared HTTP client (called on app shutdown)."""
    global _client
    if _client is not None:
        await _client.aclose()
        _client = None


async def _get(path: str) -> Dict[str, Any]:
    try:
        r = await _get_client().get(path)
    except httpx.TimeoutException:
        # Connected, but no answer in time: the predictor IS running.
        raise MLServiceError(
            504,
            f"ML predictor at {settings.ml_api_url} is running but did not answer "
            "within 60 s (it may still be loading the model or waiting on Binance). "
            "Check the ML Predictor window and try again in a minute.",
        )
    except httpx.HTTPError as exc:
        raise MLServiceError(
            503,
            f"ML predictor is offline at {settings.ml_api_url} ({exc.__class__.__name__}). "
            "Start it with: uvicorn api.predictor:app --port 8001",
        )
    if r.status_code != 200:
        try:
            detail = r.json().get("detail", r.text)
        except ValueError:
            detail = r.text
        raise MLServiceError(r.status_code, str(detail))
    return r.json()


def _current_hour() -> str:
    # A new candle closes at the top of every hour; the prediction only
    # changes then, so the cache key is the current UTC hour.
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H")


async def get_prediction(force: bool = False) -> Dict[str, Any]:
    """Return the latest prediction, cached per hourly candle."""
    global _last_error_at, _last_error
    hour = _current_hour()
    if not force and _cache["hour"] == hour and _cache["data"] is not None:
        return _cache["data"]

    async with _lock:
        # Another request may have filled the cache while we waited.
        if not force and _cache["hour"] == hour and _cache["data"] is not None:
            return _cache["data"]
        if (
            not force
            and _last_error is not None
            and time.monotonic() - _last_error_at < _RETRY_AFTER_ERROR_S
        ):
            raise _last_error
        try:
            data = await _get("/predict")
        except MLServiceError as exc:
            _last_error, _last_error_at = exc, time.monotonic()
            raise
        _last_error = None
        _cache["hour"], _cache["data"] = hour, data
        return data


async def get_health() -> Dict[str, Any]:
    return await _get("/health")


async def get_model_info() -> Dict[str, Any]:
    return await _get("/model_info")
