"""Field-comparison features: within-race relative strength and pace.

add_field_compare_features(features_list) is called AFTER all starters'
base features have been computed for the same race. It injects field_*
keys into each feature dict in place. It is intentionally NOT part of
calculate_horse_features: the values depend on the whole field, so the
caller (build_dataset / backtest_v2 / predict endpoint) applies it as a
post-pass once every horse's features exist.
"""


def _rank_pct(values, higher_is_better=True):
    """values: list of (index, value|None).

    Returns {index: (rank, pct)} where rank=1 is best and pct in [0,1]
    with 1.0 = best. Missing values get (None, None).
    """
    valid = [(i, v) for i, v in enumerate(values) if isinstance(v, (int, float))]
    if not valid:
        return {i: (None, None) for i in range(len(values))}
    ordered = sorted(valid, key=lambda iv: iv[1], reverse=higher_is_better)
    n = len(ordered)
    out = {i: (None, None) for i in range(len(values))}
    for rank, (i, _) in enumerate(ordered, start=1):
        pct = 1.0 if n == 1 else (n - rank) / (n - 1)
        out[i] = (rank, pct)
    return out


def _mean_std(values):
    vals = [v for v in values if isinstance(v, (int, float))]
    if not vals:
        return None, None
    mean = sum(vals) / len(vals)
    if len(vals) < 2:
        return mean, 0.0
    var = sum((v - mean) ** 2 for v in vals) / len(vals)
    return mean, var ** 0.5


def _get(features, key):
    value = features.get(key)
    return value if isinstance(value, (int, float)) else None


def _get_surface_or_overall(features, surface_key, overall_key):
    """馬場別の値を優先し、なければ通算値にフォールバック。"""
    value = _get(features, surface_key)
    if value is None:
        value = _get(features, overall_key)
    return value


def _course_top3_effective(features):
    """コースtop3率の実効値。

    コース経験3+で勝利0の馬は「top3には来るが勝てない」ため、
    生のtop3率で順位付けすると過大評価される(test期間で+3~5pt)。
    その場合は割引いた値を返す。
    """
    rate = _get(features, 'top3_rate_target_course')
    if rate is None:
        return None
    exp = _get(features, 'target_course_experience_count') or 0
    wins = _get(features, 'win_count_target_course') or 0
    if exp >= 3 and wins == 0:
        return rate * 0.6
    return rate


def _surface_top3_rate(features):
    """対象馬場での通算top3率(芝ダート混在を避ける)。"""
    return _get(features, 'top3_rate_target_surface')


def _surface_avg_finish(features):
    """対象馬場での通算平均着順。経験がなければNone。"""
    if _get(features, 'target_surface_is_turf') == 1:
        return _get(features, 'overall_avg_finish_turf')
    if _get(features, 'target_surface_is_dirt') == 1:
        return _get(features, 'overall_avg_finish_dirt')
    return None


