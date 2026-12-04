"""Validate kaiseki.js good/warn patterns with temporal holdout.

Matches the matchRunPatterns() logic from kaiseki.js and tests
each pattern's top3 rate lift on train/valid split.
"""

import pickle
from collections import defaultdict

CUTOFF = '2025/06/28'


def num(v):
    """Safely extract number from feature value."""
    if isinstance(v, (int, float)):
        return v
    return None


def match_run_patterns(features, surface=None):
    """Replicate kaiseki.js matchRunPatterns() logic.

    Returns dict with 'good' and 'warn' lists of pattern names.
    """
    good = []
    warn = []
    if not features:
        return {'good': good, 'warn': warn}

    # --- 好走サイン ---
    if (num(features.get('recent_3_top3_rate')) or 0) >= 0.5:
        good.append('近走好調')

    last_finish = num(features.get('last_finish'))
    if last_finish is not None and last_finish <= 3:
        good.append('前走3着内')

    prev_margin = num(features.get('prev_margin'))
    if (last_finish is not None and 3 < last_finish <= 8 and
        prev_margin is not None and prev_margin <= 1.0):
        good.append('前走が1秒差以内の接戦')

    if ((num(features.get('target_course_experience_count')) or 0) > 0 and
        (num(features.get('top3_rate_target_course')) or 0) >= 0.5):
        good.append('コース適性あり')

    if ((num(features.get('target_distance_surface_experience_count')) or 0) > 0 and
        (num(features.get('top3_rate_target_distance_surface')) or 0) >= 0.5):
        good.append('距離・馬場適性あり')

    target_race_class = num(features.get('target_race_class')) or 9
    if features.get('is_class_down') == 1 and target_race_class > 1:
        good.append('クラス下げ')

    if features.get('course_switch_good_record') == 1:
        if features.get('is_course_change') == 1:
            good.append('今回場替わり×過去場替わり好調')
        else:
            good.append('場替わり適性あり')

    # 遷移レベルの順序でチェック
    transition_levels = [
        ('course_transition_pair_full_count', 'course_transition_pair_full_top3_rate'),
        ('course_transition_pair_cond_count', 'course_transition_pair_cond_top3_rate'),
        ('course_transition_pair_count', 'course_transition_pair_top3_rate'),
    ]
    for count_key, rate_key in transition_levels:
        count = num(features.get(count_key))
        rate = num(features.get(rate_key))
        if count is not None and count > 0 and rate is not None and rate >= 0.5:
            good.append('同じ遷移で好走経験')
            break

    last_3f_rank = num(features.get('prev_last_3f_rank'))
    if last_3f_rank is not None and last_3f_rank <= 3:
        good.append('前走上がり3F上位')

    passing_first = num(features.get('prev_passing_first'))
    if passing_first is not None and passing_first <= 3:
        good.append('前走序盤から前付け')

    weight_delta = num(features.get('horse_weight_delta'))
    if weight_delta is not None and weight_delta <= -4:
        good.append('前走馬体重4kg以上減')

    weight_vs_prev = num(features.get('weight_vs_prev'))
    if weight_vs_prev is not None and weight_vs_prev <= -4:
        good.append('当日馬体重が前走比4kg以上減')

    if features.get('is_promotion_2nd') == 1:
        good.append('昇級二戦目')

    if features.get('is_dirt_2nd') == 1:
        good.append('ダート二戦目')

    if features.get('is_shortening_2nd') == 1:
        good.append('距離短縮二戦目')

    # 芝馬の初ダート / ダート馬の初芝
    target_surface_exp = num(features.get('target_surface_experience_count'))
    if target_surface_exp is not None and target_surface_exp == 0:
        # surface情報はrace_infoから取得する必要があるが、ここでは簡易的にsurfaceフィールドを確認
        surface = features.get('surface') or features.get('target_surface')
        if surface == 'ダート':
            good.append('芝馬の初ダート')
        elif surface == '芝':
            good.append('ダート馬の初芝')

    # --- 注意サイン ---
    if features.get('is_unwon_maiden_class_challenge') == 1:
        warn.append('未勝利クラス挑戦')

    is_long_break = features.get('is_long_break') == 1
    days_since = num(features.get('days_since_last_race')) or 0
    if is_long_break or days_since >= 90:
        warn.append('休み明け')

    if features.get('is_class_up') == 1 and target_race_class > 1:
        warn.append('クラス上げ')

    if (last_finish is not None and last_finish >= 10) or (prev_margin is not None and prev_margin >= 3.0):
        warn.append('前走大敗')

    if features.get('is_win_then_poor_finish_2nd') == 1:
        warn.append('勝って凡走の2戦目')

    to_target_count = num(features.get('course_switch_to_target_cond_count'))
    to_target_rate = num(features.get('course_switch_to_target_cond_top3_rate'))
    if (to_target_count is not None and to_target_count >= 2 and
        to_target_rate is not None and to_target_rate < 0.34):
        warn.append('今回条件への場替わり不調')

    return {'good': good, 'warn': warn}


