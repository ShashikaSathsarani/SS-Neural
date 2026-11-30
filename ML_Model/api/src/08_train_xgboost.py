"""Stage 8.2: XGBoost on the SAME four Stage 8 experiments.

Requires src/08_train_models.py from the preceding Logistic Regression stage.
Reuse its split/alignment checks, MI rankings, validation selection, metrics,
per-fold outputs, and model saving; change ONLY the classifier.

From project root:
  pip install xgboost numpy pandas scikit-learn joblib
  python src/08_train_xgboost.py --fold 1
  python src/08_train_xgboost.py
  python src/08_train_xgboost.py --save-models

Results are saved independently in results/xgboost_training/.
"""
from pathlib import Path
import importlib.util
import json
import sys

import numpy as np
from sklearn.dummy import DummyClassifier
from sklearn.pipeline import Pipeline
from xgboost import XGBClassifier

HERE = Path(__file__).resolve().parent
BASE = HERE / '08_train_models.py'
if not BASE.is_file():
    raise FileNotFoundError(
        f'{BASE} not found. Keep the earlier Logistic Regression script in src/.')

spec = importlib.util.spec_from_file_location('stage8_logistic', BASE)
stage8 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(stage8)

# Fixed and deliberately conservative for this first comparison.
# No test-based hyperparameter tuning. XGBoost needs no StandardScaler.
XGB_PARAMS = dict(
    n_estimators=160,
    max_depth=3,
    learning_rate=0.05,
    min_child_weight=10,
    subsample=0.8,
    colsample_bytree=0.8,
    reg_lambda=5.0,
    objective='binary:logistic',
    eval_metric='logloss',
    tree_method='hist',
    random_state=42,
    n_jobs=2,
)


def train_xgboost(frame, features):
    """Fit on TRAIN ONLY; route single-class training to a prior baseline."""
    if frame.empty:
        raise ValueError('Empty regime training set')
    X = frame[features].to_numpy(dtype=float)
    y = frame['target'].to_numpy(dtype=int)
    if not np.isfinite(X).all():
        raise ValueError('Non-finite training features')
    fallback = np.unique(y).size < 2
    clf = (DummyClassifier(strategy='prior') if fallback
           else XGBClassifier(**XGB_PARAMS))
    # Stage 8 prediction helper expects a pipeline step named 'classifier'.
    model = Pipeline([('classifier', clf)])
    model.fit(X, y)
    return model, bool(fallback)


# Retain the exact A/B/C/D experiment structure and validation procedure.
stage8.make_model = train_xgboost

# Keep these outputs separate from the Logistic Regression baseline.
stage8.OUTPUT_DIR = stage8.ROOT / 'results' / 'xgboost_training'
stage8.MODELS_DIR = stage8.ROOT / 'models' / 'stage8_xgboost'

if __name__ == '__main__':
    stage8.main()
