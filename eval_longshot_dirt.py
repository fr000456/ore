"""Dedicated longshot model for JRA dirt maiden races.

Compares two models on the holdout period (>= CUTOFF):
  A) baseline: trained on ALL dirt-maiden runners (same as division model)
  B) dedicated: trained ONLY on longshot runners (avg_popularity >= THR)

Metric: within each test race, rank longshot horses by predicted prob and
check where actual top3 longshots land (same as eval_longshot.py).

Usage:
    python eval_longshot_dirt.py [--thr 6.0] [--rounds 500]
"""
import argparse
import pickle
from collections import defaultdict

import lightgbm as lgb
import numpy as np

from train_models_v2 import model_params
from train_models_by_condition import prepare_features_for_model

DATASET = 'dataset_v2.pkl'
CUTOFF = '2025/06/01'


def is_longshot(s, thr):
    ap = s['features'].get('avg_popularity')
    return ap is not None and float(ap) >= thr


def to_matrix(samples, cols):
    return np.array([
        [np.nan if s['features'].get(c) is None else float(s['features'].get(c))
         for c in cols]
        for s in samples
    ])


def train_model(X, y, rounds, weight=None):
    params = model_params()
    return lgb.train(
        params,
        lgb.Dataset(X, label=y, weight=weight),
        num_boost_round=rounds,
    )


def score_races(model, test_samples, cols, thr):
    """Return per-race list of longshot horses with score + top3 flag."""
    X = to_matrix(test_samples, cols)
    scores = model.predict(X, num_iteration=model.num_trees()) \
        if hasattr(model, 'num_trees') else model.predict(X)
    races = defaultdict(list)
    for s, p in zip(test_samples, scores):
        if not is_longshot(s, thr):
            continue
        races[s['race_id']].append({
            'p': float(p),
            'top3': s['target_top3'] == 1,
            'horse_id': s['horse_id'],
        })
    return races


def evaluate(races):
    hits1 = hits3 = 0
    n_races = n_actual = 0
    rank_list = []
    capture = []  # fraction of actual ls top3 in model top-3 ls picks
    for rid, horses in races.items():
        if len(horses) < 2:
            continue
        n_races += 1
        actual = [h for h in horses if h['top3']]
        n_actual += len(actual)
        ordered = sorted(horses, key=lambda h: -h['p'])
        for i, h in enumerate(ordered):
            h['rk'] = i + 1
        if actual:
            best = min(h['rk'] for h in actual)
            hits1 += int(best == 1)
            hits3 += int(best <= min(3, len(horses)))
            rank_list += [h['rk'] for h in actual]
            top3_picks = {id(h) for h in ordered[:min(3, len(ordered))]}
            capture.append(sum(1 for h in actual if id(h) in top3_picks) / len(actual))
    return {
        'races': n_races,
        'actual_ls_top3': n_actual,
        'best_ls_rank==1': hits1,
        'best_ls_rank<=3': hits3,
        'mean_ls_rank': float(np.mean(rank_list)) if rank_list else None,
        'mean_capture@3': float(np.mean(capture)) if capture else None,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--thr', type=float, default=6.0)
    ap.add_argument('--rounds', type=int, default=500)
    ap.add_argument('--data', default=DATASET)
    ap.add_argument('--division', default='maiden')
    ap.add_argument('--surface', default='ダート')
    ap.add_argument('--out', default='model_ls_dirt_maiden.pkl')
    args = ap.parse_args()

    with open(args.data, 'rb') as f:
        ds = pickle.load(f)

    dirt = [s for s in ds['samples']
            if s['division'] == args.division
            and (args.surface is None or s['surface'] == args.surface)]
    tr_all = [s for s in dirt if s['race_date'] < CUTOFF]
    te = [s for s in dirt if s['race_date'] >= CUTOFF]
    tr_ls = [s for s in tr_all if is_longshot(s, args.thr)]
    print(f'dirt maiden: train_all={len(tr_all)} train_ls={len(tr_ls)} '
          f'test={len(te)} (thr={args.thr})')

    _, cols = prepare_features_for_model([s['features'] for s in tr_all])

    # A: baseline trained on all runners
    Xa = to_matrix(tr_all, cols)
    ya = np.array([s['target_top3'] for s in tr_all], dtype=int)
    model_a = train_model(Xa, ya, args.rounds)
    res_a = evaluate(score_races(model_a, te, cols, args.thr))
    print('A baseline(all runners):', res_a)

    # B: dedicated longshot model
    Xb = to_matrix(tr_ls, cols)
    yb = np.array([s['target_top3'] for s in tr_ls], dtype=int)
    print(f'  ls train positives: {yb.sum()}/{len(yb)}')
    model_b = train_model(Xb, yb, args.rounds)
    res_b = evaluate(score_races(model_b, te, cols, args.thr))
    print('B dedicated(longshots only):', res_b)

    # C: all runners, longshots upweighted
    for w in (2.0, 4.0):
        wt = np.array([
            w if is_longshot(s, args.thr) else 1.0 for s in tr_all
        ])
        model_c = train_model(Xa, ya, args.rounds, weight=wt)
        res_c = evaluate(score_races(model_c, te, cols, args.thr))
        print(f'C all+longshot x{w}:', res_c)

    # save models for inspection
    with open('model_ls_dirt_maiden.pkl', 'wb') as f:
        pickle.dump({'model': model_b, 'feature_columns': cols,
                     'threshold': args.thr}, f)
    print('saved model_ls_dirt_maiden.pkl')


if __name__ == '__main__':
    main()
