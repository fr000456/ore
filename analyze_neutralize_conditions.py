"""昇級二戦目: 「前走結果を中和しても安全な条件」を系統的に探索。

考え方:
- 昇級初戦の着順→今回top3率の勾配が急なサブグループ = 前走結果は有用 → 中和NG
- 勾配がフラット/逆転するサブグループ = 前走結果はノイズ → 中和セーフ候補

各バイナリ条件ごとに、条件あり/なしそれぞれで
  spread = max(bucket top3率) - min(bucket top3率)
  bad9 = 9着~のtop3率（前走大敗の重さ）
を算出し、フラットな条件を抽出する。
"""
import pickle
from collections import defaultdict

D = pickle.load(open('dataset_v2.pkl', 'rb'))
S = [
    s for s in D['samples']
    if s['features'].get('is_promotion_2nd') == 1 and s['division'] == 'condition'
]
print(f'昇級二戦目(condition) n={len(S)}')

BUCKETS = ['~3', '4-6', '7-8', '9+']


def fb(f):
    if not isinstance(f, (int, float)):
        return 'NA'
    if f <= 3:
        return '~3'
    if f <= 6:
        return '4-6'
    if f <= 8:
        return '7-8'
    return '9+'


def t3(rows):
    return sum(r['target_top3'] for r in rows) / len(rows) if rows else None


def actual_finish(s):
    f = s['features']
    v = f.get('promotion_2nd_prev_actual_finish')
    return v if v is not None else f.get('promotion_2nd_prev_finish')


# --- 候補モデレータ定義 ---
def sig_count(s):
    f = s['features']
    return (
        int(f.get('promotion_2nd_good_target_course_record') == 1)
        + int(f.get('promotion_2nd_good_target_distance_record') == 1)
        + int(
            isinstance(f.get('promotion_2nd_prev_last_3f_rank'), (int, float))
            and f['promotion_2nd_prev_last_3f_rank'] <= 3
        )
    )


MODERATORS = {
    # 昇格初戦の内容
    'prev_last3f<=3': lambda s: s['features'].get('promotion_2nd_prev_last_3f_rank') is not None and s['features']['promotion_2nd_prev_last_3f_rank'] <= 3,
    'prev_last3f NA': lambda s: s['features'].get('promotion_2nd_prev_last_3f_rank') is None,
    'prev_good_result': lambda s: s['features'].get('promotion_2nd_prev_good_result') == 1,
    'prev_course_match': lambda s: s['features'].get('promotion_2nd_prev_course_match') == 1,
    'prev_abs_dist_diff<=200': lambda s: isinstance(s['features'].get('promotion_2nd_prev_abs_distance_diff'), (int, float)) and s['features']['promotion_2nd_prev_abs_distance_diff'] <= 200,
    'prev_abs_dist_diff>200': lambda s: isinstance(s['features'].get('promotion_2nd_prev_abs_distance_diff'), (int, float)) and s['features']['promotion_2nd_prev_abs_distance_diff'] > 200,
    'interval_prev2prev>=90': lambda s: isinstance(s['features'].get('promotion_2nd_prev_to_prev_interval'), (int, float)) and s['features']['promotion_2nd_prev_to_prev_interval'] >= 90,
    'interval_to_target<=30': lambda s: isinstance(s['features'].get('promotion_2nd_prev_to_target_interval'), (int, float)) and s['features']['promotion_2nd_prev_to_target_interval'] <= 30,
    'interval_to_target>=90': lambda s: isinstance(s['features'].get('promotion_2nd_prev_to_target_interval'), (int, float)) and s['features']['promotion_2nd_prev_to_target_interval'] >= 90,
    # 馬の適性
    'good_course_record': lambda s: s['features'].get('promotion_2nd_good_target_course_record') == 1,
    'good_dist_record': lambda s: s['features'].get('promotion_2nd_good_target_distance_record') == 1,
    'sig_count>=2': lambda s: sig_count(s) >= 2,
    'sig_count>=1': lambda s: sig_count(s) >= 1,
    'course_exp>=3': lambda s: (s['features'].get('target_course_experience_count') or 0) >= 3,
    'dist_exp>=3': lambda s: (s['features'].get('target_distance_surface_experience_count') or 0) >= 3,
    'top3_course>=0.5': lambda s: isinstance(s['features'].get('top3_rate_target_course'), (int, float)) and s['features']['top3_rate_target_course'] >= 0.5,
    'top3_dist_surf>=0.5': lambda s: isinstance(s['features'].get('top3_rate_target_distance_surface'), (int, float)) and s['features']['top3_rate_target_distance_surface'] >= 0.5,
    # 対象レース条件
    'surface_dirt': lambda s: s['surface'] == 'ダート',
    'surface_turf': lambda s: s['surface'] == '芝',
    'dist<=1400': lambda s: isinstance(s['distance'], (int, float)) and s['distance'] <= 1400,
    'dist>=2000': lambda s: isinstance(s['distance'], (int, float)) and s['distance'] >= 2000,
    'race_class_1': lambda s: s.get('race_class') == 1,
    'race_class_2': lambda s: s.get('race_class') == 2,
    'race_class_3': lambda s: s.get('race_class') == 3,
    # 直近の安定性・調子
    'form_slope<0(上昇)': lambda s: isinstance(s['features'].get('recent_form_slope'), (int, float)) and s['features']['recent_form_slope'] < 0,
    'form_slope>0.5(下降)': lambda s: isinstance(s['features'].get('recent_form_slope'), (int, float)) and s['features']['recent_form_slope'] > 0.5,
    'overall_top3>=0.4': lambda s: isinstance(s['features'].get('overall_top3_rate'), (int, float)) and s['features']['overall_top3_rate'] >= 0.4,
    'overall_top3<0.25': lambda s: isinstance(s['features'].get('overall_top3_rate'), (int, float)) and s['features']['overall_top3_rate'] < 0.25,
    'worst_finish<=8': lambda s: isinstance(s['features'].get('overall_worst_finish'), (int, float)) and s['features']['overall_worst_finish'] <= 8,
    'big_loss_rate=0': lambda s: s['features'].get('overall_big_loss_rate') == 0,
    'last3f_rank<=3': lambda s: isinstance(s['features'].get('last_3f_rank'), (int, float)) and s['features']['last_3f_rank'] <= 3,
    'prev_passing_first<=3': lambda s: isinstance(s['features'].get('prev_passing_first'), (int, float)) and s['features']['prev_passing_first'] <= 3,
}


