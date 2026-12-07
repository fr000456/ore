"""Temporal holdout evaluation: train on data before cutoff, test on races after.

For each division, report per-race ranking quality of actual top3 horses.
"""
import pickle
from collections import defaultdict

import lightgbm as lgb
import numpy as np

from train_models_v2 import model_params
from train_models_by_condition import prepare_features_for_model

DATASET = 'dataset_v2.pkl'
CUTOFF = '2025/06/01'  # train before, test after


def eval_division(samples, division, target_key):
    tr = [s for s in samples if s['division'] == division and s['race_date'] < CUTOFF]
    te = [s for s in samples if s['division'] == division and s['race_date'] >= CUTOFF]
    if not tr or not te:
        return None
    _, cols = prepare_features_for_model([s['features'] for s in tr])

    def mat(ss):
        rows = []
        for s in ss:
            f = s['features']
            rows.append([
                np.nan if f.get(c) is None else float(f.get(c)) for c in cols
            ])
        return np.array(rows)

    Xtr, Xte = mat(tr), mat(te)
    ytr = np.array([s[target_key] for s in tr], dtype=int)
    if len(np.unique(ytr)) < 2:
        return None
    params = model_params()
    model = lgb.train(params, lgb.Dataset(Xtr, label=ytr), num_boost_round=500)

    races = defaultdict(list)
    for s, x in zip(te, Xte):
        p = float(model.predict(x.reshape(1, -1), num_iteration=model.best_iteration or 500)[0])
        races[s['race_id']].append({
            'p': p, 'top3': s[target_key] == 1,
            'win': s.get('target_win') == 1, 'date': s['race_date'],
        })

    pick_hits, actual_ranks, n_races = [], [], 0
    for rid, horses in races.items():
        horses.sort(key=lambda h: -h['p'])
        for i, h in enumerate(horses):
            h['rank'] = i + 1
        actual = [h for h in horses if h['top3']]
        picks = [h for h in horses if h['rank'] <= 3]
        pick_hits.append(len(set(id(h) for h in actual) & set(id(h) for h in picks)))
        actual_ranks += [h['rank'] for h in actual]
        n_races += 1

    ar = np.array(actual_ranks)
    return {
        'division': division, 'target': target_key,
        'train_n': len(tr), 'test_n': len(te), 'test_races': n_races,
        'top3_in_pick3': float(np.mean([min(h, 3) / 3 for h in pick_hits])),
        'actual_top3_mean_rank': float(ar.mean()),
        'actual_top3_rank<=3': float((ar <= 3).mean()),
        'actual_top3_rank<=5': float((ar <= 5).mean()),
        'actual_top3_rank>10': float((ar > 10).mean()),
    }


def main():
    with open(DATASET, 'rb') as f:
        ds = pickle.load(f)
    samples = ds['samples']
    results = []
    for div in ('gi', 'open', 'condition', 'maiden'):
        for target in ('target_top3', 'target_win'):
            r = eval_division(samples, div, target)
            if r:
                results.append(r)
                print(r, flush=True)
    with open('tmp_holdout_eval.pkl', 'wb') as f:
        pickle.dump(results, f)


if __name__ == '__main__':
    main()
