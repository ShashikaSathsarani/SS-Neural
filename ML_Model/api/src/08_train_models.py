
"""Stage 8 — Leakage-safe logistic regression baseline experiments.

Run from project root:
    python src/08_train_models.py

Requires: numpy, pandas, scikit-learn, joblib

Experiments:
 A_global_all35       : one model, all 35 predictors.
 B_global_fixed_MI    : one model, top K fixed MI; K selected on validation.
 C_regime_all35       : four regime experts, all 35 predictors.
 D_regime_MI          : four regime experts, regime MI top K; each expert's K
                        selected using ONLY that regime's validation rows.

For each fold, selection uses validation outcomes; TEST outcomes are evaluated
only AFTER configuration selection. All models/scalers are trained on TRAIN
rows alone (no retraining on validation). Regimes come from Stage 6, whose
volatility cutoff is computed from fold training data only.
"""

from pathlib import Path
from collections import Counter
import argparse
import json
import re

import joblib
import numpy as np
import pandas as pd
from sklearn.dummy import DummyClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score, balanced_accuracy_score, f1_score,
    roc_auc_score, log_loss, confusion_matrix,
)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parent.parent
FEATURES_FILE = ROOT / 'data/processed/btc_usdt_1h_regime_inputs.csv'
FOLDS_DIR = ROOT / 'data/processed/walk_forward'
SELECTION_DIR = ROOT / 'results/feature_selection'
OUTPUT_DIR = ROOT / 'results/model_training'
MODELS_DIR = ROOT / 'models/stage8'
REGIMES = {0: 'Bear_LowVol', 1: 'Bear_HighVol',
           2: 'Bull_LowVol', 3: 'Bull_HighVol'}
EXPERIMENTS = [
    'A_global_all35', 'B_global_fixed_MI',
    'C_regime_all35', 'D_regime_MI'
]
CANDIDATE_K = [5, 10, 15, 20]
SEED = 42


def load_original(path):
    df = pd.read_csv(path)
    if {'timestamp', 'target'} - set(df.columns):
        raise ValueError('Stage 5 source is missing timestamp/target')
    df['timestamp'] = pd.to_datetime(df['timestamp'], utc=True, errors='raise')
    if (df['timestamp'].isna().any() or not df['timestamp'].is_monotonic_increasing
            or df['timestamp'].duplicated().any()):
        raise ValueError('Stage 5 timestamps must be unique and increasing')
    if not df['target'].isin([0, 1]).all():
        raise ValueError('Stage 5 target must be 0 or 1')
    # Critical: Stage 6 created row_id as Stage 5 position, NOT CSV index.
    df['row_id'] = np.arange(len(df), dtype=np.int64)
    return df.set_index('row_id', drop=False)


def load_fold_members(path, source, features):
    members = pd.read_csv(path)
    required = {'row_id', 'timestamp', 'target', 'regime_id'}
    if required - set(members):
        raise ValueError(f'{path}: missing {required - set(members)}')
    members['timestamp'] = pd.to_datetime(members['timestamp'], utc=True, errors='raise')
    if members['row_id'].duplicated().any():
        raise ValueError(f'{path}: duplicate row IDs')
    if not members['row_id'].isin(source.index).all():
        raise ValueError(f'{path}: invalid source row IDs')
    src = source.loc[members['row_id'].to_numpy()]
    if not np.array_equal(src['timestamp'].to_numpy(), members['timestamp'].to_numpy()):
        raise ValueError(f'{path}: timestamp alignment mismatch')
    if not np.array_equal(src['target'].to_numpy(), members['target'].to_numpy()):
        raise ValueError(f'{path}: target alignment mismatch')
    if not members['regime_id'].isin(REGIMES).all():
        raise ValueError(f'{path}: invalid regime IDs')
    out = members[['row_id', 'timestamp', 'target', 'regime_id']].copy()
    for f in features:
        out[f] = src[f].to_numpy(dtype=float)
    if not np.isfinite(out[features].to_numpy(dtype=float)).all():
        raise ValueError(f'{path}: non-finite feature values')
    if not out['timestamp'].is_monotonic_increasing:
        raise ValueError(f'{path}: unsorted timestamps')
    return out.reset_index(drop=True)


