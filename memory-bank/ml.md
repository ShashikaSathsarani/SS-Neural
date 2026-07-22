# ML Memory Bank (Current State)

## What this file is for
This file is the single source of truth for the ML workflow status:
- what we tried
- what worked
- what failed
- what to do next

Updated after the latest restart-and-audit cycle.

## Current objective
Build a 1-hour BTCUSDT model that is:
- non-leaking (predict using only already-closed candles)
- robust under walk-forward validation
- profitable after realistic costs in holdout backtest

## Ground truth about the current codebase
- Primary implementation currently uses scikit-learn HistGradientBoosting as runtime fallback.
- XGBoost imports still exist but unresolved in environment; training continues with fallback and runs successfully.
- Core files:
  - `ML_Model/src/feature_calculate.py`
  - `ML_Model/src/train_models.py`
  - `ML_Model/src/evaluate_trained_model.py`
  - `ML_Model/src/backtest_pnl.py`

## Features in use (15)
- `return_5_normalized`
- `return_30_normalized`
- `rsi_14`
- `adx`
- `atr_normalized`
- `bb_position`
- `dist_from_ema200`
- `dist_from_high_20`
- `dist_from_low_20`
- `volume_ratio`
- `price_vs_vwap`
- `candle_body_ratio`
- `cvd_normalized`
- `hour_sin`
- `hour_cos`

## Label modes now supported
- `fixed`
- `atr_scaled`
- `cost_aware`
- `outcome_target_stop` (implemented by building labels externally and training with `--respect-existing-labels`)

## Major completed work (latest cycle)

### 1) Full reset and rebuild
- Deleted all previous model artifacts and restarted training from scratch.
- Rebuilt processed datasets from raw Binance candles.

### 2) Row-level integrity checks
- Added strict validation scripts and ran them.
- 200-random-row audit passed:
  - feature mismatches: 0
  - label mismatches: 0
- Conclusion: feature engineering and label math are not the primary failure cause.

### 3) Cost-aware labeling
- Added cost-aware thresholds (round-trip cost + edge buffer).
- Retrained and re-evaluated with this labeling.

### 4) Horizon tests
- Added configurable `horizon_bars`.
- Tested 3h and 6h forward labels.

### 5) Binary direction experiments
- Added binary UP/DOWN training.
- Added binary walk-forward validation script (expanding window).

### 6) Trade gating
- Added `min_pred_return` filter in backtest.
- Verified it can improve per-trade quality but often collapses trade count.

### 7) Drift and execution checks
- Added train-vs-holdout feature drift report.
- Added `entry_mode` (`close` vs `next_open`) and reran execution alignment.

### 8) Outcome-based label redesign (priority fix)
- Built outcome-labeled dataset based on target/stop simulation with costs.
- Patched training/evaluation to respect precomputed labels.
- Trained and backtested using these outcome-aligned labels.

## What went well
- Data/feature/label correctness audits passed cleanly.
- Walk-forward discipline and untouched holdout were maintained.
- Entry-mode check was resolved honestly: there is a real close->next_open difference, but effect on PnL is tiny in this dataset/config.
- Binary walk-forward framework is now available and reproducible.
- Outcome-label pipeline is now implemented end-to-end.

## What failed or stayed weak
- Backtest PnL remains negative across tested variants so far.
- Cost-aware and outcome-label designs improved some diagnostics but did not produce robust positive holdout PnL yet.
- `min_pred_return` on older label setups often leaves too few trades to be informative.

## Latest model artifacts
- Latest multiclass outcome-label model:
  - `ML_Model/models/outcome_label_h1/model_1784450480/`
- Latest outcome-label evaluation:
  - `ML_Model/models/outcome_label_h1/latest_evaluation_outcome_label.json`
- Latest outcome-label backtest:
  - `ML_Model/models/outcome_label_h1/backtest_outcome_label_thr045.json`
- Binary walk-forward report:
  - `ML_Model/models/binary_walk_forward_h1_costaware/binary_walk_forward_report.json`

## Key results snapshot (latest)
- Outcome-label holdout classification:
  - accuracy: `0.393056`
  - f1_macro: `0.389845`
- Outcome-label backtest (`thr=0.45`, pessimistic):
  - trades: `110`
  - win_rate: `0.118182`
  - total_pnl_compounded: `-0.307240`

## Current diagnosis
Most evidence now points to limited tradable edge under costs, not a hidden data-engineering bug.

## Next-step policy (agreed)
- Prioritize outcome-aligned labeling workflows over generic threshold sweeps.
- Evaluate improvements under walk-forward + untouched holdout only.
- Treat trade filters as secondary until label/objective alignment is solid.

---

