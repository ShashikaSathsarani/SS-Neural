"""ML routes — pass-through to the LSTM prediction service.

The frontend only ever talks to this backend (via the Vite /api proxy), so it
needs no extra CORS setup or second base URL for the ML service.
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from ..config import settings
from ..services import ml
from ..services import ml_eval_store

router = APIRouter(prefix="/api/ml", tags=["ml"])


@router.get("/predict")
async def predict(refresh: bool = Query(False, description="Bypass the hourly cache")):
    """Next-hour BTC/USDT direction prediction (cached per closed candle)."""
    try:
        return await ml.get_prediction(force=refresh)
    except ml.MLServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail)


@router.get("/health")
async def health():
    """Never fails: reports whether the predictor is reachable and loaded."""
    try:
        h = await ml.get_health()
        return {"online": True, **h}
    except ml.MLServiceError as exc:
        return {"online": False, "status": "offline", "model_loaded": False,
                "detail": exc.detail}


@router.get("/model_info")
async def model_info():
    try:
        return await ml.get_model_info()
    except ml.MLServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail)


@router.get("/history")
async def history(limit: int = Query(50, ge=1, le=500)):
    """Most recent logged predictions, newest first, with their outcome
    (PENDING until the next hourly candle closes)."""
    return ml_eval_store.history(limit)


@router.get("/performance")
async def performance():
    """Live accuracy of the model: last 24h / 7d / 30d / all time,
    with baselines, calibration and per-regime results."""
    return ml_eval_store.performance(
        settings.ml_log_retention_days, settings.ml_summary_retention_days
    )
