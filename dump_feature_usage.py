"""Dump per-model feature importance (split + gain) for all v2 models to CSV."""
import csv
import pickle

rows = []
for div in ('gi', 'open', 'condition', 'maiden'):
    for target in ('top3', 'win'):
        path = f'model_v2_{div}_{target}.pkl'
        try:
            with open(path, 'rb') as f:
                md = pickle.load(f)
        except FileNotFoundError:
            continue
        model = md['model']
        cols = md['feature_columns']
        splits = model.feature_importance(importance_type='split')
        gains = model.feature_importance(importance_type='gain')
        total_gain = gains.sum() or 1
        for i, c in enumerate(cols):
            rows.append({
                'division': div,
                'target': target,
                'feature': c,
                'splits': int(splits[i]),
                'gain': round(float(gains[i]) / total_gain * 100, 3),
            })

with open('feature_usage.csv', 'w', newline='', encoding='utf-8-sig') as f:
    w = csv.DictWriter(f, fieldnames=['division', 'target', 'feature', 'splits', 'gain'])
    w.writeheader()
    w.writerows(rows)

print(f'{len(rows)} rows -> feature_usage.csv')
# quick summary: top features per model
from collections import defaultdict
by_model = defaultdict(list)
for r in rows:
    by_model[(r['division'], r['target'])].append(r)
for k in sorted(by_model):
    top = sorted(by_model[k], key=lambda r: -r['gain'])[:10]
    used = sum(1 for r in by_model[k] if r['splits'] > 0)
    print(f"\n=== {k[0]}/{k[1]} (used {used}/{len(by_model[k])}) ===")
    for r in top:
        print(f"  {r['feature']:45s} gain={r['gain']:5.1f}% splits={r['splits']}")
