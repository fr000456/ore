"""昇級二戦目・ダート二戦目の「前走結果を中和すべき条件」を探索する分析。

dataset_v2.pkl の features から、前走（昇級初戦 / 直前走）の着順が
今回の3着内にどれだけ効くかを条件別に集計する。
勾配がフラットな条件 = 中和しても情報損失が小さい候補。
勾配が急な条件 = 中和すると有用情報を捨てる候補。
"""
import pickle
from collections import defaultdict

D = pickle.load(open('dataset_v2.pkl', 'rb'))
SAMPLES = D['samples']

FINISH_BUCKETS = [
    ('~3着', lambda f: f is not None and f <= 3),
    ('4-6着', lambda f: f is not None and 4 <= f <= 6),
    ('7-8着', lambda f: f is not None and 7 <= f <= 8),
    ('9着~', lambda f: f is not None and f >= 9),
    ('不明', lambda f: f is None),
]


def top3_rate(rows):
    if not rows:
        return None, 0
    return sum(r['target_top3'] for r in rows) / len(rows), len(rows)


def finish_bucket(finish):
    for name, pred in FINISH_BUCKETS:
        if pred(finish):
            return name
    return '不明'


def report(title, rows, finish_getter, moderators):
    """moderators: list of (name, key_or_func). 各条件×着順バケットのtop3率を出す。"""
    print(f'\n{"="*70}\n{title}  (n={len(rows)}, base={top3_rate(rows)[0]:.3f})\n{"="*70}')
    for mname, mfn in moderators:
        groups = defaultdict(list)
        for r in rows:
            groups[mfn(r)].append(r)
        print(f'\n--- {mname} ---')
        for gname in sorted(groups, key=lambda x: str(x)):
            grows = groups[gname]
            line = f'  [{gname}] n={len(grows):5d} base={top3_rate(grows)[0]:.3f} | '
            cells = []
            for bname, _ in FINISH_BUCKETS:
                brows = [r for r in grows if finish_bucket(finish_getter(r)) == bname]
                rate, n = top3_rate(brows)
                cells.append(f'{bname}:{rate:.3f}(n={n})' if rate is not None else f'{bname}:-')
            print(line + ' '.join(cells))


def yes_no(v):
    if v is None:
        return 'NA'
    return 'Y' if v == 1 else 'N'


# ============ 昇級二戦目 ============
# condition区分のみ（is_promotion_2ndはクラス昇格なのでcondition中心だが全division確認）
p2 = [s for s in SAMPLES if s['features'].get('is_promotion_2nd') == 1]
print(f'昇級二戦目 total n={len(p2)}')
from collections import Counter
print('division:', Counter(s['division'] for s in p2))

# 対象はdivision='condition'に絞るか全体か → まず全体とcondition両方
for div_name, rows in [
    ('全division', p2),
    ('conditionのみ', [s for s in p2 if s['division'] == 'condition']),
]:
    report(
        f'昇級二戦目: 昇級初戦着順 → 今回top3率 [{div_name}]',
        rows,
        lambda s: s['features'].get('promotion_2nd_prev_finish'),
        [
            ('現行中和ルール(prev_result_ignored)', lambda s: yes_no(s['features'].get('promotion_2nd_prev_result_ignored'))),
            ('昇級初戦 上がり3F順位<=3', lambda s: 'Y' if isinstance(s['features'].get('promotion_2nd_prev_last_3f_rank'), (int, float)) and s['features']['promotion_2nd_prev_last_3f_rank'] <= 3 else ('N' if s['features'].get('promotion_2nd_prev_last_3f_rank') is not None else 'NA')),
            ('コース適性(good_course_record)', lambda s: yes_no(s['features'].get('promotion_2nd_good_target_course_record'))),
            ('距離馬場適性(good_dist_record)', lambda s: yes_no(s['features'].get('promotion_2nd_good_target_distance_record'))),
            ('昇級初戦と同コース', lambda s: yes_no(s['features'].get('promotion_2nd_prev_course_match'))),
            ('昇級初戦→今回間隔<=30日', lambda s: 'Y' if isinstance(s['features'].get('promotion_2nd_prev_to_target_interval'), (int, float)) and s['features']['promotion_2nd_prev_to_target_interval'] <= 30 else 'N'),
        ],
    )

# ============ ダート二戦目 ============
d2 = [s for s in SAMPLES if s['features'].get('is_dirt_2nd') == 1]
print(f'\nダート二戦目 total n={len(d2)}')
print('division:', Counter(s['division'] for s in d2))
print('surface:', Counter(s['surface'] for s in d2))

for div_name, rows in [
    ('全division', d2),
    ('conditionのみ', [s for s in d2 if s['division'] == 'condition']),
]:
    report(
        f'ダート二戦目: 直前走着順 → 今回top3率 [{div_name}]',
        rows,
        lambda s: s['features'].get('last_finish') if 'last_finish' in s['features'] else s['features'].get('prev_finish'),
        [
            ('dirt_2nd_decent_course', lambda s: yes_no(s['features'].get('dirt_2nd_decent_course'))),
            ('dirt_2nd_front_runner', lambda s: yes_no(s['features'].get('dirt_2nd_front_runner'))),
            ('直前走 上がり3F順位<=3', lambda s: 'Y' if isinstance(s['features'].get('prev_last_3f_rank'), (int, float)) and s['features']['prev_last_3f_rank'] <= 3 else ('N' if s['features'].get('prev_last_3f_rank') is not None else 'NA')),
            ('休み明け(直前走間隔>=53日)', lambda s: 'Y' if isinstance(s['features'].get('prev_to_prev_interval'), (int, float)) and s['features'].get('prev_to_prev_interval', 0) >= 53 else 'N'),
        ],
    )
