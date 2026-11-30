"""Train v2 prediction models: 4 race divisions x 2 targets (top3 / win).

Reads dataset_v2.pkl produced by build_dataset.py and trains one LightGBM
binary model per (division, target) pair with a chronological race-date
split. Divisions with too few samples fall back to pooling with the next
larger division.

Usage:
    python train_models_v2.py [--data dataset_v2.pkl] [--out-prefix model_v2]
"""

import argparse
import json
import os
import pickle

import lightgbm as lgb
import numpy as np
from sklearn.metrics import brier_score_loss, log_loss, roc_auc_score

from train_models_by_condition import (
    prepare_features_for_model,
    split_indices_by_race_date,
)

MIN_SAMPLES = 300
MIN_RACES = 20

# Which divisions each model may train on, in fallback order.
DIVISION_POOLS = {
    'maiden': (['maiden'], ['maiden', 'condition']),
    'condition': (['condition'], ['condition', 'maiden', 'open']),
    'open': (['open'], ['open', 'condition', 'gi']),
    'gi': (['gi', 'open'], ['gi', 'open', 'condition']),
}
TARGETS = ('top3', 'win')


def model_params():
    return {
        'objective': 'binary',
        'metric': 'binary_logloss',
        'boosting_type': 'gbdt',
        'learning_rate': 0.05,
        'num_leaves': 31,
        'max_depth': -1,
        'min_child_samples': 20,
        'subsample': 0.8,
        'colsample_bytree': 0.8,
        'verbose': -1,
    }


def select_samples(samples, divisions):
    wanted = set(divisions)
    return [s for s in samples if s['division'] in wanted]


def build_xy(selected):
    X, feature_columns = prepare_features_for_model(
        [s['features'] for s in selected]
    )
    race_ids = [s['race_id'] for s in selected]
    race_dates = [s['race_date'] for s in selected]
    return X, race_ids, race_dates, feature_columns


def evaluate(y_true, y_pred):
    result = {
        'samples': int(len(y_true)),
        'positive_rate': float(np.mean(y_true)),
        'mean_predicted': float(np.mean(y_pred)),
        'log_loss': float(log_loss(y_true, y_pred, labels=[0, 1])),
        'brier_score': float(brier_score_loss(y_true, y_pred)),
    }
    if len(np.unique(y_true)) > 1:
        result['roc_auc'] = float(roc_auc_score(y_true, y_pred))
    else:
        result['roc_auc'] = None
    return result


def train_one(X, y, race_ids, race_dates, params):
    split = split_indices_by_race_date(race_ids, race_dates)
    tr, va, te = (split['indices'][k] for k in ('train', 'validation', 'test'))

    train_data = lgb.Dataset(X[tr], label=y[tr])
    valid_data = lgb.Dataset(X[va], label=y[va], reference=train_data)
    valid_model = lgb.train(
        params,
        train_data,
        num_boost_round=1000,
        valid_sets=[valid_data],
        callbacks=[lgb.early_stopping(stopping_rounds=50, verbose=False)],
    )
    best_iteration = valid_model.best_iteration or 1000

    y_pred_test = valid_model.predict(X[te], num_iteration=best_iteration)
    test_eval = evaluate(y[te], y_pred_test)
    test_eval['date_ranges'] = split['date_ranges']
    test_eval['race_counts'] = split['race_counts']
    test_eval['best_iteration'] = int(best_iteration)

    # Refit on all data with the validation-selected iteration count.
    production = lgb.train(
        params,
        lgb.Dataset(X, label=y),
        num_boost_round=best_iteration,
    )
    return production, test_eval


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--data', default='dataset_v2.pkl')
    parser.add_argument('--out-prefix', default='model_v2')
    args = parser.parse_args()

    with open(args.data, 'rb') as f:
        dataset = pickle.load(f)
    samples = dataset['samples']
    print(f"Loaded {len(samples)} samples "
          f"(built {dataset['meta'].get('built_at', '?')})")

    params = model_params()
    manifest = {'data': args.data, 'models': {}}

    for division in DIVISION_POOLS:
        primary, fallback = DIVISION_POOLS[division]
        for pool_name, pool in (('primary', primary), ('fallback', fallback)):
            selected = select_samples(samples, pool)
            if len(selected) < MIN_SAMPLES:
                continue
            try:
                X, race_ids, race_dates, feature_columns = build_xy(selected)
                split_check = split_indices_by_race_date(race_ids, race_dates)
            except ValueError as e:
                print(f'[{division}/{pool_name}] skipped: {e}')
                continue

            n_races = len(set(race_ids))
            if n_races < MIN_RACES:
                print(f'[{division}/{pool_name}] skipped: only {n_races} races')
                continue

            print(f'[{division}/{pool_name}] {len(selected)} samples, '
                  f'{n_races} races, {len(feature_columns)} features')

            for target_key, target_label in (
                ('target_top3', 'top3'),
                ('target_win', 'win'),
            ):
                y = np.array([s[target_key] for s in selected], dtype=int)
                if len(np.unique(y)) < 2:
                    print(f'  {target_label}: single class, skipped')
                    continue
                model, evaluation = train_one(
                    X, y, race_ids, race_dates, params
                )
                filename = f'{args.out_prefix}_{division}_{target_label}.pkl'
                with open(filename, 'wb') as f:
                    pickle.dump({
                        'model': model,
                        'feature_columns': feature_columns,
                        'division': division,
                        'target': target_label,
                        'training_pool': pool,
                        'evaluation': evaluation,
                    }, f)
                manifest['models'][f'{division}_{target_label}'] = {
                    'file': filename,
                    'pool': pool_name,
                    'pool_divisions': pool,
                    'samples': len(selected),
                    'evaluation': evaluation,
                }
                print(
                    f'  {target_label}: LogLoss={evaluation["log_loss"]:.4f} '
                    f'Brier={evaluation["brier_score"]:.4f} '
                    f'AUC={evaluation.get("roc_auc")} '
                    f'iters={evaluation["best_iteration"]}'
                )
            break  # primary pool succeeded; no need to try fallback
        else:
            print(f'[{division}] no pool had enough data')

    manifest_path = f'{args.out_prefix}_manifest.json'
    with open(manifest_path, 'w', encoding='utf-8') as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    print(f'Manifest saved: {manifest_path}')


if __name__ == '__main__':
    main()
