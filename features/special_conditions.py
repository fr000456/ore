"""Special-condition features: promotion-second, dirt-second, distance-shortening."""

import math

from .common import (
    days_between,
    is_layoff_return,
    parse_date,
    parse_race_class,
    second_start_flag,
)

PROMOTION_SECOND_ODDS_MULTIPLIER = 1.15
PROMOTION_SECOND_CONTEXT_SHRINKAGE = 0.5
UNWON_MAIDEN_CLASS_CHALLENGE_PROBABILITY_FACTOR = 0.35
PROMOTION_SECOND_CONTEXT_FEATURES = (
    'promotion_2nd_prev_finish',
    'promotion_2nd_prev_margin',
    'promotion_2nd_prev_course_match',
    'promotion_2nd_prev_abs_distance_diff',
    'promotion_2nd_prev_last_3f_rank',
    'promotion_2nd_prev_to_prev_interval',
    'promotion_2nd_prev_to_target_interval',
    'target_course_experience_count',
    'top3_rate_target_course',
    'target_distance_surface_experience_count',
    'top3_rate_target_distance_surface',
    'is_tataki_2nd',
    'promotion_2nd_prev_good_result',
    'promotion_2nd_good_target_course_record',
    'promotion_2nd_good_target_distance_record',
    'promotion_2nd_good_result_after_layoff',
)
PROMOTION_SECOND_RESULT_FEATURES_TO_RECALCULATE = (
    'last_finish',
    'recent_3_avg_finish',
    'recent_3_top3_rate',
    'recent_3_avg_finish_turf',
    'recent_3_top3_rate_turf',
    'recent_3_avg_finish_dirt',
    'recent_3_top3_rate_dirt',
    'recent_5_avg_finish',
    'recent_5_top3_rate',
    'recent_5_avg_finish_turf',
    'recent_5_top3_rate_turf',
    'recent_5_avg_finish_dirt',
    'recent_5_top3_rate_dirt',
    'overall_avg_finish',
    'overall_top3_rate',
    'overall_avg_finish_turf',
    'overall_top3_rate_turf',
    'overall_avg_finish_dirt',
    'overall_top3_rate_dirt',
    'top3_rate_target_distance',
    'top3_rate_target_distance_surface',
    'avg_finish_target_distance_surface',
    'solid_rate_target_distance_surface',
    'top3_rate_target_course',
    'avg_finish_target_course',
    'solid_rate_target_course',
    'top3_rate_target_surface',
    'top3_rate_target_condition',
    'avg_finish_target_condition',
    'solid_rate_target_condition',
    'top3_rate_target_class',
    'target_surface_recent_6_race_count',
    'target_surface_recent_6_assessable_count',
    'target_surface_recent_6_good_count',
    'target_surface_recent_6_good_rate',
    'target_surface_recent_6_has_good',
    'prev_course_change_score',
    'avg_last_3f',
    'recent_3_class_margin_finish',
    'recent_1_worst_finish_target_surface',
    'recent_1_big_loss_count_target_surface',
    'recent_3_worst_finish_target_surface',
    'recent_3_big_loss_count_target_surface',
    'recent_5_worst_finish_target_surface',
    'recent_5_big_loss_count_target_surface',
    'layoff_return_count',
    'layoff_return_top3_rate',
    'layoff_return_avg_finish',
    'tataki_2nd_return_count',
    'tataki_2nd_return_top3_rate',
    'tataki_2nd_return_avg_finish',
    'tataki_3rd_return_count',
    'tataki_3rd_return_top3_rate',
    'tataki_3rd_return_avg_finish',
    'overall_worst_finish',
    'overall_big_loss_rate',
    'recent_1_finish_std_target_surface',
    'recent_3_finish_std_target_surface',
    'recent_5_finish_std_target_surface',
    'recent_form_slope',
    'recent_improving_steps',
    'layoff_sequence_count',
    'layoff_improvement_rate',
    'layoff_trend_slope',
    'win_count_target_distance_surface',
    'win_rate_target_distance_surface',
    'best_finish_target_distance_surface',
    'win_count_target_distance',
    'win_rate_target_distance',
    'win_count_target_course',
    'win_rate_target_course',
    'best_finish_target_course',
    'form_x_instability',
    'unwon_unstable_hot',
    'unwon_unstable_hot_turf',
    'overall_worst_finish_target_surface',
    'overall_big_loss_rate_target_surface',
    'win_both_stable',
    'is_unwon_maiden_class_challenge',
)


