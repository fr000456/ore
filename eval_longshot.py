"""Can the model pick longshots? Evaluate ranking WITHIN unpopular horses.

For each test race, restrict to 'longshot' horses (avg_popularity >= TH or
bottom half by win count), then check where actual top3 longshots rank
by model prob vs random baseline.
"""
import pickle
from collections import defaultdict

import lightgbm as lgb
import numpy as np

from train_models_v2 import model_params
from train_models_by_condition import prepare_features_for_model

DATASET = 'dataset_v2.pkl'
CUTOFF = '2025/06/01'
AVG_POP_THRESHOLD = 6.0  # career avg popularity >=6 = historically unpopular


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
        p = float(model.predict(x.reshape(1, -1), num_iteration=500)[0])
        ap = s['features'].get('avg_popularity')
        races[s['race_id']].append({
            'p': p, 'top3': s['target_top3'] == 1,
            'avg_pop': float(ap) if ap is not None else None,
        })

    # within-longshot analysis
    res = {'division': division, 'test_races': len(races)}
    for thr_name, is_ls in [
        ('pop>=6', lambda h: h['avg_pop'] is not None and h['avg_pop'] >= AVG_POP_THRESHOLD),
        ('pop>=8', lambda h: h['avg_pop'] is not None and h['avg_pop'] >= 8.0),
    ]:
        hits_top1, hits_top3, n_ls_top3, n_races_with_ls = 0, 0, 0, 0
        rank_list = []
        for rid, horses in races.items():
            ls = [h for h in horses if is_ls(h)]
            if len(ls) < 2:
                continue
            n_races_with_ls += 1
            actual_ls = [h for h in ls if h['top3']]
            n_ls_top3 += len(actual_ls)
            ls_sorted = sorted(ls, key=lambda h: -h['p'])
            for i, h in enumerate(ls_sorted):
                h['rk'] = i + 1
            if actual_ls:
                best = min(h['rk'] for h in actual_ls)
                hits_top1 += int(best == 1)
                hits_top3 += int(best <= min(3, len(ls)))
                rank_list += [h['rk'] for h in actual_ls]
        res[thr_name] = {
            'races': n_races_with_ls,
            'actual_ls_top3': n_ls_top3,
            'best_ls_rank==1': hits_top1,
            'best_ls_rank<=3': hits_top3,
            'mean_ls_rank': float(np.mean(rank_list)) if rank_list else None,
        }
    return res


def main():
    with open(DATASET, 'rb') as f:
        ds = pickle.load(f)
    results = []
    for div in ('gi', 'open', 'condition', 'maiden'):
        r = eval_division(ds['samples'], div)
        if r:
            results.append(r)
            print(r, flush=True)
    with open('tmp_longshot_eval.pkl', 'wb') as f:
        pickle.dump(results, f)


if __name__ == '__main__':
    main()