def main():
    with open('dataset_v2.pkl', 'rb') as f:
        samples = pickle.load(f)['samples']

    train = [s for s in samples if s['race_date'] < CUTOFF]
    valid = [s for s in samples if s['race_date'] >= CUTOFF]
    print(f'train={len(train)} valid={len(valid)}')

    # パターン統計
    pattern_stats = defaultdict(lambda: {'train': {'n': 0, 'top3': 0},
                                             'valid': {'n': 0, 'top3': 0}})

    def process(samples, period):
        for s in samples:
            patterns = match_run_patterns(s['features'], s.get('surface'))
            for p in patterns['good'] + patterns['warn']:
                pattern_stats[p][period]['n'] += 1
                if s['target_top3']:
                    pattern_stats[p][period]['top3'] += 1

    process(train, 'train')
    process(valid, 'valid')

    # ベースラインtop3率
    baseline_train = sum(s['target_top3'] for s in train) / len(train) if train else 0
    baseline_valid = sum(s['target_top3'] for s in valid) / len(valid) if valid else 0
    print(f'\\nベースライン top3率: train={baseline_train:.3f} valid={baseline_valid:.3f}')

    # 結果表示
    print('\\n=== 好走・注意パターンの検証結果 ===')
    print(f'{"パターン":<30} {"train n":<8} {"train rate":<10} {"train lift":<10} {"valid n":<8} {"valid rate":<10} {"valid lift":<10} {"判定"}')
    print('-' * 100)

    for pattern in sorted(pattern_stats.keys()):
        train_n = pattern_stats[pattern]['train']['n']
        train_top3 = pattern_stats[pattern]['train']['top3']
        valid_n = pattern_stats[pattern]['valid']['n']
        valid_top3 = pattern_stats[pattern]['valid']['top3']

        train_rate = train_top3 / train_n if train_n > 0 else 0
        valid_rate = valid_top3 / valid_n if valid_n > 0 else 0
        train_lift = train_rate - baseline_train
        valid_lift = valid_rate - baseline_valid

        # 判定
        if train_n < 50 or valid_n < 30:
            judgment = 'サンプル不足'
        elif abs(train_lift) < 0.01 and abs(valid_lift) < 0.01:
            judgment = '効果なし'
        elif train_lift > 0.03 and valid_lift > 0.03:
            judgment = '保留（安定プラス）'
        elif train_lift > 0.03 and valid_lift < 0:
            judgment = '過学習疑い'
        elif train_lift < 0 and valid_lift < -0.03:
            judgment = 'ネガティブ有効'
        else:
            judgment = '不明確'

        print(f'{pattern:<30} {train_n:<8} {train_rate:<10.3f} {train_lift:<10.3f} {valid_n:<8} {valid_rate:<10.3f} {valid_lift:<10.3f} {judgment}')


