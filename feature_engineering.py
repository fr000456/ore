"""Feature orchestration and prediction post-processing.

calculate_horse_features delegates to the modules in features/ and preserves
the historical feature set. Post-prediction adjustment helpers stay here.
"""

import math
import re
import sqlite3
from datetime import datetime

from features import (
    aptitude,
    class_context,
    gates,
    last3f_field,
    race_name_bias,
    race_detail,
    recent_form,
    second_start,
    special_conditions,
    style,
    top3_context,
)
from features.common import (
    FeatureContext,
    days_between,
    get_connection,
    normalize_race_date,
    parse_date,
    parse_field_size,
    parse_gate,
    parse_race_class,
)

# Re-exports for backward compatibility (existing callers import these names
# from feature_engineering).
from features.class_context import is_unwon_maiden_class_challenge
from features.gates import (
    COURSE_GATE_BIAS_PRIOR_STARTERS,
    GATE_POSITION_GROUPS,
    HORSE_GATE_PREFERENCE_PRIOR_STARTS,
    gate_position_group,
    get_course_gate_bias,
    get_course_gate_history,
    get_horse_gate_preference,
    normalized_gate_position,
)
from features.recent_form import (
    RECENT_PERFORMANCE_CLASS_WEIGHT,
    RECENT_PERFORMANCE_MARGIN_WEIGHT,
)
from features.special_conditions import (
    PROMOTION_SECOND_CONTEXT_FEATURES,
    PROMOTION_SECOND_CONTEXT_SHRINKAGE,
    PROMOTION_SECOND_ODDS_MULTIPLIER,
    PROMOTION_SECOND_RESULT_FEATURES_TO_RECALCULATE,
    apply_promotion_second_boost,
    get_promotion_second_context_values,
    should_neutralize_promotion_second_result,
)

DB_PATH = 'horse_analysis.db'
UNWON_MAIDEN_CLASS_CHALLENGE_PROBABILITY_FACTOR = 0.35
# 「コース(または距離馬場)でtop3常連だが勝ち鞍0」の過大評価補正。
# condition test期間で course_winless_top3_rate>=0.4 が +4.3pt、
# 距離馬場も同時該当で +6.4pt の過大評価。win目的変数は較正済みのため
# top3確率にのみ適用する。
COURSE_WINLESS_TOP3_RATE_THRESHOLD = 0.4
COURSE_WINLESS_TOP3_PROBABILITY_FACTOR = 0.85
BOTH_WINLESS_TOP3_PROBABILITY_FACTOR = 0.79
# 「コース&距離馬場の両方で勝利があり安定(大敗少)」の過小評価ブーストと、
# 「両方勝利あるが大敗多」の過大評価ペナルティ。
# condition test期間で 乖離 -4.0pt / +4.2pt、open でも -12pt級の過小評価。
# top3確率にのみ適用する。
CONDITION_BOTH_WINS_UNSTABLE_BIG_LOSS_THRESHOLD = 0.4
CONDITION_BOTH_WINS_STABLE_BOOST_FACTOR = 1.10
CONDITION_BOTH_WINS_UNSTABLE_PENALTY_FACTOR = 0.80
# condition区分専用: 同クラスで安定した実績(top3率0.4-0.6・経験3走以上)を持つ
# 馬の過小評価ブースト。test期間で約-6.4ptの乖離。昇級・降級馬は対象外。
SAME_CLASS_RECORD_MIN_EXPERIENCE = 3
SAME_CLASS_RECORD_RATE_MIN = 0.4
SAME_CLASS_RECORD_RATE_MAX = 0.6
SAME_CLASS_RECORD_BOOST_FACTOR = 1.15

