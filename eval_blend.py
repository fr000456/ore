"""Compare ranking strategies on temporal holdout:
top3 prob / win prob / blends (prob sum, rank blend, geometric mean).
"""
import pickle
from collections import defaultdict

import lightgbm as lgb
import numpy as np

from train_models_v2 import model_params
from train_models_by_condition import prepare_features_for_model

DATASET = 'dataset_v2.pkl'
CUTOFF = '2025/06/01'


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
    params = model_params()
    models = {}
    for key in ('target_top3', 'target_win'):
        y = np.array([s[key] for s in tr], dtype=int)
        if len(np.unique(y)) < 2:
            return None
        models[key] = lgb.train(params, lgb.Dataset(Xtr, label=y), num_boost_round=500)

    races = defaultdict(list)
    for s, x in zip(te, Xte):
        p3 = float(models['target_top3'].predict(x.reshape(1, -1), num_iteration=500)[0])
        pw = float(models['target_win'].predict(x.reshape(1, -1), num_iteration=500)[0])
        races[s['race_id']].append({
            'p3': p3, 'pw': pw, 'top3': s['target_top3'] == 1,
            'date': s['race_date'],
        })

    def score_races(key_func):
        hits, ranks = [], []
        for rid, horses in races.items():
            scored = sorted(horses, key=key_func, reverse=True)
            for i, h in enumerate(scored):
                h['rk'] = i + 1
            actual = [h for h in horses if h['top3']]
            picks = [h for h in horses if h['rk'] <= 3]
            hits.append(len({id(h) for h in actual} & {id(h) for h in picks}))
            ranks += [h['rk'] for h in actual]
        ar = np.array(ranks)
        return {
            'cap3': float(np.mean([min(h, 3) / 3 for h in hits])),
            'r<=3': float((ar <= 3).mean()),
            'r<=5': float((ar <= 5).mean()),
            'mean_rank': float(ar.mean()),
        }

    out = {'division': division, 'test_races': len(races)}
    # strategies
    out['top3_prob'] = score_races(lambda h: h['p3'])
    out['win_prob'] = score_races(lambda h: h['pw'])
    out['prob_sum'] = score_races(lambda h: h['p3'] + h['pw'])
    out['prob_mean'] = score_races(lambda h: (h['p3'] + h['pw']) / 2)
    out['geo_mean'] = score_races(lambda h: (h['p3'] * h['pw']) ** 0.5)
    # rank-based blend: average of within-race ranks (lower better -> invert)
    for h_list_name, hs in [('x', None)]:
        pass
    # rank blend computed separately
    rank_hits, rank_ranks = [], []
    for rid, horses in races.items():
        by3 = sorted(horses, key=lambda h: -h['p3'])
        byw = sorted(horses, key=lambda h: -h['pw'])
        r3 = {id(h): i for i, h in enumerate(by3)}
        rw = {id(h): i for i, h in enumerate(byw)}
        for h in horses:
            h['rankblend'] = -(r3[id(h)] + rw[id(h)])
        scored = sorted(horses, key=lambda h: h['rankblend'], reverse=True)
        for i, h in enumerate(scored):
            h['rk'] = i + 1
        actual = [h for h in horses if h['top3']]
        picks = [h for h in horses if h['rk'] <= 3]
        rank_hits.append(len({id(h) for h in actual} & {id(h) for h in picks}))
        rank_ranks += [h['rk'] for h in actual]
    arr = np.array(rank_ranks)
    out['rank_blend'] = {
        'cap3': float(np.mean([min(h, 3) / 3 for h in rank_hits])),
        'r<=3': float((arr <= 3).mean()),
        'r<=5': float((arr <= 5).mean()),
        'mean_rank': float(arr.mean()),
    }
    return out


def main():
    with open(DATASET, 'rb') as f:
        ds = pickle.load(f)
    samples = ds['samples']
    results = []
    for div in ('gi', 'open', 'condition', 'maiden'):
        r = eval_division(samples, div)
        if r:
            results.append(r)
            print(div, 'races:', r['test_races'], flush=True)
            for strat, m in r.items():
                if isinstance(m, dict):
                    print(f"  {strat:12s} cap3={m['cap3']:.3f} r<=3={m['r<=3']:.3f} r<=5={m['r<=5']:.3f} mean_rank={m['mean_rank']:.2f}", flush=True)
    with open('tmp_blend_eval.pkl', 'wb') as f:
        pickle.dump(results, f)


if __name__ == '__main__':
    main()
