"""ML inference placeholder.

This is where a trained sklearn / torch model will plug in later. For now no
model is loaded and :func:`predict` is a no-op so the strategy engine stays
pure and deterministic.

The intended integration point: a future implementation will accept the
strategy ``FeatureSet`` (or a vectorized window of indicator values) and
return a score / label that the signal pipeline can blend with the rule-based
confidence. Until then ``is_ml_enabled`` reports ``False`` so callers can
short-circuit any ML code paths.
"""
from __future__ import annotations

from typing import Any, Dict, Optional
from pathlib import Path
import joblib
import numpy as np

_MODEL_DIR = Path(__file__).resolve().parents[2] / "ML_Model" / "models"
_CLASSIFIER_PATH = _MODEL_DIR / "classifier.joblib"
_REGRESSOR_PATH = _MODEL_DIR / "regressor.joblib"

_clf = None
_reg = None


def _load_models() -> None:
    global _clf, _reg
    if _clf is not None and _reg is not None:
        return
    if _CLASSIFIER_PATH.exists() and _REGRESSOR_PATH.exists():
        try:
            _clf = joblib.load(_CLASSIFIER_PATH)
            _reg = joblib.load(_REGRESSOR_PATH)
        except Exception:
            _clf = None
            _reg = None
    else:
        _clf = None
        _reg = None


def is_ml_enabled() -> bool:
    _load_models()
    return _clf is not None and _reg is not None


def predict(features: Any) -> Optional[Dict[str, Any]]:
    """Run model inference over a single feature vector.

    `features` may be a mapping or sequence matching the expected
    15 feature order. Returns dict with: `direction`, `probs`,
    `predicted_return`, `predicted_close` (if models are available),
    otherwise returns None.
    """
    _load_models()
    if _clf is None or _reg is None:
        return None

    # Convert input into 2D numeric array
    if isinstance(features, dict):
        # maintain the feature order expected by the model pipeline
        FEATURE_COLUMNS = [
            "return_5_normalized",
            "return_30_normalized",
            "rsi_14",
            "adx",
            "atr_normalized",
            "bb_position",
            "dist_from_ema200",
            "dist_from_high_20",
            "dist_from_low_20",
            "volume_ratio",
            "price_vs_vwap",
            "candle_body_ratio",
            "cvd_normalized",
            "hour_sin",
            "hour_cos",
        ]
        try:
            x = np.array([[float(features[k]) for k in FEATURE_COLUMNS]])
        except Exception:
            return None
    else:
        # assume sequence-like
        x = np.asarray(features, dtype=float).reshape(1, -1)

    # Classifier
    try:
        probs = _clf.predict_proba(x)[0].tolist()
        pred_class = int(_clf.predict(x)[0])
        mapping = {0: "DOWN", 1: "STEADY", 2: "UP"}
        direction = mapping.get(pred_class, "STEADY")
    except Exception:
        return None

    # Regressor
    try:
        predicted_return = float(_reg.predict(x)[0])
    except Exception:
        predicted_return = None

    return {
        "direction": direction,
        "probs": probs,
        "predicted_return": predicted_return,
    }