## Detailed Historical Project Summary (Added 2026-07-19)

### Goal
Build an ML system to predict BTC direction (UP/STEADY/DOWN) and price for the next 1-hour candle, using only data available at the close of the current candle, and eventually trade on it live with retraining over time.

### Stage 1 - Initial design and conceptual clarification
What was worked through:
- Clarified that predicting next hour from the latest closed candle is standard walk-forward forecasting and not causality violation.
- Reviewed reference docs and anti-leakage rule: no forward-looking features, no backward-looking labels.
- Discussed periodicity and potential optional day-of-week features (not implemented).
- Discussed retraining options and deferred nowcasting as a future v2 idea.

Outcome:
- Conceptual foundation set.

### Stage 2 - Training data strategy
Decided:
- Around 3 years of hourly data (~26k rows) as starting scale.
- Chronological splits only (no shuffle, no k-fold over mixed time).
- Expanding window chosen over sliding window.
- Weekly retraining cadence selected for eventual live use.

Outcome:
- Offline model-development process was set and used.

### Stage 3 - First baseline model (fixed 0.3% threshold)
Built:
- `train_models.py` and model-serving loader.

Result (first holdout):
- Accuracy high but F1 macro weak due to STEADY dominance.
- Model was close to majority-class behavior and weak on UP/DOWN recall.

Diagnosis:
- Flat 0.3% threshold did not adapt to volatility and overproduced STEADY.

Outcome:
- Failed as usable trading model, but failure mode was correctly identified.

### Stage 4 - Volatility-scaled threshold search (`k * atr_normalized`)
Change:
- Replaced fixed threshold with ATR-scaled threshold.

Process and result:
- Walk-forward based grid/fine search over `k`.
- High `k` collapsed to STEADY majority behavior.
- Very low `k` reduced STEADY too aggressively.
- `k = 0.24` selected as the best stability/quality balance.

Outcome:
- Succeeded and became core labeling choice.

### Stage 5 - Class weighting
Change:
- Added balanced sample weighting with blend strength.

Result:
- Recall distribution became more balanced.
- F1 macro gains were not clearly better than noise.

Outcome:
- Mixed/neutral; useful for class-balance behavior, not a decisive F1 improvement.

### Stage 6 - Feature audit
Method:
- Permutation importance and ablation checks.

Findings:
- Stronger signal from market-structure features.
- Weak candidates (`price_vs_vwap`, `adx`) tested for drop.

Result:
- Dropping weak features produced negligible net change.

Outcome:
- Neutral; simplification optional.

### Stage 7 - Hyperparameter tuning
Method:
- Coarse/fine sweep with the same walk-forward harness.

Result:
- Found a modest, consistent fold-level F1 improvement.

Outcome:
- Succeeded modestly; better than baseline but not a breakthrough.

### Stage 8 - Realistic PnL backtest
Built:
- `backtest_pnl.py` with confidence gating, costs, slippage, and intrabar policy handling.

Result:
- Threshold sweeps remained net negative and often low win-rate.

Outcome:
- Triggered full debugging phase rather than immediate acceptance.

### Stage 9 - Backtest and pipeline debugging
Checks completed:
- Trade sign/target/stop consistency checks passed.
- Intrabar policy sensitivity exists but does not flip strategy positive.
- Calibration experiments did not solve the core issue.
- 200-row independent feature/label audit passed with 0 mismatches.
- 3h/6h horizon tests did not improve results.
- Binary UP/DOWN model re-evaluated properly with walk-forward.
- Feature drift check found no severe drift.
- Entry timing (`close` vs `next_open`) re-run with full precision; difference is real but tiny.
- `min_pred_return` gating tested; too few trades in stricter settings.

Largest structural fix attempted:
- Outcome-based labeling (`build_outcome_labeled_dataset.py`) to align labels with tradable target/stop outcomes.

Outcome:
- Mechanical bug hypotheses mostly ruled out.
- Strategy remains unprofitable under realistic costs in tested setups.

### Current status summary
Confirmed:
- Data cleaning, feature engineering, and label calculations are correct.
- Time-series validation protocol is correctly enforced.
- `k=0.24` remains a strong ATR-scaled baseline choice.
- Several previously suspected explanations (timing, calibration, drift, horizons) are not primary failure causes.

Current reality:
- No validated profitable edge after realistic costs/slippage across tested variants so far.

Open verification item:
- Keep verifying that outcome-label assumptions and backtest target/stop construction stay fully aligned whenever target/stop logic changes.

### Not yet built (still pending)
- Live/paper trading deployment.
- Weekly retraining automation with robust versioning/rollback/hot-swap.
- Two-stage model to predict probability of target-before-stop directly.