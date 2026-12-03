"""Evaluate post-processing balance-rule variants on v2 top3 predictions.

For each division's top3 model, predicts test-period samples and compares
log-loss/Brier of the raw probability vs rule-adjusted probabilities:

- current: top3_rate_target_course/distance >= 0.3 criterion
- avg6:    avg_finish_target_course/distance_surface <= 6 criterion
- avg5:    same with <= 5

Usage:
    python evaluate_balance_rule.py [--data dataset_v2.pkl]
"""

import argparse
import pickle

import numpy as np
from sklearn.metrics import brier_score_loss, log_loss

from train_models_by_condition import split_indices_by_race_date


def num(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def recent_perf(features):
    rp = num(features.get('recent_3_class_margin_finish'))
    if rp is None:
        rp = num(features.get('recent_3_avg_finish'))
    return rp


def has_exemption(features):
    previous_margin = features.get('dirt_maiden_previous_margin')
    positive = (
        features.get('dirt_maiden_is_second_dirt_start') == 1
        and features.get('dirt_maiden_previous_surface_is_dirt') == 1
        and features.get('dirt_maiden_previous_last3f_top3') == 1
        and isinstance(previous_margin, (int, float))
        and previous_margin <= 1.0
    )
    shortening = (
        features.get('dirt_maiden_is_second_start_after_distance_drop') == 1
        and features.get('dirt_maiden_previous_surface_is_dirt') == 1
        and features.get('dirt_maiden_previous_good_finish') == 1
    )
    return (
        positive
        or shortening
        or features.get('second_start_decent_course_record') == 1
    )


def adjust(probability, features, mode):
    """mode: 'none' | 'rate' | 'avg5' | 'avg6' | 'avg7'"""
    if mode == 'none':
        return probability
    rp = recent_perf(features)
    if rp is None:
        return probability

    if mode == 'rate':
        course = num(features.get('top3_rate_target_course')) or 0.0
        dist = num(features.get('top3_rate_target_distance')) or 0.0
        has_aptitude = course >= 0.3 or dist >= 0.3
    else:
        threshold = int(mode[3:])
        course = num(features.get('avg_finish_target_course'))
        dist = num(features.get('avg_finish_target_distance_surface'))
        has_aptitude = (
            (course is not None and course <= threshold)
            or (dist is not None and dist <= threshold)
        )

    if rp > 6:
        if has_aptitude:
            return probability * 1.35
        if has_exemption(features):
            return probability
        return probability * 0.3
    return probability


def predict(model_data, features_dict):
    model = model_data['model']
    cols = model_data['feature_columns']
    from feature_engineering import NULL_AS_NAN_FEATURES
    row = []
    for col in cols:
        value = features_dict.get(col)
        if value is None:
            row.append(np.nan if col in NULL_AS_NAN_FEATURES else 0.0)
        else:
            row.append(float(value))
    return float(model.predict(np.array([row]), num_iteration=model.best_iteration)[0])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--data', default='dataset_v2.pkl')
    args = parser.parse_args()

    with open(args.data, 'rb') as f:
        samples = pickle.load(f)['samples']

    modes = ['none', 'rate', 'avg5', 'avg6', 'avg7']
    totals = {m: {'ll': [], 'brier': [], 'n': 0} for m in modes}

    for division in ('maiden', 'condition', 'open', 'gi'):
        path = f'model_v2_{division}_top3.pkl'
        try:
            with open(path, 'rb') as f:
                model_data = pickle.load(f)
        except FileNotFoundError:
            continue
        pool = set(model_data.get('training_pool', [division]))
        sel = [s for s in samples if s['division'] in pool]
        race_ids = [s['race_id'] for s in sel]
        race_dates = [s['race_date'] for s in sel]
        split = split_indices_by_race_date(race_ids, race_dates)
        te = split['indices']['test']
        test_samples = [sel[i] for i in te]
        y = np.array([s['target_top3'] for s in test_samples])

        p = np.array([predict(model_data, s['features']) for s in test_samples])
        print(f'[{division}] pool={sorted(pool)} test n={len(test_samples)} '
              f'base logloss={log_loss(y, p):.4f} brier={brier_score_loss(y, p):.4f}')

        for mode in modes:
            adj = np.clip(np.array([
                adjust(pi, s['features'], mode)
                for pi, s in zip(p, test_samples)
            ]), 0.0, 1.0)
            totals[mode]['ll'].append(log_loss(y, adj, labels=[0, 1]))
            totals[mode]['brier'].append(brier_score_loss(y, adj))
            totals[mode]['n'] += len(test_samples)

    print('\n=== pooled test log-loss / brier (lower is better) ===')
    for mode in modes:
        t = totals[mode]
        print(f'{mode:6s} logloss={np.mean(t["ll"]):.4f} brier={np.mean(t["brier"]):.4f} '
              f'(n={t["n"]})')


if __name__ == '__main__':
    main()