SURFACE_FILTERED_FINISH_FEATURES = {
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
}
NULL_AS_NAN_FEATURES = SURFACE_FILTERED_FINISH_FEATURES | {
    'prev_last_3f_rank',
    'target_race_class',
    'prev_race_class',
    'race_class_change',
    'is_class_up',
    'is_class_down',
    'target_gate',
    'target_field_size',
    'target_gate_position',
    'top3_rate_target_condition',
    'top3_rate_target_distance_surface',
    'top3_rate_target_class',
    'is_promotion_2nd',
    'is_shortening_2nd',
    'target_surface_recent_6_good_rate',
    'target_surface_recent_6_has_good',
    'layoff_return_top3_rate',
    'layoff_return_avg_finish',
    'tataki_2nd_return_top3_rate',
    'tataki_2nd_return_avg_finish',
    'tataki_3rd_return_top3_rate',
    'tataki_3rd_return_avg_finish',
    'recent_1_worst_finish_target_surface',
    'recent_1_big_loss_count_target_surface',
    'recent_3_worst_finish_target_surface',
    'recent_3_big_loss_count_target_surface',
    'recent_5_worst_finish_target_surface',
    'recent_5_big_loss_count_target_surface',
    'recent_1_finish_std_target_surface',
    'recent_3_finish_std_target_surface',
    'recent_5_finish_std_target_surface',
    'win_rate_target_distance_surface',
    'best_finish_target_distance_surface',
    'win_rate_target_distance',
    'win_rate_target_course',
    'best_finish_target_course',
    'course_winless_top3_rate',
    'dist_surface_winless_top3_rate',
    'avg_last_3f_target_surface',
    'recent_5_avg_l3f_diff_best',
    'recent_5_avg_l3f_diff_best_target_surface',
    'recent_5_avg_l3f_diff_board',
    'recent_5_avg_l3f_diff_board_target_surface',
    'recent_5_avg_l3f_diff_second',
    'recent_5_avg_l3f_diff_second_target_surface',
    'recent_5_l3f_rank1_count',
    'recent_5_l3f_rank1_count_target_surface',
    'recent_5_l3f_top3_count',
    'recent_5_l3f_top3_count_target_surface',
    'prev_l3f_diff_best',
    'prev_l3f_diff_board',
    'prev_l3f_diff_second',
    'prev_l3f_field_rank',
    'recent_3_same_class_count',
    'recent_3_avg_class_diff',
    'recent_3_avg_finish_target_class',
    'recent_3_top3_rate_target_class',
    'style_front_rate',
    'style_closer_rate',
    'style_dominant_group',
    'style_escape_rate',
    'style_press_rate',
    'style_dominant_detailed_group',
    'front_top3_rate_target_surface',
    'closer_top3_rate_target_surface',
    'escape_top3_rate_target_surface',
    'press_top3_rate_target_surface',
    'condition_style_front_advantage',
    'condition_style_middle_advantage',
    'condition_style_closer_advantage',
    'condition_style_escape_advantage',
    'condition_style_press_advantage',
    'dominant_style_condition_advantage',
    'dominant_detailed_style_condition_advantage',
    'field_style_front_rate_mean',
    'field_style_closer_rate_mean',
    'style_adv_x_front_crowd',
    'style_adv_x_front_lone',
    'overall_worst_finish',
    'overall_big_loss_rate',
    'recent_form_slope',
    'recent_improving_steps',
    'layoff_improvement_rate',
    'layoff_trend_slope',
    'target_distance',
    'target_course_is_東京',
    'target_course_is_中京',
    'target_course_is_新潟',
    'target_course_is_中山',
    'target_course_is_福島',
    'target_course_is_函館',
    'target_course_is_札幌',
    'target_course_is_阪神',
    'target_course_is_京都',
    'target_course_is_小倉',
    'target_surface_is_turf',
    'target_surface_is_dirt',
    'promotion_2nd_positive_signal_count',
    'form_x_instability',
    'unwon_unstable_hot',
    'unwon_unstable_hot_turf',
    'overall_worst_finish_target_surface',
    'overall_big_loss_rate_target_surface',
    'overall_win_rate',
    'best_finish_time_target_distance_surface',
    'field_overall_top3_rate_mean',
    'field_overall_top3_rate_std',
    'field_overall_top3_rate_rank',
    'field_overall_top3_rate_pct',
    'field_overall_avg_finish_rank',
    'field_overall_avg_finish_pct',
    'field_recent_3_top3_rate_rank',
    'field_recent_3_top3_rate_pct',
    'field_overall_win_count_rank',
    'field_overall_win_count_pct',
    'field_surface_top3_rate_mean',
    'field_surface_top3_rate_std',
    'field_surface_top3_rate_rank',
    'field_surface_top3_rate_pct',
    'field_surface_avg_finish_rank',
    'field_surface_avg_finish_pct',
    'field_course_top3_rate_rank',
    'field_course_top3_rate_pct',
    'field_course_winless_top3_rate_rank',
    'field_course_winless_top3_rate_pct',
    'field_dist_surface_winless_top3_rate_rank',
    'field_dist_surface_winless_top3_rate_pct',
    'field_course_win_count_rank',
    'field_course_win_count_pct',
    'field_course_avg_finish_rank',
    'field_course_avg_finish_pct',
    'field_dist_surface_win_count_rank',
    'field_dist_surface_win_count_pct',
    'field_big_loss_rate_rank',
    'field_big_loss_rate_pct',
    'field_worst_finish_rank',
    'field_worst_finish_pct',
    'field_form_x_instability_rank',
    'field_form_x_instability_pct',
    'win_both_stable',
    'promotion_2nd_prev_course_match',
    'promotion_2nd_prev_distance_diff',
    'promotion_2nd_prev_finish',
    'promotion_2nd_prev_margin',
    'promotion_2nd_prev_last_3f_rank',
    'promotion_2nd_prev_to_prev_interval',
    'promotion_2nd_prev_to_target_interval',
    'target_gate_group',
    'course_gate_group_top3_rate',
    'course_gate_group_expected_rate',
    'course_gate_group_advantage',
    'horse_gate_group_top3_rate',
    'horse_gate_group_advantage',
} | set(race_detail.RACE_DETAIL_FEATURE_NAMES)


