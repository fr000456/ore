"""Analyze whether v2 top3 predictions can identify longshot (ana) horses.

For each division's top3 model, predicts test-period samples and reports:
- correlation between predicted prob and last_popularity
- actual top3 rate by predicted-prob decile, split by popularity bucket
- how often high-prob longshots (pop>=9) actually hit top3

Usage:
    python analyze_longshot.py [--data dataset_v2.pkl]
"""

import argparse
import pickle

import numpy as np

from feature_engineering import NULL_AS_NAN_FEATURES
from train_models_by_condition import split_indices_by_race_date


def predict(model_data, features_dict):
    model = model_data['model']
    row = []
    for col in model_data['feature_columns']:
        value = features_dict.get(col)
        if value is None:
            row.append(np.nan if col in NULL_AS_NAN_FEATURES else 0.0)
        else:
            row.append(float(value))
    return float(model.predict(np.array([row]), num_iteration=model.best_iteration)[0])


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--data', default='dataset_v2.pkl')
    args = parser.parse_args()

    with open(args.data, 'rb') as f:
        samples = pickle.load(f)['samples']

    all_rows = []
    for division in ('maiden', 'condition', 'open', 'gi'):
        try:
            with open(f'model_v2_{division}_top3.pkl', 'rb') as f:
                model_data = pickle.load(f)
        except FileNotFoundError:
            continue
        pool = set(model_data.get('training_pool', [division]))
        sel = [s for s in samples if s['division'] in pool]
        split = split_indices_by_race_date(
            [s['race_id'] for s in sel], [s['race_date'] for s in sel]
        )
        te = split['indices']['test']
        test_samples = [sel[i] for i in te]
        for s in test_samples:
            p = predict(model_data, s['features'])
            pop = num(s['features'].get('last_popularity'))
            all_rows.append((p, pop, s['target_top3'], division))
        print(f'{division}: predicted {len(test_samples)} test samples')

    p = np.array([r[0] for r in all_rows])
    pop = np.array([r[1] if r[1] is not None else np.nan for r in all_rows])
    y = np.array([r[2] for r in all_rows])
    mask = ~np.isnan(pop)
    print(f'\ntotal={len(all_rows)}, with popularity={mask.sum()}')
    print('corr(pred, popularity) = %.3f' % np.corrcoef(p[mask], pop[mask])[0, 1])

    # 予測確率デシル × 人気帯での実top3率
    order = np.argsort(-p)
    deciles = np.array_split(order, 10)
    print('\n=== 予測確率デシル別 (popularity帯ごとの実top3率) ===')
    print('decile |   <=3人気   |  4-8人気   |   9+人気   |   全体')
    for i, idx in enumerate(deciles):
        cells = []
        for lo, hi in [(1, 3), (4, 8), (9, 99)]:
            sub = [j for j in idx if not np.isnan(pop[j]) and lo <= pop[j] <= hi]
            cells.append(np.mean([y[j] for j in sub]) if sub else float('nan'))
        allv = [y[j] for j in idx]
        print('D%d(%5.1f%%) | %7.3f(n%4d) | %7.3f(n%4d) | %7.3f(n%4d) | %.3f' % (
            i + 1, 100 * p[idx].mean(),
            cells[0], sum(1 for j in idx if not np.isnan(pop[j]) and pop[j] <= 3),
            cells[1], sum(1 for j in idx if not np.isnan(pop[j]) and 4 <= pop[j] <= 8),
            cells[2], sum(1 for j in idx if not np.isnan(pop[j]) and pop[j] >= 9),
            np.mean(allv)))

    # 穴馬指標: 人気9+の中で予測確率上位の実top3率 vs 全体
    longshot = np.array([not np.isnan(pop[j]) and pop[j] >= 9 for j in range(len(all_rows))])
    ls_idx = np.where(longshot)[0]
    ls_p = p[ls_idx]
    q75 = np.quantile(ls_p, 0.75)
    top_q = ls_idx[ls_p >= q75]
    print('\n=== 人気9+の馬 ===')
    print('n=%d base top3=%.3f' % (len(ls_idx), y[ls_idx].mean()))
    print('予測上位25%%: n=%d top3=%.3f (lift %+.3f)' % (
        len(top_q), y[top_q].mean(), y[top_q].mean() - y[ls_idx].mean()))
    # さらに厳しく: 予測確率絶対値で上位
    for th in [0.3, 0.4, 0.5]:
        sub = ls_idx[p[ls_idx] >= th]
        if len(sub):
            print('  pred>=%.1f: n=%d top3=%.3f' % (th, len(sub), y[sub].mean()))


if __name__ == '__main__':
    main()
