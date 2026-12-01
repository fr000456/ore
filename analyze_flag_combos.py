"""Calibration check for 2nd-start flags on a temporal holdout.

Trains v2 top3 models on samples before a cutoff date, predicts samples
after it, then compares mean predicted probability vs actual top3 rate
inside flag x condition subgroups. Reveals whether the model captures
the flag combinations or misses them.
"""

import pickle

import lightgbm as lgb
import numpy as np

from train_models_by_condition import prepare_features_for_model
from train_models_v2 import DIVISION_POOLS, model_params

CUTOFF = '2025/06/28'


def condition_of(r):
    f = r['features']
    n = lambda k: f.get(k)
    num = lambda k: n(k) if isinstance(n(k), (int, float)) else None
    return {
        '近走好調': (num('recent_3_top3_rate') or 0) >= 0.5,
        'コース替わり好調': (num('course_switch_top3_rate') or 0) >= 0.5
        and (num('course_switch_race_count') or 0) >= 2,
        '距離馬場適性': (num('top3_rate_target_distance_surface') or 0) >= 0.5,
        'コース3着内率高': (num('top3_rate_target_course') or 0) >= 0.5,
        'ハイペース適性': (num('high_pace_top3_rate') or 0) >= 0.5
        and (num('high_pace_race_count') or 0) >= 2,
        '前走3着内': num('last_finish') is not None and num('last_finish') <= 3,
        '前走序盤前付け': num('prev_passing_first') is not None
        and num('prev_passing_first') <= 3,
        'クラス下げ': f.get('is_class_down') == 1,
        '未勝利': r['division'] == 'maiden',
        'ダート': r['surface'] == 'ダート',
        '芝': r['surface'] == '芝',
        '短距離': isinstance(r['distance'], (int, float)) and r['distance'] <= 1400,
        '長距離': isinstance(r['distance'], (int, float)) and r['distance'] >= 2000,
    }


def main():
    with open('dataset_v2.pkl', 'rb') as f:
        samples = pickle.load(f)['samples']

    train = [s for s in samples if s['race_date'] < CUTOFF]
    valid = [s for s in samples if s['race_date'] >= CUTOFF]
    print(f'train={len(train)} valid={len(valid)}')

    preds = {}
    for division, (primary, _fallback) in DIVISION_POOLS.items():
        wanted = set(primary)
        tr = [s for s in train if s['division'] in wanted]
        va = [s for s in valid if s['division'] in wanted]
        if len(tr) < 300 or len(va) < 50:
            continue
        Xtr, cols = prepare_features_for_model([s['features'] for s in tr])
        Xva, _ = prepare_features_for_model([s['features'] for s in va])
        ytr = np.array([s['target_top3'] for s in tr], dtype=int)
        model = lgb.train(
            model_params(),
            lgb.Dataset(Xtr, label=ytr),
            num_boost_round=300,
        )
        p = model.predict(Xva)
        for s_row, prob in zip(va, p):
            preds[id(s_row)] = prob
        print(f'{division}: trained on {len(tr)}, predicted {len(va)}')

    # attach predictions
    for s_row in valid:
        s_row['_pred'] = preds.get(id(s_row))
    valid = [s for s in valid if s.get('_pred') is not None]

    flags = {
        '昇級二戦目': 'is_promotion_2nd',
        'ダート二戦目': 'is_dirt_2nd',
        '距離短縮二戦目': 'is_shortening_2nd',
    }
    cond_names = list(condition_of(valid[0]).keys())

    print()
    print('=== フラグ単独: 予測 vs 実績 ===')
    for label, key in flags.items():
        sub = [s for s in valid if s['features'].get(key) == 1]
        if not sub:
            continue
        mp = np.mean([s['_pred'] for s in sub])
        ar = np.mean([s['target_top3'] for s in sub])
        print(f'{label}: n={len(sub)} pred={mp:.3f} actual={ar:.3f} '
              f'gap={ar-mp:+.3f}')

    print()
    print('=== フラグ×条件: 実績-予測ギャップ（|gap|>=0.05, n>=80） ===')
    rows = []
    for label, key in flags.items():
        flagged = [s for s in valid if s['features'].get(key) == 1]
        for cname in cond_names:
            sub = [s for s in flagged if condition_of(s)[cname]]
            if len(sub) < 80:
                continue
            mp = np.mean([s['_pred'] for s in sub])
            ar = np.mean([s['target_top3'] for s in sub])
            rows.append((ar - mp, label, cname, len(sub), mp, ar))
    for gap, label, cname, n_, mp, ar in sorted(rows):
        mark = 'UNDER' if gap > 0.05 else ('OVER' if gap < -0.05 else '')
        print(f'{label} × {cname}: n={n_:5d} pred={mp:.3f} '
              f'actual={ar:.3f} gap={gap:+.3f} {mark}')


if __name__ == '__main__':
    main()
