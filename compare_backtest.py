"""Compare old (v1) vs v2 backtest predictions on recent races.

Runs backtest_race (old per-condition models + post-processing) and
backtest_race_v2 (division models, raw probabilities) on the same set
of recent races, then reports pooled and per-race accuracy metrics.
"""

import contextlib
import io
import sqlite3
import sys

import numpy as np
from sklearn.metrics import brier_score_loss, log_loss, roc_auc_score

from backtest_race import backtest_race
from backtest_v2 import backtest_race_v2

MAX_RACES = 24
MIN_FIELD = 8


def pick_races():
    conn = sqlite3.connect('horse_analysis.db')
    rows = conn.execute(
        '''
        SELECT race_id, MAX(race_date) d
        FROM horse_data_dtl
        WHERE finish_position IS NOT NULL AND race_class IS NOT NULL
        GROUP BY race_id
        HAVING COUNT(*) >= ?
        ORDER BY d DESC
        LIMIT ?
        ''',
        (MIN_FIELD, MAX_RACES * 3),
    ).fetchall()
    conn.close()
    # race_class が数値で取れるものだけ残す
    good = []
    for race_id, _d in rows:
        try:
            int(race_id)
        except (TypeError, ValueError):
            continue
        good.append(str(race_id))
        if len(good) >= MAX_RACES:
            break
    return good


def norm_row(row, model):
    prob = row.get('probability_top3', row.get('probability'))
    finish = row.get('actual_finish')
    return {
        'horse_id': row.get('horse_id'),
        'race_id': str(row.get('race_id', '')),
        'prob': prob,
        'prob_win': row.get('probability_win'),
        'top3': int(finish <= 3) if isinstance(finish, (int, float)) else None,
        'win': int(finish == 1) if isinstance(finish, (int, float)) else None,
        'excluded': bool(row.get('excluded')),
    }


def metrics(rows, prob_key='prob', label_key='top3'):
    usable = [r for r in rows if not r['excluded'] and r[prob_key] is not None and r[label_key] is not None]
    if not usable:
        return None
    p = np.array([r[prob_key] for r in usable])
    y = np.array([r[label_key] for r in usable])
    out = {
        'n': len(usable),
        'logloss': float(log_loss(y, p, labels=[0, 1])),
        'brier': float(brier_score_loss(y, p)),
        'rate': float(y.mean()),
        'mean_pred': float(p.mean()),
    }
    if len(np.unique(y)) > 1:
        out['auc'] = float(roc_auc_score(y, p))
    return out


def per_race_stats(rows, prob_key='prob', label_key='top3'):
    """Top-1 pick hit rate and top-3 pick coverage per race."""
    by_race = {}
    for r in rows:
        if r['excluded'] or r[prob_key] is None or r[label_key] is None:
            continue
        by_race.setdefault(r['race_id'], []).append(r)
    top1_hit = []
    top3_covered = []
    for rid, rs in by_race.items():
        rs = sorted(rs, key=lambda r: -r[prob_key])
        top1_hit.append(rs[0][label_key])
        top3_covered.append(int(any(r[label_key] for r in rs[:3])))
    return {
        'races': len(by_race),
        'top1_top3_rate': float(np.mean(top1_hit)) if top1_hit else None,
        'top3_pick_has_top3_rate': float(np.mean(top3_covered)) if top3_covered else None,
    }


def main():
    race_ids = pick_races()
    print(f'target races: {len(race_ids)}')
    print(race_ids)

    old_rows, new_rows = [], []
    for i, rid in enumerate(race_ids, 1):
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                old_pred = backtest_race(rid)
            old_rows += [norm_row(r, 'old') for r in old_pred]
            old_status = f'{len(old_pred)}頭'
        except Exception as e:
            old_status = f'FAIL {e}'
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                new_pred = backtest_race_v2(rid)
            new_rows += [norm_row(r, 'new') for r in new_pred]
            new_status = f'{len(new_pred)}頭'
        except Exception as e:
            new_status = f'FAIL {e}'
        print(f'[{i}/{len(race_ids)}] {rid}: old={old_status} v2={new_status}', flush=True)

    print()
    print('=== 3着内確率 ===')
    for name, rows in (('old(v1)', old_rows), ('v2', new_rows)):
        m = metrics(rows)
        pr = per_race_stats(rows)
        if m:
            print(f'{name}: n={m["n"]} AUC={m.get("auc", float("nan")):.4f} '
                  f'logloss={m["logloss"]:.4f} brier={m["brier"]:.4f} '
                  f'| {pr}')

    print()
    print('=== 勝利確率（v2のみ） ===')
    m = metrics(new_rows, 'prob_win', 'win')
    if m:
        print(f'v2 win: n={m["n"]} AUC={m.get("auc", float("nan")):.4f} '
              f'logloss={m["logloss"]:.4f} brier={m["brier"]:.4f}')

    with open('backtest_compare_result.pkl', 'wb') as f:
        import pickle
        pickle.dump({'old': old_rows, 'new': new_rows,
                     'race_ids': race_ids}, f)
    print('saved backtest_compare_result.pkl')


if __name__ == '__main__':
    main()