def should_neutralize_promotion_second_previous_result(
    finish, margin, last_3f_rank=None
):
    # A strong closing kick means the race was actually good; never
    # neutralize it just because the finish was outside the top 3.
    if isinstance(last_3f_rank, (int, float)) and last_3f_rank <= 3:
        return False
    qualifies_as_not_a_heavy_loss = (
        isinstance(finish, (int, float)) and finish <= 8
    ) or (
        isinstance(margin, (int, float)) and margin <= 1.0
    )
    has_no_top_three_finish = (
        not isinstance(finish, (int, float)) or finish > 3
    )
    return qualifies_as_not_a_heavy_loss and has_no_top_three_finish


def should_neutralize_promotion_second_result(features):
    """昇級二戦目の前走結果を中和すべきかを特徴量dictから判定する。

    基本ルールに加え、昇級初戦が大敗(9着以上)でも
    「通算成績が良い馬(overall_top3_rate>=0.4)」かつ
    「ポジティブシグナル1つ以上」の場合は中和する。
    dataset検証: この条件の9着~群はtop3率24.7-25.2%
    (対照の実績薄い馬は14.4-21.1%)。
    """
    finish = features.get('promotion_2nd_prev_finish')
    margin = features.get('promotion_2nd_prev_margin')
    last_3f_rank = features.get('promotion_2nd_prev_last_3f_rank')
    if should_neutralize_promotion_second_previous_result(
        finish, margin, last_3f_rank
    ):
        return True
    if features.get('is_promotion_2nd') != 1:
        return False
    # 上がり3F上位の大敗は「実力はあった」ので中和しない
    if isinstance(last_3f_rank, (int, float)) and last_3f_rank <= 3:
        return False
    if not (isinstance(finish, (int, float)) and finish >= 9):
        return False
    overall_top3 = features.get('overall_top3_rate')
    signal_count = features.get('promotion_2nd_positive_signal_count')
    return (
        isinstance(overall_top3, (int, float))
        and overall_top3 >= 0.4
        and isinstance(signal_count, (int, float))
        and signal_count >= 1
    )


def get_promotion_second_context_values(features):
    previous_result_ignored = (
        features.get('promotion_2nd_prev_result_ignored') == 1
        or (
            features.get('is_promotion_2nd') == 1
            and should_neutralize_promotion_second_result(features)
        )
    )
    previous_finish = (
        None
        if previous_result_ignored
        else features.get('promotion_2nd_prev_finish')
    )
    previous_margin = (
        None
        if previous_result_ignored
        else features.get('promotion_2nd_prev_margin')
    )
    previous_interval = features.get('promotion_2nd_prev_to_prev_interval')
    course_experience = features.get('target_course_experience_count') or 0
    course_top3_rate = features.get('top3_rate_target_course')
    distance_experience = features.get('target_distance_surface_experience_count') or 0
    distance_top3_rate = features.get('top3_rate_target_distance_surface')

    previous_good_result = features.get('promotion_2nd_prev_good_result')
    if previous_good_result is None and not previous_result_ignored:
        previous_good_result = (
            int(previous_finish <= 5 and previous_margin < 1.0)
            if (
                isinstance(previous_finish, (int, float))
                and isinstance(previous_margin, (int, float))
            )
            else None
        )
    good_course_record = (
        int(course_experience > 0 and course_top3_rate >= 0.5)
        if course_top3_rate is not None
        else None
    )
    good_distance_record = (
        int(distance_experience > 0 and distance_top3_rate >= 0.5)
        if distance_top3_rate is not None
        else None
    )

    values = {
        'promotion_2nd_prev_finish': previous_finish,
        'promotion_2nd_prev_margin': previous_margin,
        'promotion_2nd_prev_course_match': features.get(
            'promotion_2nd_prev_course_match'
        ),
        'promotion_2nd_prev_abs_distance_diff': (
            abs(features['promotion_2nd_prev_distance_diff'])
            if features.get('promotion_2nd_prev_distance_diff') is not None
            else None
        ),
        'promotion_2nd_prev_last_3f_rank': (
            None
            if (
                previous_result_ignored
                and not (
                    isinstance(
                        features.get('promotion_2nd_prev_last_3f_rank'),
                        (int, float),
                    )
                    and features['promotion_2nd_prev_last_3f_rank'] <= 3
                )
            )
            else features.get('promotion_2nd_prev_last_3f_rank')
        ),
        'promotion_2nd_prev_to_prev_interval': features.get(
            'promotion_2nd_prev_to_prev_interval'
        ),
        'promotion_2nd_prev_to_target_interval': features.get(
            'promotion_2nd_prev_to_target_interval'
        ),
        'target_course_experience_count': course_experience,
        'top3_rate_target_course': course_top3_rate,
        'target_distance_surface_experience_count': distance_experience,
        'top3_rate_target_distance_surface': distance_top3_rate,
        'is_tataki_2nd': features.get('is_tataki_2nd'),
        'promotion_2nd_prev_good_result': previous_good_result,
        'promotion_2nd_good_target_course_record': good_course_record,
        'promotion_2nd_good_target_distance_record': good_distance_record,
        'promotion_2nd_good_result_after_layoff': features.get(
            'promotion_2nd_good_result_after_layoff'
        ) if previous_result_ignored else (
            int(previous_good_result == 1 and previous_interval >= 90)
            if previous_good_result is not None and previous_interval is not None
            else None
        ),
    }
    return [values[name] for name in PROMOTION_SECOND_CONTEXT_FEATURES]