def validate_fold(splits, spec, features, fold):
    for split, expected in [('train', 'training_rows'),
                            ('val', 'validation_rows'), ('test', 'test_rows')]:
        if len(splits[split]) != int(spec[expected]):
            raise ValueError(f'Fold {fold}: {split} row count != Stage 7 JSON')
    for first, second in [('train', 'val'), ('val', 'test')]:
        a, b = splits[first], splits[second]
        if a.empty or b.empty or a['timestamp'].max() >= b['timestamp'].min():
            raise ValueError(f'Fold {fold}: {first}/{second} time overlap')
        # Targets refer to the following hour. A split's final target cannot
        # reach the next split's first observed timestamp.
        if a['timestamp'].max() + pd.Timedelta(hours=1) >= b['timestamp'].min():
            raise ValueError(f'Fold {fold}: label cross-boundary leakage')
    ids = [set(splits[s]['row_id']) for s in ['train', 'val', 'test']]
    if any(ids[i] & ids[j] for i, j in [(0,1), (0,2), (1,2)]):
        raise ValueError(f'Fold {fold}: duplicate row membership across splits')
    if set(spec['all_features_baseline']) != set(features) or len(features) != 35:
        raise ValueError(f'Fold {fold}: invalid 35-feature baseline')


def get_feature_set(spec, method, k, rid=None):
    if method == 'A_global_all35' or method == 'C_regime_all35':
        return list(spec['all_features_baseline'])
    if method == 'B_global_fixed_MI':
        result = spec['fixed']['top_k_sets'][str(k)]
    elif method == 'D_regime_MI':
        result = spec['regime_aware'][REGIMES[rid]]['top_k_sets'][str(k)]
    else:
        raise ValueError(method)
    if len(result) != k or len(set(result)) != k:
        raise ValueError(f'Invalid top-{k} feature list for {method}')
    if not set(result).issubset(spec['all_features_baseline']):
        raise ValueError('Stage 7 contains unknown predictors')
    return list(result)


def make_model(train, features):
    y = train['target'].to_numpy(dtype=int)
    X = train[features].to_numpy(dtype=float)
    if len(train) == 0:
        raise ValueError('Cannot train on zero rows')
    # Always fit preprocessing within TRAIN. Dummy is a transparent fallback
    # if a regime contains a single target class.
    if len(np.unique(y)) < 2:
        pipeline = Pipeline([
            ('scaler', StandardScaler()),
            ('classifier', DummyClassifier(strategy='prior'))
        ])
        fallback = True
    else:
        pipeline = Pipeline([
            ('scaler', StandardScaler()),
            ('classifier', LogisticRegression(max_iter=1000, C=1.0, random_state=SEED))
        ])
        fallback = False
    pipeline.fit(X, y)
    return pipeline, fallback


def predict_positive(model, frame, features):
    if frame.empty:
        return np.empty(0, dtype=float)
    X = frame[features].to_numpy(dtype=float)
    probabilities = model.predict_proba(X)
    # DummyClassifier can have classes_=[0] or [1].
    classes = list(model.named_steps['classifier'].classes_)
    if 1 not in classes:
        return np.zeros(len(frame), dtype=float)
    return probabilities[:, classes.index(1)]


def metrics(y, prob):
    y = np.asarray(y, dtype=int)
    prob = np.asarray(prob, dtype=float)
    if len(y) == 0:
        return {'n': 0, 'accuracy': None, 'balanced_accuracy': None,
                'f1': None, 'roc_auc': None, 'log_loss': None,
                'tn': None, 'fp': None, 'fn': None, 'tp': None}
    if not np.isfinite(prob).all():
        raise ValueError('Non-finite model probabilities')
    pred = (prob >= 0.5).astype(int)
    both = len(np.unique(y)) == 2
    tn, fp, fn, tp = confusion_matrix(y, pred, labels=[0, 1]).ravel()
    return {
        'n': int(len(y)),
        'accuracy': float(accuracy_score(y, pred)),
        # Balanced accuracy is not comparable on a one-class validation subset.
        'balanced_accuracy': float(balanced_accuracy_score(y, pred)) if both else None,
        'f1': float(f1_score(y, pred, zero_division=0)),
        'roc_auc': float(roc_auc_score(y, prob)) if both else None,
        'log_loss': float(log_loss(y, np.clip(prob, 1e-15, 1-1e-15), labels=[0,1])),
        'tn': int(tn), 'fp': int(fp), 'fn': int(fn), 'tp': int(tp),
    }