def add_field_compare_features(features_list):
    """Inject field-level comparison features into each feature dict.

    features_list: list of feature dicts, one per starter in the same
    race, in entry order. Dicts are modified in place.
    """
    n = len(features_list)
    if n == 0:
        return

    # --- フィールド全体の強さ(文脈) ---
    top3_vals = [_get(f, 'overall_top3_rate') for f in features_list]
    mean_top3, std_top3 = _mean_std(top3_vals)
    surface_top3_vals = [_surface_top3_rate(f) for f in features_list]
    mean_surface_top3, std_surface_top3 = _mean_std(surface_top3_vals)

    # --- 馬ごとのフィールド内順位・パーセンタイル ---
    # タイム系は馬場状態(良/稍重/重/不良)で基準が変わるため横比較に使わない。
    # 当該コース成績・距離馬場の勝ち鞍・安定性で相対評価する。
    metrics = {
        'field_overall_top3_rate': (
            top3_vals, True,
        ),
        'field_overall_avg_finish': (
            [_get(f, 'overall_avg_finish') for f in features_list], False,
        ),
        'field_recent_3_top3_rate': (
            [_get(f, 'recent_3_top3_rate') for f in features_list], True,
        ),
        'field_overall_win_count': (
            [_get(f, 'overall_win_count') for f in features_list], True,
        ),
        # 対象馬場での通算成績(芝ダート混在のoverall_*を使わない)
        'field_surface_top3_rate': (
            surface_top3_vals, True,
        ),
        'field_surface_avg_finish': (
            [_surface_avg_finish(f) for f in features_list], False,
        ),
        # 当該コースでの成績(経験なし=0として最下位扱い)。
        # 未勝利のtop3常連は実効値を割引いて順位付けする。
        'field_course_top3_rate': (
            [_course_top3_effective(f) for f in features_list], True,
        ),
        'field_course_winless_top3_rate': (
            [_get(f, 'course_winless_top3_rate') for f in features_list],
            False,
        ),
        'field_dist_surface_winless_top3_rate': (
            [
                _get(f, 'dist_surface_winless_top3_rate')
                for f in features_list
            ],
            False,
        ),
        'field_course_win_count': (
            [_get(f, 'win_count_target_course') for f in features_list], True,
        ),
        'field_course_avg_finish': (
            [_get(f, 'avg_finish_target_course') for f in features_list], False,
        ),
        # 対象距離×馬場での勝ち鞍
        'field_dist_surface_win_count': (
            [
                _get(f, 'win_count_target_distance_surface')
                for f in features_list
            ],
            True,
        ),
        # 安定性(馬場別優先、なければ通算)。値が小さいほど安定
        'field_big_loss_rate': (
            [
                _get_surface_or_overall(
                    f,
                    'overall_big_loss_rate_target_surface',
                    'overall_big_loss_rate',
                )
                for f in features_list
            ],
            False,
        ),
        'field_worst_finish': (
            [
                _get_surface_or_overall(
                    f,
                    'overall_worst_finish_target_surface',
                    'overall_worst_finish',
                )
                for f in features_list
            ],
            False,
        ),
        'field_form_x_instability': (
            [_get(f, 'form_x_instability') for f in features_list], False,
        ),
    }
    rank_data = {}
    for name, (values, higher_better) in metrics.items():
        rank_data[name] = _rank_pct(values, higher_better)

    # --- 脚質・ペース構成 ---
    front_flags = [
        1 if (_get(f, 'prev_passing_first') or 99) <= 3 else 0
        for f in features_list
    ]
    closer_flags = [
        1 if (_get(f, 'prev_passing_last_ratio') or 0) >= 0.75 else 0
        for f in features_list
    ]
    front_count = sum(front_flags)
    closer_count = sum(closer_flags)
    front_pct = front_count / n
    closer_pct = closer_count / n

    # 主脚質(style_dominant_group: 0=front,1=middle,2=closer)ベースの
    # フィールド脚質分布。直近8走の通過順から判定するため、
    # 前走のみを見る front_flags より安定した「逃げ馬の多さ」指標になる。
    dominant_groups = [_get(f, 'style_dominant_group') for f in features_list]
    dom_front_flags = [1 if g == 0 else 0 for g in dominant_groups]
    dom_middle_flags = [1 if g == 1 else 0 for g in dominant_groups]
    dom_closer_flags = [1 if g == 2 else 0 for g in dominant_groups]
    dom_front_count = sum(dom_front_flags)
    dom_middle_count = sum(dom_middle_flags)
    dom_closer_count = sum(dom_closer_flags)
    dom_front_pct = dom_front_count / n
    dom_middle_pct = dom_middle_count / n
    dom_closer_pct = dom_closer_count / n
    style_front_rates = [_get(f, 'style_front_rate') for f in features_list]
    style_closer_rates = [_get(f, 'style_closer_rate') for f in features_list]
    mean_style_front_rate, _ = _mean_std(style_front_rates)
    mean_style_closer_rate, _ = _mean_std(style_closer_rates)

    for i, features in enumerate(features_list):
        # フィールド強度の文脈
        features['field_overall_top3_rate_mean'] = mean_top3
        features['field_overall_top3_rate_std'] = std_top3
        features['field_surface_top3_rate_mean'] = mean_surface_top3
        features['field_surface_top3_rate_std'] = std_surface_top3

        # 順位・パーセンタイル(1=最良)
        for name in metrics:
            rank, pct = rank_data[name][i]
            features[f'{name}_rank'] = rank
            features[f'{name}_pct'] = pct

        # ペース構成
        features['field_front_count'] = front_count
        features['field_front_pct'] = front_pct
        features['field_closer_count'] = closer_count
        features['field_closer_pct'] = closer_pct
        is_front = front_flags[i] == 1
        is_closer = closer_flags[i] == 1
        features['is_lone_front_runner'] = (
            int(is_front and front_count == 1)
        )
        features['is_lone_closer'] = (
            int(is_closer and closer_count == 1)
        )
        # 前に行きたい馬が多い展開での差し/追込有利度
        features['closer_x_front_pressure'] = (
            closer_pct if is_closer else 0.0
        )
        # 先行型が密集したときの自身の不利(逃げ争いリスク)
        features['front_x_crowd_pressure'] = (
            front_pct if is_front else 0.0
        )

        # 主脚質ベースのフィールド脚質分布と相互作用
        features['field_style_front_pct'] = dom_front_pct
        features['field_style_middle_pct'] = dom_middle_pct
        features['field_style_closer_pct'] = dom_closer_pct
        features['field_style_front_rate_mean'] = mean_style_front_rate
        features['field_style_closer_rate_mean'] = mean_style_closer_rate
        group = dominant_groups[i]
        is_dom_front = group == 0
        is_dom_closer = group == 2
        features['is_lone_style_front'] = (
            int(is_dom_front and dom_front_count == 1)
        )
        features['is_lone_style_closer'] = (
            int(is_dom_closer and dom_closer_count == 1)
        )
        # 逃げ馬が多い展開での差し/追込の有利度、逃げ同士の潰し合いリスク
        features['closer_x_style_front_pressure'] = (
            dom_front_pct if is_dom_closer else 0.0
        )
        features['front_x_style_crowd_pressure'] = (
            dom_front_pct if is_dom_front else 0.0
        )

        # 脚質条件適性 × 逃げ過多の交互作用。
        # 「条件は逃げ有利」でも逃げ馬が多いレースでは逃げ同士が潰し合う
        # (test期間: 逃げ馬の実top3率はフィールド逃げ率<20%で60%、
        #  60%+で24.6%と単調減少)。
        dom_adv = _get(features, 'dominant_style_condition_advantage')
        features['style_adv_x_front_crowd'] = (
            dom_adv * dom_front_pct if dom_adv is not None else None
        )
        features['style_adv_x_front_lone'] = (
            dom_adv * (1.0 - dom_front_pct) if dom_adv is not None else None
        )
