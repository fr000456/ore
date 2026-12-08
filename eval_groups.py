"""Step1: favorite/longshot x division analysis on temporal holdout.

For each division, train top3 model on pre-cutoff data, predict test races,
then split horses into favorite/longshot (avg_popularity threshold) and
measure:
- actual top3 capture rate within each group
- effect of each post-hoc adjustment (on/off) per group
"""
import pickle
from collections import defaultdict

import lightgbm as lgb
import numpy as np

from train_models_v2 import model_params
from train_models_by_condition import prepare_features_for_model
from feature_engineering import (
    apply_course_winless_top3_penalty,
    apply_condition_win_stability_adjustment,
    apply_same_class_record_boost,
)

DATASET = 'dataset_v2.pkl'
CUTOFF = '2025/06/01'
LS_POP = 6.0  # avg_popularity >= 6 => longshot


def apply_adjustments(p, features, division, mode):
    """mode: 'all' | 'none' | 'no_winless' | 'no_stability' | 'no_class'
    (leave-one-out ablation of each adjustment)."""
    if mode == 'none':
        return p
    if mode != 'no_winless':
        p = apply_course_winless_top3_penalty(p, features)
    if mode != 'no_stability':
        p = apply_condition_win_stability_adjustment(p, features)
    if mode != 'no_class' and division == 'condition':
        p = apply_same_class_record_boost(p, features)
    return p


def eval_division(samples, division):
    tr = [s for s in samples if s['division'] == division and s['race_date'] < CUTOFF]
    te = [s for s in samples if s['division'] == division and s['race_date'] >= CUTOFF]
    if not tr or not te:
        return None
    _, cols = prepare_features_for_model([s['features'] for s in tr])

    def mat(ss):
        return np.array([
            [np.nan if s['features'].get(c) is None else float(s['features'].get(c)) for c in cols]
            for s in ss
        ])

    Xtr, Xte = mat(tr), mat(te)
    ytr = np.array([s['target_top3'] for s in tr], dtype=int)
    if len(np.unique(ytr)) < 2:
        return None
    params = model_params()
    model = lgb.train(params, lgb.Dataset(Xtr, label=ytr), num_boost_round=500)

    races = defaultdict(list)
    for s, x in zip(te, Xte):
        raw = float(model.predict(x.reshape(1, -1), num_iteration=500)[0])
        ap = s['features'].get('avg_popularity')
        races[s['race_id']].append({
            'p_raw': raw,
            'features': s['features'],
            'top3': s['target_top3'] == 1,
            'avg_pop': float(ap) if ap is not None else None,
        })

    modes = ['all', 'none', 'no_winless', 'no_stability', 'no_class']
    out = {'division': division, 'test_races': len(races)}
    for mode in modes:
        for grp_name, is_ls in [('fav', lambda h: not h['is_ls']), ('ls', lambda h: h['is_ls'])]:
            cap_hits, n_actual = [], 0
            for rid, horses in races.items():
                for h in horses:
                    h['is_ls'] = h['avg_pop'] is not None and h['avg_pop'] >= LS_POP
                scored = []
                for h in horses:
                    p = apply_adjustments(h['p_raw'], h['features'], division, mode)
                    scored.append((p, h))
                scored.sort(key=lambda t: -t[0])
                grp = [t for t in scored if is_ls(t[1])]
                actual = [t for t in grp if t[1]['top3']]
                picks = grp[:3]
                n_actual += len(actual)
                cap_hits.append(len({id(t[1]) for t in actual} & {id(t[1]) for t in picks}))
            out[f'{mode}_{grp_name}'] = {
                'cap3': round(float(np.mean([min(h, 3) / 3 for h in cap_hits])), 4) if cap_hits else None,
                'actual_top3': n_actual,
            }
    return out


def main():
    with open(DATASET, 'rb') as f:
        ds = pickle.load(f)
    results = []
    for div in ('gi', 'open', 'condition', 'maiden'):
        r = eval_division(ds['samples'], div)
        if r:
            results.append(r)
            print(div, flush=True)
            for k, v in r.items():
                if isinstance(v, dict):
                    print(f"  {k:20s} cap3={v['cap3']} actual={v['actual_top3']}", flush=True)
    with open('tmp_group_eval.pkl', 'wb') as f:
        pickle.dump(results, f)


if __name__ == '__main__':
    main()