def apply_promotion_second_boost(
    probability,
    is_promotion_second,
    context_probability=None,
    context_base_rate=None,
):
    probability = float(probability)
    if is_promotion_second != 1 or not 0.0 < probability < 1.0:
        return probability

    odds = probability / (1.0 - probability)
    adjusted_odds = odds * PROMOTION_SECOND_ODDS_MULTIPLIER
    if (
        context_probability is not None
        and context_base_rate is not None
        and 0.0 < context_probability < 1.0
        and 0.0 < context_base_rate < 1.0
    ):
        context_odds_ratio = (
            context_probability / (1.0 - context_probability)
        ) / (
            context_base_rate / (1.0 - context_base_rate)
        )
        context_odds_ratio = min(max(context_odds_ratio, 1.0), 2.0)
        adjusted_odds *= context_odds_ratio ** PROMOTION_SECOND_CONTEXT_SHRINKAGE
    return adjusted_odds / (1.0 + adjusted_odds)


def add_promotion_base_features(features, ctx):
    """Add prev2 finishes/distances and the is_promotion_2nd flag."""
    race_history = ctx.race_history
    target_class = parse_race_class(ctx.target_race_class)

    # 昇級二戦目系

    # 前々走の着順
    if len(race_history) >= 2:
        features['prev2_finish'] = race_history[1].get('finish_position')
    else:
        features['prev2_finish'] = None

    # 前々走のクラス
    if len(race_history) >= 2:
        features['prev2_class'] = race_history[1].get('race_class')
    else:
        features['prev2_class'] = None

    # 前々走の距離
    if len(race_history) >= 2:
        features['prev2_distance'] = race_history[1].get('distance')
    else:
        features['prev2_distance'] = None

    # 前々走と前走の間隔
    if len(race_history) >= 2:
        date1 = parse_date(race_history[0].get('race_date'))
        date2 = parse_date(race_history[1].get('race_date'))
        features['prev2_to_prev_interval'] = days_between(date1, date2)
    else:
        features['prev2_to_prev_interval'] = None

    # 昇級二戦目: 直近の1着を基点とし、その後の2戦目で今回のクラスが
    # 基点のクラスより上の場合にフラグを立てる。基点と今回のクラスを
    # 比較するので、間のレース（L/GIIなど）のクラスは問わない。
    win_index = next(
        (
            i
            for i, race in enumerate(race_history)
            if race.get('finish_position') == 1
        ),
        None,
    )
    promotion_second = False
    if win_index is not None and target_class is not None:
        win_class = parse_race_class(
            race_history[win_index].get('race_class')
        )
        class_promoted = (
            win_class is not None and win_class < target_class
        )
        if class_promoted:
            if win_index == 1:
                # 勝利の翌走が1戦目、今回が literal 2戦目
                promotion_second = True
            elif win_index == 2:
                # literal 2戦目（race_history[0]）が休み明けなら
                # 休み明けスキップの影響で今回が実質2戦目
                promotion_second = is_layoff_return(race_history, 0)

    features['is_promotion_2nd'] = (
        int(promotion_second) if target_class is not None else None
    )
    # 昇級初戦（勝利後最初の出走）の履歴index。前走結果無視の対象。
    # 休み明けスキップで実質2戦目になった場合、race_history[0] は
    # literal 2戦目（休み明け）なので、無視対象は別indexになる。
    features['promotion_2nd_prev_history_index'] = (
        win_index - 1
        if promotion_second and win_index is not None
        else None
    )


