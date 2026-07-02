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

from typing import Any


def is_ml_enabled() -> bool:
    """Return whether an ML model is currently loaded. Always ``False`` for now."""
    return False


def predict(features: Any) -> None:
    """Run model inference over a feature set.

    Placeholder: returns ``None`` until a model is registered. A future
    implementation will return a prediction score/label to blend with the
    rule-based confidence produced by ``strategy.computeConfidence``.
    """
    return None