def apply_unwon_maiden_class_challenge_penalty(probability, features):
    if features.get('is_unwon_maiden_class_challenge') != 1:
        return probability
    return probability * UNWON_MAIDEN_CLASS_CHALLENGE_PROBABILITY_FACTOR


def apply_course_winless_top3_penalty(probability, features):
    """「top3常連だがコース/距離馬場未勝利」の過大評価を補正する。

    course_winless_top3_rate / dist_surface_winless_top3_rate は
    経験3+かつ当該条件での勝利0の馬にのみ値が入る。
    """
    course_rate = features.get('course_winless_top3_rate')
    dist_rate = features.get('dist_surface_winless_top3_rate')
    course_hit = (
        isinstance(course_rate, (int, float))
        and course_rate >= COURSE_WINLESS_TOP3_RATE_THRESHOLD
    )
    dist_hit = (
        isinstance(dist_rate, (int, float))
        and dist_rate >= COURSE_WINLESS_TOP3_RATE_THRESHOLD
    )
    if course_hit and dist_hit:
        return probability * BOTH_WINLESS_TOP3_PROBABILITY_FACTOR
    if course_hit:
        return probability * COURSE_WINLESS_TOP3_PROBABILITY_FACTOR
    return probability


def apply_condition_win_stability_adjustment(probability, features):
    """「コース&距離馬場の両方で勝利」の馬の安定性に応じて補正する。

    両方勝利 & 大敗率<0.4 は test期間で約-4pt過小評価のためブースト、
    両方勝利 & 大敗率>=0.4 は約+4pt過大評価のためペナルティ。
    """
    if (features.get('win_count_target_course') or 0) < 1:
        return probability
    if (features.get('win_count_target_distance_surface') or 0) < 1:
        return probability
    big_loss_rate = features.get('overall_big_loss_rate_target_surface')
    if not isinstance(big_loss_rate, (int, float)):
        return probability
    # ブーストは「両勝利」の実績が各2走以上ある馬に限定する。
    # 経験1走での勝利は偶然性が高く、休み明け等と重なると過大評価になりやすい。
    experience_ds = features.get('target_distance_surface_experience_count') or 0
    experience_course = features.get('target_course_experience_count') or 0
    if big_loss_rate >= CONDITION_BOTH_WINS_UNSTABLE_BIG_LOSS_THRESHOLD:
        # 大敗多ペナルティは経験4走以上でのみ有意(+5.5pt)。経験2-3走は+1.6ptと弱く、
        # 少数経験の大敗率はノイズになりやすいため補正なしとする。
        if experience_ds >= 4:
            return probability * CONDITION_BOTH_WINS_UNSTABLE_PENALTY_FACTOR
        return probability
    if experience_ds >= 2 and experience_course >= 2:
        return probability * CONDITION_BOTH_WINS_STABLE_BOOST_FACTOR
    return probability


