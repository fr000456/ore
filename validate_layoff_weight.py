"""Validate layoff + weight gain then loss pattern.

Pattern: 前走休み明け（90日以上）で馬体増→今回馬体減
"""

import pickle
from collections import defaultdict
import sqlite3

CUTOFF = '2025/06/28'


def num(v):
    if isinstance(v, (int, float)):
        return v
    return None


def get_prev_weights(race_history, index=0):
    """Get horse_weight from previous races."""
    weights = []
    for race in race_history[index:]:
        w = race.get('horse_weight')
        if w is not None:
            weights.append(w)
        if len(weights) >= 3:  # need prev, prev_prev, and current for delta
            break
    return weights


def get_prev_weights_from_db(horse_id, target_race_date):
    """Get horse_weight history from DB before target race date."""
    import sqlite3
    conn = sqlite3.connect('horse_analysis.db')
    conn.text_factory = lambda b: b.decode('utf-8', 'replace')

    rows = conn.execute(
        '''SELECT race_date, horse_weight FROM horse_data_dtl
           WHERE horse_id = ? AND race_date < ? AND horse_weight IS NOT NULL
           ORDER BY race_date DESC LIMIT 3''',
        (horse_id, target_race_date)
    ).fetchall()
    conn.close()

    # Return [prev_prev_weight, prev_weight, current_weight]
    weights = [r[1] for r in reversed(rows)]  # oldest to newest
    if len(weights) >= 3:
        return weights
    return None


def validate_layoff_weight_pattern():
    """Validate layoff + weight gain then loss pattern."""
    with open('dataset_v2.pkl', 'rb') as f:
        samples = pickle.load(f)['samples']

    train = [s for s in samples if s['race_date'] < CUTOFF]
    valid = [s for s in samples if s['race_date'] >= CUTOFF]

    # パターン：前走休み明け（90日以上）で馬体増→今回馬体減
    def is_pattern(features, horse_id, race_date):
        # 休み明け判定
        days_since = num(features.get('days_since_last_race'))
        if days_since is None or days_since < 90:
            return False

        # 馬体重をDBから取得
        weights = get_prev_weights_from_db(horse_id, race_date)
        if weights is None or len(weights) < 3:
            return False

        prev_prev_weight = weights[0]  # 前々走
        prev_weight = weights[1]       # 前走
        current_weight = weights[2]    # 今回

        # 前走で馬体増、今回馬体減
        return prev_weight > prev_prev_weight and current_weight < prev_weight

    baseline_train = sum(s['target_top3'] for s in train) / len(train) if train else 0
    baseline_valid = sum(s['target_top3'] for s in valid) / len(valid) if valid else 0

    print(f'\\n=== 前走休み明け+馬体増→今回馬体減 パターン検証 ===')
    print(f'ベースライン: train={baseline_train:.3f} valid={baseline_valid:.3f}')

    # 組み合わせ条件
    combo_conditions = {
        '近走好調': lambda f: (num(f.get('recent_3_top3_rate')) or 0) >= 0.5,
        'コース適性': lambda f: (num(f.get('top3_rate_target_course')) or 0) >= 0.5,
        '距離馬場適性': lambda f: (num(f.get('top3_rate_target_distance_surface')) or 0) >= 0.5,
        '前走3着内': lambda f: num(f.get('last_finish')) is not None and num(f.get('last_finish')) <= 3,
        '前走上がり3F上位': lambda f: num(f.get('prev_last_3f_rank')) is not None and num(f.get('prev_last_3f_rank')) <= 3,
        'クラス下げ': lambda f: f.get('is_class_down') == 1,
        '場替わり': lambda f: f.get('is_course_change') == 1,
        '未勝利戦': lambda s: s['division'] == 'maiden',
        '条件戦': lambda s: s['division'] == 'condition',
        'ダート': lambda s: s.get('surface') == 'ダート',
        '芝': lambda s: s.get('surface') == '芝',
        '短距離': lambda s: isinstance(s.get('distance'), (int, float)) and s.get('distance') <= 1400,
        '長距離': lambda s: isinstance(s.get('distance'), (int, float)) and s.get('distance') >= 2000,
    }

    # 結果集計
    stats = defaultdict(lambda: {'train': {'n': 0, 'top3': 0}, 'valid': {'n': 0, 'top3': 0}})

    def process(samples, period):
        for s in samples:
            if is_pattern(s['features'], s['horse_id'], s['race_date']):
                # 単体
                stats['単体'][period]['n'] += 1
                if s['target_top3']:
                    stats['単体'][period]['top3'] += 1

                # 組み合わせ
                for combo_name, combo_func in combo_conditions.items():
                    if combo_func(s):
                        key = f'×{combo_name}'
                        stats[key][period]['n'] += 1
                        if s['target_top3']:
                            stats[key][period]['top3'] += 1

    process(train, 'train')
    process(valid, 'valid')

    print(f'\\n=== 前走休み明け+馬体増→今回馬体減 パターン検証 ===')
    print(f'ベースライン: train={baseline_train:.3f} valid={baseline_valid:.3f}')
    print(f'{"パターン":<25} {"train n":<8} {"train rate":<10} {"train lift":<10} {"valid n":<8} {"valid rate":<10} {"valid lift":<10} {"判定"}')
    print('-' * 95)

    for pattern in sorted(stats.keys()):
        train_n = stats[pattern]['train']['n']
        train_top3 = stats[pattern]['train']['top3']
        valid_n = stats[pattern]['valid']['n']
        valid_top3 = stats[pattern]['valid']['top3']

        if train_n == 0 or valid_n == 0:
            continue

        train_rate = train_top3 / train_n
        valid_rate = valid_top3 / valid_n
        train_lift = train_rate - baseline_train
        valid_lift = valid_rate - baseline_valid

        if train_lift > 0.03 and valid_lift > 0.03:
            judgment = '保留（有効）'
        elif train_lift > 0.03 and valid_lift < 0:
            judgment = '過学習疑い'
        else:
            judgment = '効果なし'

        print(f'{pattern:<25} {train_n:<8} {train_rate:<10.3f} {train_lift:<10.3f} {valid_n:<8} {valid_rate:<10.3f} {valid_lift:<10.3f} {judgment}')


if __name__ == '__main__':
    validate_layoff_weight_pattern()
