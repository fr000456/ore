"""Aggregate feature gain by feature family per model -> feature_family_summary.csv"""
import csv
import pickle
import re
from collections import defaultdict

FAMILIES = [
    ('field_', 'フィールド比較'),
    ('recent_3_', '近走3走'),
    ('recent_5_', '近走5走'),
    ('recent_6_', '近走6走'),
    ('recent_', '近走その他'),
    ('avg_last_3f', '上がり3F'),
    ('l3f', '上がり3F'),
    ('pace', 'ペース'),
    ('margin', '着差'),
    ('style', '脚質'),
    ('prev_', '前走'),
    ('target_', '今回条件'),
    ('race_class', 'クラス'),
    ('promotion', '昇級'),
    ('shortening', '短縮'),
    ('dirt', 'ダート'),
    ('layoff', '休み明け'),
    ('same_race', '同一レース名'),
    ('same_class', '同クラス'),
    ('condition_', '馬場条件'),
    ('surface', '馬場'),
    ('weight', '斤量'),
    ('jockey', '騎手'),
    ('trainer', '調教師'),
    ('horse_age', '年齢'),
    ('sex', '性別'),
    ('distance', '距離'),
    ('gate', '枠'),
    ('total_', '通算'),
    ('overall_', '全体成績'),
    ('top3_rate', 'top3率'),
    ('win_rate', '勝率'),
    ('avg_finish', '平均着順'),
    ('days_since', '間隔'),
    ('is_', 'フラグ'),
]

def family_of(f):
    for prefix, name in FAMILIES:
        if f.startswith(prefix):
            return name
    return 'その他'

rows = []
for div in ('gi', 'open', 'condition', 'maiden'):
    for target in ('top3', 'win'):
        try:
            with open(f'model_v2_{div}_{target}.pkl', 'rb') as f:
                md = pickle.load(f)
        except FileNotFoundError:
            continue
        model = md['model']
        cols = md['feature_columns']
        gains = model.feature_importance(importance_type='gain')
        total = gains.sum() or 1
        fam_gain = defaultdict(float)
        fam_count = defaultdict(int)
        for i, c in enumerate(cols):
            g = float(gains[i]) / total * 100
            fam_gain[family_of(c)] += g
            fam_count[family_of(c)] += 1
        for fam in sorted(fam_gain, key=lambda k: -fam_gain[k]):
            if fam_gain[fam] < 0.5:
                continue
            rows.append({'division': div, 'target': target, 'family': fam,
                         'features': fam_count[fam], 'gain_pct': round(fam_gain[fam], 1)})

with open('feature_family_summary.csv', 'w', newline='', encoding='utf-8-sig') as f:
    w = csv.DictWriter(f, fieldnames=['division', 'target', 'family', 'features', 'gain_pct'])
    w.writeheader()
    w.writerows(rows)

# print compact view
from collections import defaultdict as dd
by_div = dd(list)
for r in rows:
    if r['target'] == 'top3':
        by_div[r['division']].append(r)
for div in ('gi', 'open', 'condition', 'maiden'):
    print(f"\n=== {div} top3モデル ===")
    for r in by_div[div][:12]:
        print(f"  {r['family']:12s} {r['gain_pct']:5.1f}%  ({r['features']}特徴量)")