def apply_same_class_record_boost(probability, features):
    """condition区分専用: 同クラスで安定した実績を持つ馬の過小評価を補正。

    対象: 昇級・降級でなく、対象クラス経験3走以上、
    同クラスtop3率が0.4-0.6の馬。test期間で約-6.4pt過小評価。
    他区分では同セルが逆方向の乖離のため、conditionのみで使用すること。
    """
    if features.get('is_class_up') == 1 or features.get('is_class_down') == 1:
        return probability
    if (features.get('target_class_experience_count') or 0) < SAME_CLASS_RECORD_MIN_EXPERIENCE:
        return probability
    rate = features.get('top3_rate_target_class')
    if not isinstance(rate, (int, float)):
        return probability
    if not (SAME_CLASS_RECORD_RATE_MIN <= rate < SAME_CLASS_RECORD_RATE_MAX):
        return probability
    return probability * SAME_CLASS_RECORD_BOOST_FACTOR


def apply_hanshin_jf_main_index_adjustment(
    probability, target_race_name, features
):
    """Apply experimental JF-only adjustments to main-index probabilities."""
    if probability is None:
        return probability
    race_name_key = race_name_bias.normalize_race_name_key(target_race_name)
    if race_name_key != '阪神ジュベナイルF':
        return probability

    adjustment = 0.0
    horse_weight = features.get('target_horse_weight')
    if isinstance(horse_weight, (int, float)) and horse_weight >= 450:
        adjustment += 0.01
    if features.get('prev_race_nige') == 1:
        adjustment -= 0.01
    return min(1.0, max(0.0, probability + adjustment))