def analyze_subset(rows, label):
    """着順バケット別top3率とspreadを返す"""
    buckets = defaultdict(list)
    for s in rows:
        buckets[fb(actual_finish(s))].append(s)
    rates = {}
    for b in BUCKETS + ['NA']:
        r = buckets.get(b, [])
        rates[b] = (t3(r), len(r))
    vals = [v[0] for v in rates.values() if v[0] is not None]
    spread = (max(vals) - min(vals)) if len(vals) >= 2 else None
    return rates, spread


print(f'\n{"条件":<24} {"n_true":>6} {"base_T":>7} {"spread_T":>8} {"9+_T":>7} | {"n_false":>7} {"base_F":>7} {"spread_F":>8} {"9+_F":>7}')
results = []
for name, fn in MODERATORS.items():
    tr = [s for s in S if fn(s)]
    fa = [s for s in S if not fn(s)]
    if len(tr) < 100 or len(fa) < 100:
        continue
    rt, st = analyze_subset(tr, 'T')
    rf, sf = analyze_subset(fa, 'F')
    b9t = rt.get('9+', (None, 0))[0]
    b9f = rf.get('9+', (None, 0))[0]
    results.append((name, len(tr), t3(tr), st, b9t, rt.get('9+', (0, 0))[1],
                    len(fa), t3(fa), sf, b9f, rf.get('9+', (0, 0))[1]))

for r in sorted(results, key=lambda x: (x[3] if x[3] is not None else 9)):
    name, nt, bt, st, b9t, n9t, nf, bf, sf, b9f, n9f = r
    print(f'{name:<24} {nt:>6} {bt:>7.3f} {st if st is not None else float("nan"):>8.3f} '
          f'{b9t if b9t is not None else float("nan"):>7.3f} | {nf:>7} {bf:>7.3f} '
          f'{sf if sf is not None else float("nan"):>8.3f} {b9f if b9f is not None else float("nan"):>7.3f}')

print('\n※ spread=着順バケット間のtop3率レンジ。小さいほど「前走着順が効かない=中和しても損失小」')
print('※ 9+列は昇級初戦9着以上のときの今回top3率。高いほど「大敗でも中和OK寄り」')