def add_promotion_detail_features(features, ctx):
    """Add promotion-second detail features (course/distance/result context)."""
    race_history = ctx.race_history
    target_race_date = ctx.target_race_date
    target_race_distance = ctx.target_race_distance
    target_race_course = ctx.target_race_course

    is_promotion_second = features['is_promotion_2nd'] == 1
    prev_idx = features.get('promotion_2nd_prev_history_index')
    # 昇級二戦目の基点は昇級初戦（勝利後最初の出走）。休み明けスキップで
    # 実質2戦目の場合は race_history[0] ではなく別indexになる。
    promotion_second_previous_race = (
        race_history[prev_idx]
        if (
            is_promotion_second
            and isinstance(prev_idx, int)
            and 0 <= prev_idx < len(race_history)
        )
        else (race_history[0] if race_history else {})
    )
    previous_race_course = promotion_second_previous_race.get('course')
    features['promotion_2nd_prev_course_match'] = (
        int(target_race_course in previous_race_course)
        if (
            is_promotion_second
            and target_race_course
            and isinstance(previous_race_course, str)
        )
        else None
    )
    previous_race_distance = promotion_second_previous_race.get('distance')
    features['promotion_2nd_prev_distance_diff'] = (
        target_race_distance - previous_race_distance
        if (
            is_promotion_second
            and isinstance(target_race_distance, (int, float))
            and isinstance(previous_race_distance, (int, float))
        )
        else None
    )
    features['promotion_2nd_prev_abs_distance_diff'] = (
        abs(features['promotion_2nd_prev_distance_diff'])
        if features['promotion_2nd_prev_distance_diff'] is not None
        else None
    )
    previous_race_finish = promotion_second_previous_race.get('finish_position')
    features['promotion_2nd_prev_finish'] = (
        previous_race_finish if is_promotion_second else None
    )
    try:
        previous_race_margin = float(promotion_second_previous_race.get('margin'))
    except (TypeError, ValueError):
        previous_race_margin = None
    features['promotion_2nd_prev_margin'] = (
        previous_race_margin
        if is_promotion_second
        and previous_race_margin is not None
        and math.isfinite(previous_race_margin)
        else None
    )
    features['promotion_2nd_prev_last_3f_rank'] = (
        promotion_second_previous_race.get('last_3f_rank')
        if is_promotion_second
        else None
    )
    if (
        is_promotion_second
        and isinstance(prev_idx, int)
        and prev_idx + 1 < len(race_history)
    ):
        prev_race_date = parse_date(
            race_history[prev_idx].get('race_date')
        )
        before_prev_date = parse_date(
            race_history[prev_idx + 1].get('race_date')
        )
        features['promotion_2nd_prev_to_prev_interval'] = days_between(
            prev_race_date, before_prev_date
        )
    else:
        features['promotion_2nd_prev_to_prev_interval'] = None
    promotion_second_previous_date = parse_date(
        promotion_second_previous_race.get('race_date')
    )
    features['promotion_2nd_prev_to_target_interval'] = (
        days_between(target_race_date, promotion_second_previous_date)
        if is_promotion_second and target_race_date and promotion_second_previous_date
        else None
    )
    features['promotion_2nd_prev_good_result'] = (
        int(
            promotion_second_previous_race.get('finish_position') <= 5
            and features['promotion_2nd_prev_margin'] < 1.0
        )
        if (
            is_promotion_second
            and isinstance(promotion_second_previous_race.get('finish_position'), (int, float))
            and features['promotion_2nd_prev_margin'] is not None
        )
        else None
    )
    features['promotion_2nd_good_target_course_record'] = (
        int(
            features['target_course_experience_count'] > 0
            and features['top3_rate_target_course'] >= 0.5
        )
        if is_promotion_second and features['top3_rate_target_course'] is not None
        else None
    )
    features['promotion_2nd_good_target_distance_record'] = (
        int(
            features['target_distance_surface_experience_count'] > 0
            and features['top3_rate_target_distance_surface'] >= 0.5
        )
        if (
            is_promotion_second
            and features['top3_rate_target_distance_surface'] is not None
        )
        else None
    )
    features['promotion_2nd_good_result_after_layoff'] = (
        int(
            features['promotion_2nd_prev_good_result'] == 1
            and features['promotion_2nd_prev_to_prev_interval'] >= 90
        )
        if (
            features['promotion_2nd_prev_good_result'] is not None
            and features['promotion_2nd_prev_to_prev_interval'] is not None
        )
        else None
    )

    # 昇級二戦目の「材料の組み合わせ」: コース適性・距離馬場適性・
    # 昇級初戦の上がり3F上位の3シグナルのカウント。
    # test期間で 0個→21.0% / 3個→48.5% と明確な勾配あり。
    if is_promotion_second:
        features['promotion_2nd_positive_signal_count'] = (
            int(features.get('promotion_2nd_good_target_course_record') == 1)
            + int(features.get('promotion_2nd_good_target_distance_record') == 1)
            + int(
                isinstance(
                    features.get('promotion_2nd_prev_last_3f_rank'),
                    (int, float),
                )
                and features['promotion_2nd_prev_last_3f_rank'] <= 3
            )
        )
    else:
        features['promotion_2nd_positive_signal_count'] = None