def validate_horse_weight_by_course():
    """Validate target_horse_weight effect by course/surface/distance."""
    with open('dataset_v2.pkl', 'rb') as f:
        samples = pickle.load(f)['samples']

    train = [s for s in samples if s['race_date'] < CUTOFF]
    valid = [s for s in samples if s['race_date'] >= CUTOFF]

    # 馬体重層別
    def weight_bucket(w):
        if w is None or w < 400:
            return '<400'
        elif w < 450:
            return '400-449'
        elif w < 500:
            return '450-499'
        elif w < 550:
            return '500-549'
        else:
            return '550+'

    # コース×馬場×距離×馬体重で集計
    stats = defaultdict(lambda: {'train': {'n': 0, 'top3': 0},
                                     'valid': {'n': 0, 'top3': 0}})

    def process(samples, period):
        for s in samples:
            weight = num(s['features'].get('target_horse_weight'))
            if weight is None:
                continue
            bucket = weight_bucket(weight)
            course = s.get('course') or 'unknown'
            surface = s.get('surface') or 'unknown'
            distance = s.get('distance')
            if distance is None:
                continue
            key = (course, surface, int(distance), bucket)
            stats[key][period]['n'] += 1
            if s['target_top3']:
                stats[key][period]['top3'] += 1

    process(train, 'train')
    process(valid, 'valid')

    # ベースライン
    baseline_train = sum(s['target_top3'] for s in train) / len(train) if train else 0
    baseline_valid = sum(s['target_top3'] for s in valid) / len(valid) if valid else 0

    print(f'\\n=== 馬体重のコース別検証 ===')
    print(f'ベースライン: train={baseline_train:.3f} valid={baseline_valid:.3f}')
    print(f'{"コース":<8} {"馬場":<4} {"距離":<6} {"馬体重":<10} {"train n":<8} {"train rate":<10} {"train lift":<10} {"valid n":<8} {"valid rate":<10} {"valid lift":<10}')
    print('-' * 100)

    for key in sorted(stats.keys()):
        course, surface, distance, bucket = key
        train_n = stats[key]['train']['n']
        train_top3 = stats[key]['train']['top3']
        valid_n = stats[key]['valid']['n']
        valid_top3 = stats[key]['valid']['top3']

        if train_n < 30 or valid_n < 20:
            continue

        train_rate = train_top3 / train_n
        valid_rate = valid_top3 / valid_n
        train_lift = train_rate - baseline_train
        valid_lift = valid_rate - baseline_valid

        print(f'{course:<8} {surface:<4} {distance:<6} {bucket:<10} {train_n:<8} {train_rate:<10.3f} {train_lift:<10.3f} {valid_n:<8} {valid_rate:<10.3f} {valid_lift:<10.3f}')