def calculate_horse_features(
    horse_id,
    race_history,
    target_race_date=None,
    target_race_distance=None,
    target_race_surface=None,
    target_race_course=None,
    target_race_class=None,
    target_gate=None,
    target_field_size=None,
    target_horse_weight=None,
    field_gates=None,
    target_race_name=None,
    _allow_promotion_second_result_ignoring=True,
):
    """
    特定の馬の特徴量を計算

    Args:
        horse_id: 馬ID
        race_history: その馬の過去レース履歴（辞書のリスト）
        target_race_date: 予測対象のレース日付（Noneの場合は最新レースを対象）
        target_race_distance: 予測対象のレース距離
        target_race_surface: 予測対象のレース馬場（芝・ダート）
        target_race_course: 予測対象のレース競馬場
        target_race_class: 予測対象のレースクラス（0〜9）
        target_gate: 予測対象の枠番（1〜8）
        target_field_size: 予測対象レースの出走頭数
        target_horse_weight: 予測対象レースの馬体重（当日発表時のみ）
        field_gates: 出走全馬の枠番リスト（レース内枠順分布用）

    Returns:
        特徴量の辞書
    """
    if not race_history and target_race_date is None:
        return {}

    race_history = race_history or []

    # 日付でソート
    race_history = sorted(race_history, key=lambda x: x.get('race_date', ''), reverse=True)

    # ターゲットレース日付
    if target_race_date is None:
        target_race_date = parse_date(race_history[0].get('race_date')) if race_history else None

    # target_race_dateより後のレースを除外（AI予測時に未来のレースを含まないように）
    if target_race_date:
        race_history = [r for r in race_history if parse_date(r.get('race_date')) < target_race_date]

    # コース名から数字を削除して統一
    if target_race_course:
        target_race_course = re.sub(r'[0-9]', '', target_race_course)

    features = {
        'horse_id': horse_id,
        'total_races': len(race_history),
        'prev_last_3f_rank': race_history[0].get('last_3f_rank') if race_history else None,
    }
    target_gate = parse_gate(target_gate)
    target_field_size = parse_field_size(target_field_size)
    target_gate_date = (
        target_race_date.strftime('%Y/%m/%d')
        if isinstance(target_race_date, datetime)
        else normalize_race_date(target_race_date)
    )

    ctx = FeatureContext(
        horse_id=horse_id,
        race_history=race_history,
        target_race_date=target_race_date,
        target_race_distance=target_race_distance,
        target_race_surface=target_race_surface,
        target_race_course=target_race_course,
        target_race_class=target_race_class,
        target_gate=target_gate,
        target_field_size=target_field_size,
        target_gate_date=target_gate_date,
        target_race_name=target_race_name,
    )
    ctx.extra['target_horse_weight'] = target_horse_weight
    ctx.extra['field_gates'] = field_gates

    gates.add_gate_features(features, ctx)
    style.add_style_features(features, ctx)
    class_context.add_class_context_features(features, ctx)
    recent_form.add_recent_form_features(features, ctx)
    aptitude.add_distance_features(features, ctx)
    aptitude.add_course_features(features, ctx)
    aptitude.add_surface_features(features, ctx)
    recent_form.add_race_context_features(features, ctx)
    aptitude.add_prev_condition_flags(features, ctx)
    aptitude.add_target_condition_flags(features, ctx)
    special_conditions.add_promotion_base_features(features, ctx)
    special_conditions.add_promotion_detail_features(features, ctx)
    aptitude.add_distance_change_features(features, ctx)
    special_conditions.add_second_race_flags(features, ctx)
    aptitude.add_course_change_score(features, ctx)
    recent_form.add_last3f_features(features, ctx)
    last3f_field.add_last3f_field_features(features, ctx)
    top3_context.add_top3_context_features(features, ctx)
    race_name_bias.add_race_name_bias_features(features, ctx)
    race_detail.add_race_detail_features(features, ctx)
    second_start.add_second_start_features(features, ctx)
    special_conditions.init_promotion_ignore_features(features)

    if (
        _allow_promotion_second_result_ignoring
        and features['is_promotion_2nd'] == 1
        and should_neutralize_promotion_second_result(features)
    ):
        previous_finish = features['promotion_2nd_prev_finish']
        previous_margin = features['promotion_2nd_prev_margin']
        previous_last_3f_rank = features['promotion_2nd_prev_last_3f_rank']
        features['promotion_2nd_prev_result_ignored'] = 1
        features['promotion_2nd_prev_actual_finish'] = previous_finish
        features['promotion_2nd_prev_actual_margin'] = previous_margin
        features['promotion_2nd_prev_actual_last_3f_rank'] = (
            previous_last_3f_rank
        )

        # 昇級初戦（勝利後最初の出走）だけを履歴から除外して再計算する。
        # 休み明けスキップで実質2戦目になったケースでは race_history[0] は
        # literal 2戦目なので、index 0 を機械的に落とすと休み明けスキップが
        # 成績評価にまで波及してしまう。
        prev_idx = features.get('promotion_2nd_prev_history_index')
        if isinstance(prev_idx, int) and 0 <= prev_idx < len(race_history):
            reduced_history = (
                race_history[:prev_idx] + race_history[prev_idx + 1:]
            )
        else:
            reduced_history = race_history[1:]
        earlier_features = calculate_horse_features(
            horse_id,
            reduced_history,
            target_race_date=target_race_date,
            target_race_distance=target_race_distance,
            target_race_surface=target_race_surface,
            target_race_course=target_race_course,
            target_race_class=target_race_class,
            target_gate=target_gate,
            target_field_size=target_field_size,
            target_horse_weight=target_horse_weight,
            field_gates=field_gates,
            target_race_name=target_race_name,
            _allow_promotion_second_result_ignoring=False,
        )
        for feature_name in (
            PROMOTION_SECOND_RESULT_FEATURES_TO_RECALCULATE
            + race_detail.RACE_DETAIL_FEATURE_NAMES
        ):
            features[feature_name] = earlier_features.get(feature_name)

        features['promotion_2nd_prev_finish'] = None
        features['promotion_2nd_prev_margin'] = None
        if not (
            isinstance(previous_last_3f_rank, (int, float))
            and previous_last_3f_rank <= 3
        ):
            features['prev_last_3f_rank'] = None
            features['promotion_2nd_prev_last_3f_rank'] = None
        features['is_win_then_poor_finish_2nd'] = 0
        features['promotion_2nd_good_target_course_record'] = (
            int(
                features['target_course_experience_count'] > 0
                and features['top3_rate_target_course'] >= 0.5
            )
            if features['top3_rate_target_course'] is not None
            else None
        )
        features['promotion_2nd_good_target_distance_record'] = (
            int(
                features['target_distance_surface_experience_count'] > 0
                and features['top3_rate_target_distance_surface'] >= 0.5
            )
            if features['top3_rate_target_distance_surface'] is not None
            else None
        )

    return features