def add_second_race_flags(features, ctx):
    """Add dirt-second, distance-shortening-second and poor-finish flags."""
    race_history = ctx.race_history
    target_race_surface = ctx.target_race_surface
    target_race_distance = ctx.target_race_distance

    # ダート二戦目フラグ: 生涯で2戦目のダート出走。
    # 基点は生涯初のダート戦。2戦目は休み明けでもフラグを立て、
    # 2戦目が休み明けなら休み明けスキップの影響で次の出走もフラグが立つ。
    if target_race_surface == 'ダート':
        features['is_dirt_2nd'] = int(
            second_start_flag(
                race_history,
                lambda race: race.get('surface') == 'ダート',
            )
        )
    else:
        features['is_dirt_2nd'] = 0

    # The previous same-surface run must be the shortest on that surface,
    # and today's distance must be its second start at that distance.
    # NOTE: is_shortening_2nd intentionally uses the raw history (no
    # layoff exclusion); the 53d layoff reset applies only to
    # is_promotion_2nd.
    surface_distances = [
        race.get('distance')
        for race in race_history
        if target_race_surface and race.get('surface') == target_race_surface
        and isinstance(race.get('distance'), (int, float))
        and race.get('distance') > 0
    ]
    same_surface_target_distance_races = [
        race for race in race_history
        if target_race_surface
        and race.get('surface') == target_race_surface
        and race.get('distance') == target_race_distance
    ]
    previous_race_is_target_surface = (
        bool(race_history)
        and race_history[0].get('surface') == target_race_surface
    )
    features['is_shortening_2nd'] = (
        int(
            previous_race_is_target_surface
            and race_history[0].get('distance') == target_race_distance
            and len(same_surface_target_distance_races) == 1
            and bool(surface_distances)
            and race_history[0].get('distance') == min(surface_distances)
        )
        if target_race_surface and target_race_distance and surface_distances
        else None
    )

    # Previous win followed by a poor finish; class movement is captured separately.
    # Data check: finishes 5-8 after a win still perform at/above base
    # rate, so "poor" starts at 9th.
    prev_finish = race_history[0].get('finish_position') if race_history else None
    prev2_finish = race_history[1].get('finish_position') if len(race_history) >= 2 else None
    features['is_win_then_poor_finish_2nd'] = int(
        prev2_finish == 1
        and isinstance(prev_finish, (int, float))
        and prev_finish >= 9
    )


def init_promotion_ignore_features(features):
    """Initialize promotion-second result-ignoring bookkeeping keys."""
    features['promotion_2nd_prev_result_ignored'] = 0
    features['promotion_2nd_prev_actual_finish'] = None
    features['promotion_2nd_prev_actual_margin'] = None
    features['promotion_2nd_prev_actual_last_3f_rank'] = None
