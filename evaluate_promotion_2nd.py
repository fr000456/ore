"""昇級二戦目サブセットの的中検証。

test期間(時系列holdout)の condition 昇級二戦目サンプルに対し、
学習済みモデルの予測確率と実top3を突き合わせ、
中和ステータス別の較正・AUC・レース単位的中率を集計する。
"""
import pickle
import numpy as np
from sklearn.metrics import roc_auc_score, log_loss
from train_models_by_condition import split_indices_by_race_date

D = pickle.load(open('dataset_v2.pkl', 'rb'))
S = D['samples']

# condition division の昇級二戦目サンプル
idx = [i for i, s in enumerate(S)
       if s['division'] == 'condition'
       and s['features'].get('is_promotion_2nd') == 1]
sub = [S[i] for i in idx]
print(f'condition昇級二戦目 total={len(sub)}')

# 時系列splitを全conditionサンプルで再現するため、division内全サンプルでsplit
cond_idx = [i for i, s in enumerate(S) if s['division'] == 'condition']
race_ids = [str(S[i]['race_id']) for i in cond_idx]
race_dates = [S[i]['race_date'] for i in cond_idx]
split = split_indices_by_race_date(race_ids, race_dates)
cond_set = set(cond_idx)
te_global = set(split['indices']['test'].tolist())
# split indices are positions in cond_idx list
test_pos = set(split['indices']['test'].tolist())
test_samples = [S[cond_idx[p]] for p in sorted(test_pos)]
print(f'condition test samples={len(test_samples)}')

p2_test = [s for s in test_samples if s['features'].get('is_promotion_2nd') == 1]
print(f'  うち昇級二戦目={len(p2_test)}')

# モデル読み込み
model_pack = pickle.load(open('model_v2_condition_top3.pkl', 'rb'))
model = model_pack['model']
cols = model_pack['feature_columns']

def predict(samples):
    X = np.array([[s['features'].get(c) for c in cols] for s in samples], dtype=float)
    return model.predict(X)

# 昇級二戦目test期間の予測
probs = predict(p2_test)
y = np.array([s['target_top3'] for s in p2_test])
print(f'\n=== 昇級二戦目 test期間 (n={len(p2_test)}) ===')
print(f'AUC={roc_auc_score(y, probs):.4f}  LogLoss={log_loss(y, probs):.4f}  base_rate={y.mean():.3f}')
print(f'mean_pred={probs.mean():.3f}')

# 中和ステータス別
print('\n--- 中和ステータス別 ---')
groups = {}
for s, p in zip(p2_test, probs):
    f = s['features']
    fin = f.get('promotion_2nd_prev_actual_finish')
    if fin is None:
        fin = f.get('promotion_2nd_prev_finish')
    ignored = f.get('promotion_2nd_prev_result_ignored') == 1
    if ignored and isinstance(fin, (int, float)) and fin >= 9:
        key = '新規中和(9着~)'
    elif ignored:
        key = '既存中和(4-8着等)'
    elif isinstance(fin, (int, float)) and fin >= 9:
        key = '非中和9着~'
    elif isinstance(fin, (int, float)) and fin <= 3:
        key = '非中和~3着'
    else:
        key = 'その他'
    groups.setdefault(key, []).append((p, s['target_top3']))

for key in ['新規中和(9着~)', '既存中和(4-8着等)', '非中和9着~', '非中和~3着', 'その他']:
    rows = groups.get(key, [])
    if not rows:
        continue
    ps = np.array([r[0] for r in rows])
    ys = np.array([r[1] for r in rows])
    print(f'{key:<16} n={len(rows):5d} mean_pred={ps.mean():.3f} actual={ys.mean():.3f} diff={ps.mean()-ys.mean():+.3f}')

# レース単位: 昇級二戦目を含むレースでモデル1位が実際に3着内だった率
print('\n--- レース単位トップ予想の的中率 ---')
from collections import defaultdict
by_race = defaultdict(list)
for s, p in zip(p2_test, probs):
    by_race[s['race_id']].append((p, s['target_top3'], s['horse_id']))
hit1 = hit3 = tot = 0
for rid, rows in by_race.items():
    if len(rows) < 2:
        continue
    rows.sort(key=lambda x: -x[0])
    tot += 1
    if rows[0][1] == 1:
        hit1 += 1
    if any(r[1] == 1 for r in rows[:3]):
        hit3 += 1
print(f'レース数={tot}  1位予想が3着内={hit1} ({hit1/tot:.1%})  3位以内に3着内馬={hit3} ({hit3/tot:.1%})')

# 比較: condition test全体の同指標
print('\n--- condition test全体(参考) ---')
allp = predict(test_samples)
ally = np.array([s['target_top3'] for s in test_samples])
by_race2 = defaultdict(list)
for s, p in zip(test_samples, allp):
    by_race2[s['race_id']].append((p, s['target_top3']))
h1 = h3 = t2 = 0
for rid, rows in by_race2.items():
    if len(rows) < 2:
        continue
    rows.sort(key=lambda x: -x[0])
    t2 += 1
    if rows[0][1] == 1:
        h1 += 1
    if any(r[1] == 1 for r in rows[:3]):
        h3 += 1
print(f'AUC={roc_auc_score(ally, allp):.4f}  races={t2}  top1_hit={h1/t2:.1%}  top3_has_hit={h3/t2:.1%}')