def get_horse_race_history(horse_id):
    """特定の馬のレース履歴を取得"""
    conn = get_connection()
    # SQLインジェクション対策：horse_idをエスケープ
    escaped_id = horse_id.replace("'", "''")
    query = f'''
        SELECT * FROM horse_data_dtl
        WHERE horse_id = '{escaped_id}'
        ORDER BY race_date DESC
    '''
    try:
        cur = conn.execute(query)
        columns = [description[0] for description in cur.description]
        rows = cur.fetchall()
        # 辞書のリストに変換
        data = [dict(zip(columns, row)) for row in rows]
        return data
    except Exception as e:
        print(f"Error reading race history for {horse_id}: {e}")
        return []
    finally:
        conn.close()


def calculate_features_for_horses(horse_ids, target_race_date=None):
    """
    複数の馬の特徴量を一括計算

    Args:
        horse_ids: 馬IDのリスト
        target_race_date: 予測対象のレース日付

    Returns:
        特徴量の辞書のリスト
    """
    all_features = []

    for horse_id in horse_ids:
        race_history = get_horse_race_history(horse_id)
        features = calculate_horse_features(horse_id, race_history, target_race_date)
        all_features.append(features)

    return all_features


def apply_recent_performance_balance(
    probability,
    features,
    threshold_recent=6,
    threshold_performance=0.3,
    penalty_factor=0.3,
    rescue_factor=1.35,
    bonus_factor=1.0,
):
    """Balance recent class- and margin-adjusted form with course aptitude."""
    recent_performance = features.get('recent_3_class_margin_finish')
    if recent_performance is None:
        recent_performance = features.get('recent_3_avg_finish')
    target_course_performance = features.get('top3_rate_target_course', 0)
    target_distance_performance = features.get('top3_rate_target_distance', 0)

    # Noneチェック
    if recent_performance is None:
        return probability
    if target_course_performance is None:
        target_course_performance = 0
    if target_distance_performance is None:
        target_distance_performance = 0

    # 条件1: 近走も悪ければ同距離、コース実績もない→消去
    if recent_performance > threshold_recent and target_course_performance < threshold_performance and target_distance_performance < threshold_performance:
        previous_margin = features.get('dirt_maiden_previous_margin')
        dirt_maiden_positive_signal = (
            features.get('dirt_maiden_is_second_dirt_start') == 1
            and features.get('dirt_maiden_previous_surface_is_dirt') == 1
            and features.get('dirt_maiden_previous_last3f_top3') == 1
            and isinstance(previous_margin, (int, float))
            and previous_margin <= 1.0
        )
        dirt_maiden_distance_shortening_signal = (
            features.get('dirt_maiden_is_second_start_after_distance_drop') == 1
            and features.get('dirt_maiden_previous_surface_is_dirt') == 1
            and features.get('dirt_maiden_previous_good_finish') == 1
        )
        if dirt_maiden_positive_signal or dirt_maiden_distance_shortening_signal:
            return probability
        # 二戦目系パターン＋まずまずのコース実績（大敗なし）がある場合は
        # 近走不振をペナルティで消さない
        if features.get('second_start_decent_course_record') == 1:
            return probability
        return probability * penalty_factor

    # 条件2: 近走が悪いが得意コース、距離→消去はしない
    if recent_performance > threshold_recent and (target_course_performance >= threshold_performance or target_distance_performance >= threshold_performance):
        return probability * rescue_factor

    # 条件3: 近走がいいが不得意コース、距離→消去はしない
    if recent_performance <= threshold_recent and target_course_performance < threshold_performance and target_distance_performance < threshold_performance:
        return probability * 1.0  # 変更なし

    # 条件4: 近走もいいし得意コース、距離→加点
    if recent_performance <= threshold_recent and (target_course_performance >= threshold_performance or target_distance_performance >= threshold_performance):
        return probability * bonus_factor

    return probability


