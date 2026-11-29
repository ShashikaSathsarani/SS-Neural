"""ML routes — pass-through to the LSTM prediction service.

The frontend only ever talks to this backend (via the Vite /api proxy), so it
needs no extra CORS setup or second base URL for the ML service.
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from ..services import ml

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