def pick_best_k(scores):
    # Maximize validation balanced accuracy; tie -> fewer features.
    valid = [row for row in scores if row['balanced_accuracy'] is not None]
    if not valid:
        # If validation has only one target class, choose 10 without looking
        # at test labels. This is an explicit predetermined fallback.
        return 10
    return min(valid, key=lambda row: (-row['balanced_accuracy'], row['k']))['k']


def save_predictions(fold, method, test, probs, out):
    pred = test[['row_id', 'timestamp', 'target', 'regime_id']].copy()
    pred['regime_label'] = pred['regime_id'].map(REGIMES)
    pred['prob_up'] = probs
    pred['pred_up'] = (probs >= 0.5).astype(int)
    pred.insert(0, 'experiment', method)
    pred.insert(0, 'fold', fold)
    pred.to_csv(out / f'fold_{fold:02d}_{method}_test_predictions.csv', index=False)


def process_fold(fold, source, args):
    selection_file = args.selections_dir / f'fold_{fold:02d}_feature_selection.json'
    with open(selection_file, encoding='utf-8') as file:
        spec = json.load(file)
    if spec['fold'] != fold:
        raise ValueError(f'Selection JSON fold mismatch {fold}')
    features = spec['all_features_baseline']
    splits = {s: load_fold_members(args.folds_dir / f'fold_{fold:02d}_{s}.csv',
                                   source, features)
              for s in ('train','val','test')}
    validate_fold(splits, spec, features, fold)
    train, val, test = (splits[x] for x in ('train', 'val', 'test'))
    # Each split's regime must be used as assigned by Stage 6 (never recompute).
    fold_path = args.output_dir / f'fold_{fold:02d}'
    fold_path.mkdir(parents=True, exist_ok=True)
    model_path = args.models_dir / f'fold_{fold:02d}'
    if args.save_models:
        model_path.mkdir(parents=True, exist_ok=True)
    candidates = []
    selected = {}
    predictions = {}
    for method in EXPERIMENTS:
        chosen = {}
        chosen_features = {}
        chosen_models = {}
        chosen_fallbacks = {}
        # Global methods: one shared model per fold.
        if method in ('A_global_all35', 'B_global_fixed_MI'):
            choices = [35] if method == 'A_global_all35' else CANDIDATE_K
            model_by_k = {}
            for k in choices:
                cols = get_feature_set(spec, method, k)
                model, fallback = make_model(train, cols)
                score = metrics(val['target'], predict_positive(model, val, cols))
                candidates.append({'fold': fold, 'experiment': method,
                                   'regime': 'ALL', 'k': k, **score})
                model_by_k[k] = (model, cols, fallback)
            use_k = 35 if method == 'A_global_all35' else pick_best_k(
                [x for x in candidates if x['fold'] == fold and x['experiment'] == method])
            model, cols, fallback = model_by_k[use_k]
            probs = predict_positive(model, test, cols)
            chosen['ALL'] = use_k
            chosen_features['ALL'] = cols
            chosen_models['ALL'] = model
            chosen_fallbacks['ALL'] = fallback
        else:
            # Regime experts are trained ONLY using their training-regime rows.
            probs = np.full(len(test), np.nan, dtype=float)
            for rid, regime_name in REGIMES.items():
                train_r = train.loc[train['regime_id'] == rid]
                val_r = val.loc[val['regime_id'] == rid]
                test_mask = (test['regime_id'] == rid).to_numpy()
                test_r = test.loc[test_mask]
                # Fold 7 regime MI selection already uses training data only.
                choices = [35] if method == 'C_regime_all35' else CANDIDATE_K
                model_by_k = {}
                for k in choices:
                    cols = get_feature_set(spec, method, k, rid)
                    model, fallback = make_model(train_r, cols)
                    score = metrics(val_r['target'], predict_positive(model, val_r, cols))
                    candidates.append({'fold': fold, 'experiment': method,
                                       'regime': regime_name, 'k': k, **score})
                    model_by_k[k] = (model, cols, fallback)
                use_k = 35 if method == 'C_regime_all35' else pick_best_k(
                    [x for x in candidates if x['fold'] == fold
                     and x['experiment'] == method and x['regime'] == regime_name])
                model, cols, fallback = model_by_k[use_k]
                probs[test_mask] = predict_positive(model, test_r, cols)
                chosen[regime_name] = use_k
                chosen_features[regime_name] = cols
                chosen_models[regime_name] = model
                chosen_fallbacks[regime_name] = fallback
            if not np.isfinite(probs).all():
                raise ValueError(f'Fold {fold} {method}: unassigned test predictions')
        selected[method] = {'selected_k': chosen,
                            'selected_features': chosen_features,
                            'single_class_fallback': chosen_fallbacks,
                            'trained_on': 'train_only',
                            'selection_metric': 'validation_balanced_accuracy',
                            'threshold': 0.5}
        if args.save_models:
            for name, model in chosen_models.items():
                joblib.dump(model, model_path / f'{method}_{name}.joblib')
        save_predictions(fold, method, test, probs, fold_path)
        predictions[method] = probs
    # Perform test evaluation ONLY AFTER ALL configs were selected.
    test_results = []
    for method, probs in predictions.items():
        for rid, regime in [(None,'ALL')] + list(REGIMES.items()):
            mask = np.ones(len(test), dtype=bool) if rid is None else (
                test['regime_id'] == rid).to_numpy()
            score = metrics(test.loc[mask,'target'], probs[mask])
            test_results.append({'fold': fold, 'experiment': method,
                                 'regime': regime, **score})
    pd.DataFrame(candidates).to_csv(fold_path / 'validation_candidate_scores.csv', index=False)
    pd.DataFrame(test_results).to_csv(fold_path / 'test_scores.csv', index=False)
    (fold_path / 'selected_configurations.json').write_text(
        json.dumps({'fold': fold, 'configurations': selected}, indent=2), encoding='utf-8')
    return test_results, candidates, selected


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--features', type=Path, default=FEATURES_FILE)
    parser.add_argument('--folds-dir', type=Path, default=FOLDS_DIR)
    parser.add_argument('--selections-dir', type=Path, default=SELECTION_DIR)
    parser.add_argument('--output-dir', type=Path, default=OUTPUT_DIR)
    parser.add_argument('--models-dir', type=Path, default=MODELS_DIR)
    parser.add_argument('--fold', type=int, help='Run just one fold to check first')
    parser.add_argument('--save-models', action='store_true',
                        help='Persist selected trained pipelines as joblib files')
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    source = load_original(args.features)
    files = sorted(args.selections_dir.glob('fold_*_feature_selection.json'))
    ids = []
    for file in files:
        match = re.fullmatch(r'fold_(\d+)_feature_selection\.json', file.name)
        if match:
            ids.append(int(match.group(1)))
    folds = [args.fold] if args.fold else sorted(ids)
    if not folds:
        raise ValueError(f'No selection JSONs in {args.selections_dir}')
    all_results = []
    configs = {}
    for fold in folds:
        fold_results, _, selected = process_fold(fold, source, args)
        all_results.extend(fold_results)
        configs[f'fold_{fold:02d}'] = selected
        overall = [r for r in fold_results if r['regime'] == 'ALL']
        print(f'Fold {fold:02d} | ' + ' | '.join(
            f"{r['experiment']}: BA={r['balanced_accuracy']:.4f}"
            if r['balanced_accuracy'] is not None else f"{r['experiment']}: BA=N/A"
            for r in overall))
    result_df = pd.DataFrame(all_results)
    result_df.to_csv(args.output_dir / 'all_fold_test_scores.csv', index=False)
    (args.output_dir / 'all_selected_configurations.json').write_text(
        json.dumps(configs, indent=2), encoding='utf-8')
    # Fold-level mean/std are descriptive (expanding folds share training data).
    overall = result_df[result_df['regime'] == 'ALL']
    summary = overall.groupby('experiment', as_index=False).agg(
        folds=('fold', 'count'),
        mean_balanced_accuracy=('balanced_accuracy', 'mean'),
        std_balanced_accuracy=('balanced_accuracy', 'std'),
        mean_accuracy=('accuracy', 'mean'),
        mean_f1=('f1', 'mean'),
        mean_roc_auc=('roc_auc', 'mean'),
        mean_log_loss=('log_loss', 'mean'),
    )
    summary.to_csv(args.output_dir / 'experiment_summary.csv', index=False)
    print('\nMean TEST metrics across selected folds:')
    print(summary.to_string(index=False))
    print(f'\nResults saved to: {args.output_dir}')
    print('NOTE: Test data must not be used for feature-count selection or model tuning.')


if __name__ == '__main__':
    main()