def apply_gi_prev_class_adjustment(probability, features):
    """G1出走時に前走・前々走クラスに基づいて確率を調整する。

    G1前走（クラス9）やOP前走（クラス8）の実績がある馬を
    適切に評価する。前々走クラスも併せて評価し、
    「前走G1＋前々走G1」を最も高く評価する。
    """
    probability = float(probability)
    if not 0.0 < probability < 1.0:
        return probability

    prev_class = features.get('prev_race_class')
    prev2_class = features.get('prev2_class')

    def norm(cls):
        try:
            return int(cls)
        except (TypeError, ValueError):
            return None

    prev_class = norm(prev_class)
    prev2_class = norm(prev2_class)

    if prev_class is None:
        return probability

    # 前走×前々走クラス別ブースト係数（過去データのG1 3着内率に基づく）
    # 前走G1 + 前々走G1: 35.7%
    # 前走G1 + 前々走OP: 27.7%
    # 前走OP + 前々走G1: 25.2%
    # 前走OP + その他: 20.5%
    # 前走G1のみ（前々走不明）: 29.8%
    boost_map = {
        (9, 9): 1.40,   # G1 ← G1
        (9, 8): 1.30,   # G1 ← OP
        (9, None): 1.25,  # G1 ← 不明
        (8, 9): 1.25,   # OP ← G1
        (8, None): 1.10,  # OP ← 不明
    }

    key = (prev_class, prev2_class)
    boost = boost_map.get(key, 1.0)
    if boost == 1.0:
        return probability

    odds = probability / (1.0 - probability)
    adjusted_odds = odds * boost
    return adjusted_odds / (1.0 + adjusted_odds)


if __name__ == '__main__':
    # テスト実行
    conn = get_connection()
    cur = conn.execute('SELECT horse_id FROM horse_data_hd LIMIT 5')
    test_horses = [row[0] for row in cur.fetchall()]
    conn.close()

    print(f"テスト対象馬: {test_horses}")

    for horse_id in test_horses:
        race_history = get_horse_race_history(horse_id)
        features = calculate_horse_features(horse_id, race_history)
        print(f"\n馬ID: {horse_id}")
        print(f"特徴量数: {len(features)}")
        print(f"総レース数: {features.get('total_races', 0)}")
        print(f"最近3走平均着順: {features.get('recent_3_avg_finish')}")
        print(f"最近3走3着以内率: {features.get('recent_3_top3_rate')}")