def validate_pattern_combinations():
    """Comprehensive combination search for hidden patterns."""
    with open('dataset_v2.pkl', 'rb') as f:
        samples = pickle.load(f)['samples']

    train = [s for s in samples if s['race_date'] < CUTOFF]
    valid = [s for s in samples if s['race_date'] >= CUTOFF]

    # 不明確パターン（ターゲット）
    target_patterns = {
        'クラス上げ': lambda f: f.get('is_class_up') == 1,
        '前走1着かつクラス上げ': lambda f: f.get('is_class_up') == 1 and num(f.get('last_finish')) == 1,
        'ダート二戦目': lambda f: f.get('is_dirt_2nd') == 1,
        '昇級二戦目': lambda f: f.get('is_promotion_2nd') == 1,
        '同じ遷移で好走経験': lambda f: f.get('course_transition_pair_full_top3_rate') is not None and f.get('course_transition_pair_full_top3_rate') >= 0.5,
        '当日馬体重前走比-4kg以上': lambda f: num(f.get('weight_vs_prev')) is not None and num(f.get('weight_vs_prev')) <= -4,
        '前走が1秒差以内の接戦': lambda f: num(f.get('last_finish')) is not None and 3 < num(f.get('last_finish')) <= 8 and num(f.get('prev_margin')) is not None and num(f.get('prev_margin')) <= 1.0,
        '前走序盤前付け': lambda f: num(f.get('prev_passing_first')) is not None and num(f.get('prev_passing_first')) <= 3,
        '前走後方': lambda f: num(f.get('prev_passing_first')) is not None and num(f.get('prev_passing_first')) > 3,
        '前走前付け×距離短縮': lambda f: num(f.get('prev_passing_first')) is not None and num(f.get('prev_passing_first')) <= 3 and f.get('is_distance_shortening') == 1,
        '前走前付け×距離延長': lambda f: num(f.get('prev_passing_first')) is not None and num(f.get('prev_passing_first')) <= 3 and f.get('is_distance_expanding') == 1,
        '前走後方×距離延長': lambda f: num(f.get('prev_passing_first')) is not None and num(f.get('prev_passing_first')) > 3 and f.get('is_distance_expanding') == 1,
        '前走後方×距離短縮': lambda f: num(f.get('prev_passing_first')) is not None and num(f.get('prev_passing_first')) > 3 and f.get('is_distance_shortening') == 1,
    }

    # 拡張した組み合わせ条件
    combo_conditions = {
        '休み明け': lambda f: f.get('is_long_break') == 1 or (num(f.get('days_since_last_race')) or 0) >= 90,
        '未勝利戦': lambda s: s['division'] == 'maiden',
        '条件戦': lambda s: s['division'] == 'condition',
        'オープン戦': lambda s: s['division'] == 'open',
        '場替わり': lambda f: f.get('is_course_change') == 1,
        'クラス上げ': lambda f: f.get('is_class_up') == 1,
        '近走好調': lambda f: (num(f.get('recent_3_top3_rate')) or 0) >= 0.5,
        'コース適性': lambda f: (num(f.get('top3_rate_target_course')) or 0) >= 0.5,
        '距離馬場適性': lambda f: (num(f.get('top3_rate_target_distance_surface')) or 0) >= 0.5,
        '前走3着内': lambda f: num(f.get('last_finish')) is not None and num(f.get('last_finish')) <= 3,
        '前走上がり3F上位': lambda f: num(f.get('prev_last_3f_rank')) is not None and num(f.get('prev_last_3f_rank')) <= 3,
        '前走序盤前付け': lambda f: num(f.get('prev_passing_first')) is not None and num(f.get('prev_passing_first')) <= 3,
        '前走着差1秒以内': lambda f: num(f.get('prev_margin')) is not None and num(f.get('prev_margin')) <= 1.0,
        '前走着差0.5秒以内': lambda f: num(f.get('prev_margin')) is not None and num(f.get('prev_margin')) <= 0.5,
        '前走上がり3F1位': lambda f: num(f.get('prev_last_3f_rank')) == 1,
        '前走上がり3F3位以内': lambda f: num(f.get('prev_last_3f_rank')) is not None and num(f.get('prev_last_3f_rank')) <= 3,
        'ダート': lambda s: s.get('surface') == 'ダート',
        '芝': lambda s: s.get('surface') == '芝',
        '芝1200': lambda s: s.get('surface') == '芝' and s.get('distance') == 1200,
        '芝1600': lambda s: s.get('surface') == '芝' and s.get('distance') == 1600,
        '芝2000': lambda s: s.get('surface') == '芝' and s.get('distance') == 2000,
        '芝2400': lambda s: s.get('surface') == '芝' and s.get('distance') >= 2400,
        'ダート1200': lambda s: s.get('surface') == 'ダート' and s.get('distance') == 1200,
        'ダート1400': lambda s: s.get('surface') == 'ダート' and s.get('distance') == 1400,
        'ダート1600': lambda s: s.get('surface') == 'ダート' and s.get('distance') == 1600,
        'ダート1800': lambda s: s.get('surface') == 'ダート' and s.get('distance') == 1800,
        '短距離': lambda s: isinstance(s.get('distance'), (int, float)) and s.get('distance') <= 1400,
        '中距離': lambda s: isinstance(s.get('distance'), (int, float)) and 1400 < s.get('distance') <= 2000,
        '長距離2000-2400': lambda s: isinstance(s.get('distance'), (int, float)) and 2000 <= s.get('distance') <= 2400,
        '長距離2400+': lambda s: isinstance(s.get('distance'), (int, float)) and s.get('distance') > 2400,
        '距離短縮': lambda f: f.get('is_distance_shortening') == 1,
        '距離延長': lambda f: f.get('is_distance_expanding') == 1,
        '同距離': lambda f: f.get('is_distance_shortening') == 0 and f.get('is_distance_expanding') == 0,
        '距離短縮200m以上': lambda f: f.get('is_distance_shortening') == 1 and num(f.get('prev_distance_diff')) is not None and num(f.get('prev_distance_diff')) <= -200,
        '距離延長200m以上': lambda f: f.get('is_distance_expanding') == 1 and num(f.get('prev_distance_diff')) is not None and num(f.get('prev_distance_diff')) >= 200,
        # コース別
        '中山ダート1200': lambda s: s.get('course') == '中山' and s.get('surface') == 'ダート' and s.get('distance') == 1200,
        '中山ダート1800': lambda s: s.get('course') == '中山' and s.get('surface') == 'ダート' and s.get('distance') == 1800,
        '東京ダート1400': lambda s: s.get('course') == '東京' and s.get('surface') == 'ダート' and s.get('distance') == 1400,
        '東京ダート1600': lambda s: s.get('course') == '東京' and s.get('surface') == 'ダート' and s.get('distance') == 1600,
        '東京芝1600': lambda s: s.get('course') == '東京' and s.get('surface') == '芝' and s.get('distance') == 1600,
        '東京芝2000': lambda s: s.get('course') == '東京' and s.get('surface') == '芝' and s.get('distance') == 2000,
        '京都ダート1400': lambda s: s.get('course') == '京都' and s.get('surface') == 'ダート' and s.get('distance') == 1400,
        '京都芝1600': lambda s: s.get('course') == '京都' and s.get('surface') == '芝' and s.get('distance') == 1600,
        '阪神ダート1200': lambda s: s.get('course') == '阪神' and s.get('surface') == 'ダート' and s.get('distance') == 1200,
        '阪神芝1600': lambda s: s.get('course') == '阪神' and s.get('surface') == '芝' and s.get('distance') == 1600,
        '新潟芝2000': lambda s: s.get('course') == '新潟' and s.get('surface') == '芝' and s.get('distance') == 2000,
    }

    baseline_train = sum(s['target_top3'] for s in train) / len(train) if train else 0
    baseline_valid = sum(s['target_top3'] for s in valid) / len(valid) if valid else 0

    print(f'\\n=== 網羅的組み合わせ検証 ===')
    print(f'ベースライン: train={baseline_train:.3f} valid={baseline_valid:.3f}')
    print(f'{"パターン":<25} {"組み合わせ":<15} {"train n":<8} {"train lift":<10} {"valid n":<8} {"valid lift":<10} {"判定"}')
    print('-' * 95)

    best_combinations = []

    for pat_name, pat_func in target_patterns.items():
        for combo_name, combo_func in combo_conditions.items():
            stats = {'train': {'n': 0, 'top3': 0}, 'valid': {'n': 0, 'top3': 0}}

            def process(samples, period):
                for s in samples:
                    if not pat_func(s['features']):
                        continue
                    if not combo_func(s):
                        continue
                    stats[period]['n'] += 1
                    if s['target_top3']:
                        stats[period]['top3'] += 1

            process(train, 'train')
            process(valid, 'valid')

            train_n = stats['train']['n']
            train_top3 = stats['train']['top3']
            valid_n = stats['valid']['n']
            valid_top3 = stats['valid']['top3']

            if train_n < 30 or valid_n < 20:
                continue

            train_rate = train_top3 / train_n
            valid_rate = valid_top3 / valid_n
            train_lift = train_rate - baseline_train
            valid_lift = valid_rate - baseline_valid

            # 効果あり：両期間で+3%以上
            if train_lift > 0.03 and valid_lift > 0.03:
                judgment = '保留（有効）'
                best_combinations.append((pat_name, combo_name, train_n, valid_n, train_lift, valid_lift))
            elif train_lift > 0.03 and valid_lift < 0:
                judgment = '過学習疑い'
            elif abs(train_lift) < 0.01 and abs(valid_lift) < 0.01:
                judgment = '効果なし'
            else:
                judgment = '不明確'

            print(f'{pat_name:<25} {combo_name:<15} {train_n:<8} {train_lift:<10.3f} {valid_n:<8} {valid_lift:<10.3f} {judgment}')

    print(f'\\n=== 発見された有効組み合わせ ===')
    for pat_name, combo_name, train_n, valid_n, train_lift, valid_lift in best_combinations:
        print(f'{pat_name} × {combo_name}: train n={train_n} lift={train_lift:.3f}, valid n={valid_n} lift={valid_lift:.3f}')


if __name__ == '__main__':
    main()
    validate_horse_weight_by_course()
    validate_pattern_combinations()
