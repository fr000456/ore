"""Race-detail features: running position, pace, horse weight, track condition."""

import math
import re

from .common import parse_date

POSITION_BUCKETS = [1000, 1200, 1400, 1600, 1800, 2000, 2200, 2400, 2600, 3000]
TRACK_CONDITIONS = ('良', '稍', '重', '不')
HIGH_PACE_DIFF_THRESHOLD = -2.0

RACE_DETAIL_FEATURE_NAMES = (
    'prev_passing_first',
    'prev_passing_last',
    'prev_passing_gain',
    'prev_passing_last_ratio',
    'recent_5_avg_passing_last',
    'prev_pace_first',
    'prev_pace_second',
    'prev_pace_total',
    'prev_pace_diff',
    'recent_3_avg_pace_first',
    'recent_3_avg_pace_second',
    'recent_3_avg_pace_diff',
    'high_pace_race_count',
    'high_pace_top3_rate',
    'high_pace_avg_finish',
    'prev_horse_weight',
    'horse_weight_delta',
    'recent_3_avg_horse_weight',
    'horse_weight_vs_avg',
    'target_horse_weight',
    'weight_vs_prev',
    'weight_vs_recent_avg',
    'is_course_change',
    'course_switch_race_count',
    'course_switch_top3_rate',
    'course_switch_avg_finish',
    'course_switch_same_surface_top3_rate',
    'course_switch_surface_change_top3_rate',
    'course_switch_same_surface_dist_close_top3_rate',
    'course_switch_good_record',
    'course_transition_pair_count',
    'course_transition_pair_top3_rate',
    'course_transition_pair_cond_count',
    'course_transition_pair_cond_top3_rate',
    'course_transition_pair_full_count',
    'course_transition_pair_full_top3_rate',
    'course_switch_to_target_count',
    'course_switch_to_target_top3_rate',
    'course_switch_to_target_cond_count',
    'course_switch_to_target_cond_top3_rate',
    'course_transition_str',
    'course_switch_recent_top3_rate',
    'prev_margin',
    'recent_3_avg_margin',
    'recent_3_margin_min',
    'recent_3_close_count',
    'recent_3_margin_surface_count',
    'recent_3_avg_margin_target_surface',
    'recent_3_margin_min_target_surface',
    'recent_3_close_count_target_surface',
    'prev_margin_target_surface',
    'target_surface_recent_3_count',
    'prev_passing_first_target_surface',
    'prev_passing_last_ratio_target_surface',
    'recent_3_avg_pace_first_target_surface',
    'recent_3_avg_pace_diff_target_surface',
    'recent_3_avg_passing_last_target_surface',
    'shortening_2nd_course_switch_good',
    'shortening_2nd_high_pace_good',
    'shortening_2nd_long_distance',
    'second_start_decent_course_record',
    'promotion_2nd_decent_course_record',
    'shortening_2nd_front_runner',
    'shortening_2nd_dirt',
    'shortening_2nd_course_aptitude',
    'dirt_2nd_decent_course',
    'dirt_2nd_front_runner',
) + tuple(
    f'{prefix}_{condition}{suffix}'
    for condition in TRACK_CONDITIONS
    for prefix, suffix in (
        ('top3_rate_track', ''),
        ('track', '_count'),
        ('top3_rate_track', '_target_surface'),
    )
)


def _passing_positions(value):
    """Parse '3-3-4-7' style passing order into a list of ints."""
    if value is None:
        return []
    return [int(n) for n in re.findall(r'\d+', str(value))]


def _pace_values(value):
    """Parse '30.2-36.9' style pace into (first, second) floats."""
    if value is None:
        return None
    parts = re.findall(r'\d+(?:\.\d+)?', str(value))
    if len(parts) < 2:
        return None
    try:
        return float(parts[0]), float(parts[1])
    except ValueError:
        return None


def _valid_finish(race):
    return race.get('finish_position') is not None


def add_passing_features(features, ctx):
    """Add previous-race running-position features from passing_order."""
    race_history = ctx.race_history

    prev_positions = _passing_positions(
        race_history[0].get('passing_order')
    ) if race_history else []
    if prev_positions:
        features['prev_passing_first'] = prev_positions[0]
        features['prev_passing_last'] = prev_positions[-1]
        features['prev_passing_gain'] = prev_positions[0] - prev_positions[-1]
        prev_field = race_history[0].get('field_size')
        features['prev_passing_last_ratio'] = (
            prev_positions[-1] / prev_field
            if isinstance(prev_field, (int, float)) and prev_field > 0
            else None
        )
    else:
        features['prev_passing_first'] = None
        features['prev_passing_last'] = None
        features['prev_passing_gain'] = None
        features['prev_passing_last_ratio'] = None

    last_corner_positions = []
    for race in race_history[:5]:
        positions = _passing_positions(race.get('passing_order'))
        if positions:
            last_corner_positions.append(positions[-1])
    features['recent_5_avg_passing_last'] = (
        sum(last_corner_positions) / len(last_corner_positions)
        if last_corner_positions else None
    )


def add_pace_features(features, ctx):
    """Add previous-race pace features."""
    race_history = ctx.race_history

    prev_pace = _pace_values(
        race_history[0].get('pace')
    ) if race_history else None
    if prev_pace:
        features['prev_pace_first'] = prev_pace[0]
        features['prev_pace_second'] = prev_pace[1]
        features['prev_pace_total'] = prev_pace[0] + prev_pace[1]
        features['prev_pace_diff'] = prev_pace[0] - prev_pace[1]
    else:
        features['prev_pace_first'] = None
        features['prev_pace_second'] = None
        features['prev_pace_total'] = None
        features['prev_pace_diff'] = None

    pace_pairs = []
    for race in race_history[:3]:
        pair = _pace_values(race.get('pace'))
        if pair:
            pace_pairs.append(pair)
    if pace_pairs:
        features['recent_3_avg_pace_first'] = (
            sum(p[0] for p in pace_pairs) / len(pace_pairs)
        )
        features['recent_3_avg_pace_second'] = (
            sum(p[1] for p in pace_pairs) / len(pace_pairs)
        )
        features['recent_3_avg_pace_diff'] = (
            sum(p[0] - p[1] for p in pace_pairs) / len(pace_pairs)
        )
    else:
        features['recent_3_avg_pace_first'] = None
        features['recent_3_avg_pace_second'] = None
        features['recent_3_avg_pace_diff'] = None

    # High-pace aptitude: record in past races where the first 3f was
    # much faster than the last 3f (pace diff <= threshold).
    high_pace_finishes = []
    for race in race_history[:10]:
        pair = _pace_values(race.get('pace'))
        if pair is None or pair[0] - pair[1] > HIGH_PACE_DIFF_THRESHOLD:
            continue
        finish = race.get('finish_position')
        if finish is not None:
            high_pace_finishes.append(finish)
    features['high_pace_race_count'] = len(high_pace_finishes)
    if high_pace_finishes:
        features['high_pace_top3_rate'] = (
            sum(1 for f in high_pace_finishes if f <= 3)
            / len(high_pace_finishes)
        )
        features['high_pace_avg_finish'] = (
            sum(high_pace_finishes) / len(high_pace_finishes)
        )
    else:
        features['high_pace_top3_rate'] = None
        features['high_pace_avg_finish'] = None


def add_horse_weight_features(features, ctx):
    """Add horse-weight level and change features."""
    race_history = ctx.race_history

    weights = []
    for race in race_history[:5]:
        weight = race.get('horse_weight')
        if isinstance(weight, (int, float)):
            weights.append(weight)

    if weights:
        features['prev_horse_weight'] = weights[0]
        features['horse_weight_delta'] = (
            weights[0] - weights[1] if len(weights) >= 2 else None
        )
        features['recent_3_avg_horse_weight'] = (
            sum(weights[:3]) / len(weights[:3])
        )
        features['horse_weight_vs_avg'] = (
            weights[0] - (sum(weights[1:]) / len(weights[1:]))
            if len(weights) >= 2 else None
        )
    else:
        features['prev_horse_weight'] = None
        features['horse_weight_delta'] = None
        features['recent_3_avg_horse_weight'] = None
        features['horse_weight_vs_avg'] = None

    target_weight = ctx.extra.get('target_horse_weight')
    features['target_horse_weight'] = (
        target_weight if isinstance(target_weight, (int, float)) else None
    )
    if features['target_horse_weight'] is not None and weights:
        features['weight_vs_prev'] = features['target_horse_weight'] - weights[0]
        features['weight_vs_recent_avg'] = (
            features['target_horse_weight']
            - (sum(weights[:3]) / len(weights[:3]))
        )
    else:
        features['weight_vs_prev'] = None
        features['weight_vs_recent_avg'] = None


def add_track_condition_features(features, ctx):
    """Add per-track-condition top-3 rates (overall and target surface)."""
    race_history = ctx.race_history
    target_surface = ctx.target_race_surface

    for condition in TRACK_CONDITIONS:
        matching = [
            race for race in race_history
            if race.get('track_condition') == condition
            and _valid_finish(race)
        ]
        features[f'top3_rate_track_{condition}'] = (
            sum(1 for race in matching if race['finish_position'] <= 3)
            / len(matching)
            if matching else None
        )
        features[f'track_{condition}_count'] = len(matching)

        surface_matching = [
            race for race in matching
            if not target_surface or race.get('surface') == target_surface
        ]
        features[f'top3_rate_track_{condition}_target_surface'] = (
            sum(1 for race in surface_matching if race['finish_position'] <= 3)
            / len(surface_matching)
            if surface_matching else None
        )


def _norm_course(course):
    if not isinstance(course, str):
        return None
    return re.sub(r'[0-9]', '', course) or None


def _condition_label(course, surface, distance):
    surface_short = {'ダート': 'ダ', '芝': '芝', '障害': '障'}.get(surface, '')
    dist = f'{int(distance)}' if isinstance(distance, (int, float)) else ''
    return f'{course or "?"}{surface_short}{dist}'


def add_course_change_features(features, ctx):
    """Course-switch aptitude: record in past races that changed course.

    A past race counts as a "course switch" when its course differs from
    the course of the race immediately before it (chronologically).
    """
    race_history = ctx.race_history
    target_course = ctx.target_race_course

    prev_course = _norm_course(
        race_history[0].get('course')
    ) if race_history else None
    features['is_course_change'] = (
        int(target_course != prev_course)
        if target_course and prev_course
        else None
    )

    # race_history is newest-first; race[i] followed by race[i+1] (older)
    # is a course switch when their courses differ.
    # events: (finish, same_surface, surface_changed, dist_diff,
    #          from_course, to_course, from_surface, from_dist,
    #          to_surface, to_dist)
    events = []
    event_details = []  # "from→to:着順" strings into target course, newest first
    for i in range(len(race_history) - 1):
        newer, older = race_history[i], race_history[i + 1]
        newer_course = _norm_course(newer.get('course'))
        older_course = _norm_course(older.get('course'))
        if newer_course == older_course:
            continue
        finish = newer.get('finish_position')
        if finish is None:
            continue
        same_surface = newer.get('surface') == older.get('surface')
        newer_dist = newer.get('distance')
        older_dist = older.get('distance')
        dist_diff = (
            abs(newer_dist - older_dist)
            if isinstance(newer_dist, (int, float))
            and isinstance(older_dist, (int, float))
            else None
        )
        events.append((
            finish, same_surface, not same_surface, dist_diff,
            older_course, newer_course,
            older.get('surface'), older_dist,
            newer.get('surface'), newer_dist,
        ))
        if (
            len(event_details) < 3
            and older_course
            and newer_course
            and newer_course == target_course
        ):
            event_details.append(
                f'{_condition_label(older_course, older.get("surface"), older_dist)}'
                f'→{_condition_label(newer_course, newer.get("surface"), newer_dist)}'
                f':{finish}着'
            )
        if len(events) >= 10:
            break

    features['course_switch_events_str'] = (
        ' / '.join(event_details) if event_details else None
    )
    prev_surface = race_history[0].get('surface') if race_history else None
    prev_distance = race_history[0].get('distance') if race_history else None
    if features.get('is_course_change') == 1 and prev_course and target_course:
        features['course_transition_current_str'] = (
            f'{_condition_label(prev_course, prev_surface, prev_distance)}'
            f'→{_condition_label(target_course, ctx.target_race_surface, ctx.target_race_distance)}'
        )
    else:
        features['course_transition_current_str'] = None

    features['course_switch_race_count'] = len(events)
    if events:
        finishes = [f for f, *_ in events]
        features['course_switch_top3_rate'] = (
            sum(1 for f in finishes if f <= 3) / len(finishes)
        )
        features['course_switch_avg_finish'] = (
            sum(finishes) / len(finishes)
        )
        same_surface_events = [f for f, s, *_ in events if s]
        features['course_switch_same_surface_top3_rate'] = (
            sum(1 for f in same_surface_events if f <= 3)
            / len(same_surface_events)
            if same_surface_events else None
        )
        surface_change_events = [f for f, _, sc, *_ in events if sc]
        features['course_switch_surface_change_top3_rate'] = (
            sum(1 for f in surface_change_events if f <= 3)
            / len(surface_change_events)
            if surface_change_events else None
        )
        dist_close_events = [
            f for f, s, _, dd, *_ in events
            if s and dd is not None and dd <= 200
        ]
        features['course_switch_same_surface_dist_close_top3_rate'] = (
            sum(1 for f in dist_close_events if f <= 3)
            / len(dist_close_events)
            if dist_close_events else None
        )
        recent = finishes[:3]
        features['course_switch_recent_top3_rate'] = (
            sum(1 for f in recent if f <= 3) / len(recent)
        )
    else:
        features['course_switch_top3_rate'] = None
        features['course_switch_avg_finish'] = None
        features['course_switch_same_surface_top3_rate'] = None
        features['course_switch_surface_change_top3_rate'] = None
        features['course_switch_same_surface_dist_close_top3_rate'] = None
        features['course_switch_recent_top3_rate'] = None

    features['course_switch_good_record'] = (
        int(
            features['course_switch_top3_rate'] is not None
            and features['course_switch_top3_rate'] >= 0.5
            and features['course_switch_race_count'] >= 2
        )
    )

    # Directional transition record at three granularities:
    #   pair        : prev_course -> target_course (venue only)
    #   pair_cond   : + destination surface/dist(+/-200m) match
    #   pair_full   : + origin surface/dist(+/-200m) match too
    # to_target_*  : any switch into the target course (venue only)
    # to_target_cond_*: switches into the target course matching the
    #                 target surface/dist(+/-200m)
    target_surface = ctx.target_race_surface
    target_distance = ctx.target_race_distance

    def dist_close(a, b):
        return (
            isinstance(a, (int, float))
            and isinstance(b, (int, float))
            and abs(a - b) <= 200
        )

    pair_finishes = []
    pair_cond_finishes = []
    pair_full_finishes = []
    to_target_finishes = []
    to_target_cond_finishes = []
    detail_buckets = {0: [], 1: [], 2: []}
    for (
        f, _, _, _, frm, to,
        frm_surface, frm_dist, to_surface, to_dist,
    ) in events:
        to_target = to == target_course
        if to_target:
            to_target_finishes.append(f)
            if (
                to_surface == target_surface
                and dist_close(to_dist, target_distance)
            ):
                to_target_cond_finishes.append(f)
        is_pair = frm == prev_course and to_target
        if not is_pair:
            continue
        pair_finishes.append(f)
        level = 0
        if to_surface == target_surface and dist_close(to_dist, target_distance):
            level = 1
            pair_cond_finishes.append(f)
            if (
                frm_surface == prev_surface
                and dist_close(frm_dist, prev_distance)
            ):
                level = 2
                pair_full_finishes.append(f)
        if len(detail_buckets[level]) < 3:
            detail_buckets[level].append(
                f'{_condition_label(frm, frm_surface, frm_dist)}'
                f'→{_condition_label(to, to_surface, to_dist)}:{f}着'
            )

    features['course_transition_pair_count'] = len(pair_finishes)
    features['course_transition_pair_top3_rate'] = (
        sum(1 for f in pair_finishes if f <= 3) / len(pair_finishes)
        if pair_finishes else None
    )
    features['course_transition_pair_cond_count'] = len(pair_cond_finishes)
    features['course_transition_pair_cond_top3_rate'] = (
        sum(1 for f in pair_cond_finishes if f <= 3) / len(pair_cond_finishes)
        if pair_cond_finishes else None
    )
    features['course_transition_pair_full_count'] = len(pair_full_finishes)
    features['course_transition_pair_full_top3_rate'] = (
        sum(1 for f in pair_full_finishes if f <= 3) / len(pair_full_finishes)
        if pair_full_finishes else None
    )
    features['course_switch_to_target_count'] = len(to_target_finishes)
    features['course_switch_to_target_top3_rate'] = (
        sum(1 for f in to_target_finishes if f <= 3) / len(to_target_finishes)
        if to_target_finishes else None
    )
    features['course_switch_to_target_cond_count'] = len(to_target_cond_finishes)
    features['course_switch_to_target_cond_top3_rate'] = (
        sum(1 for f in to_target_cond_finishes if f <= 3)
        / len(to_target_cond_finishes)
        if to_target_cond_finishes else None
    )
    # Show the finest granularity that has matches.
    for level in (2, 1, 0):
        if detail_buckets[level]:
            features['course_transition_str'] = ' / '.join(detail_buckets[level])
            break
    else:
        features['course_transition_str'] = None


def _race_margin(race):
    try:
        margin = float(race.get('margin'))
    except (TypeError, ValueError):
        return None
    return margin if math.isfinite(margin) else None


def add_margin_features(features, ctx):
    """Finish-margin features: how close recent races were."""
    race_history = ctx.race_history

    prev_margin = _race_margin(race_history[0]) if race_history else None
    features['prev_margin'] = prev_margin

    margins = []
    for race in race_history[:3]:
        margin = _race_margin(race)
        if margin is not None:
            margins.append(margin)
    features['recent_3_avg_margin'] = (
        sum(margins) / len(margins) if margins else None
    )
    features['recent_3_margin_min'] = min(margins) if margins else None
    features['recent_3_close_count'] = (
        sum(1 for margin in margins if margin <= 1.0)
        if margins else None
    )

    # 着差は馬場で意味が異なる(芝は秒差/ダートは馬身表記)ため、
    # 対象馬場の直近3走(馬場一致分)で別途集計する。
    # 馬場替わりで同馬場データがなければNoneとなり、
    # is_course_change / course_switch_surface_change_top3_rate が効く。
    target_surface = ctx.target_race_surface
    surface_history = [
        race for race in race_history
        if target_surface and race.get('surface') == target_surface
    ]
    surface_races_3 = surface_history[:3]
    features['recent_3_margin_surface_count'] = len(surface_races_3)
    surface_margins = []
    for race in surface_races_3:
        margin = _race_margin(race)
        if margin is not None:
            surface_margins.append(margin)
    features['recent_3_avg_margin_target_surface'] = (
        sum(surface_margins) / len(surface_margins)
        if surface_margins else None
    )
    features['recent_3_margin_min_target_surface'] = (
        min(surface_margins) if surface_margins else None
    )
    features['recent_3_close_count_target_surface'] = (
        sum(1 for margin in surface_margins if margin <= 1.0)
        if surface_margins else None
    )
    # 前走が対象馬場なら前走着差もそのまま使える。違えばNone。
    features['prev_margin_target_surface'] = (
        prev_margin
        if race_history
        and target_surface
        and race_history[0].get('surface') == target_surface
        else None
    )


def add_flag_combo_features(features, ctx):
    """Validated interactions between is_shortening_2nd and aptitude.

    Temporal holdout showed the model under-estimates shortening-2nd
    combined with course-switch or high-pace aptitude, and over-estimates
    it at long distances.
    """
    shortening = features.get('is_shortening_2nd') == 1
    course_switch_good = (
        (features.get('course_switch_top3_rate') or 0) >= 0.5
        and (features.get('course_switch_race_count') or 0) >= 2
    )
    high_pace_good = (
        (features.get('high_pace_top3_rate') or 0) >= 0.5
        and (features.get('high_pace_race_count') or 0) >= 2
    )
    distance = ctx.target_race_distance
    features['shortening_2nd_course_switch_good'] = int(
        shortening and course_switch_good
    )
    features['shortening_2nd_high_pace_good'] = int(
        shortening and high_pace_good
    )
    features['shortening_2nd_long_distance'] = int(
        shortening
        and isinstance(distance, (int, float))
        and distance >= 2000
    )

    # "Decent" course record: not necessarily top-3, but no blowouts.
    # Applies the looser standard only when a second-start pattern hit.
    cond_count = features.get('target_condition_experience_count') or 0
    avg_cond = features.get('avg_finish_target_condition')
    solid_cond = features.get('solid_rate_target_condition')
    decent_course = (
        cond_count > 0
        and (
            (isinstance(avg_cond, (int, float)) and avg_cond <= 6.5)
            or (isinstance(solid_cond, (int, float)) and solid_cond >= 0.5)
        )
    )
    any_second_start = any(
        features.get(flag) == 1
        for flag in ('is_promotion_2nd', 'is_dirt_2nd', 'is_shortening_2nd')
    )
    features['second_start_decent_course_record'] = int(
        any_second_start and decent_course
    )
    features['promotion_2nd_decent_course_record'] = int(
        features.get('is_promotion_2nd') == 1 and decent_course
    )

    # Validated second-start combinations (temporal holdout, both
    # periods reproduced): front-running prev race, dirt, course
    # aptitude and decent-condition records each add lift on top of
    # the bare second-start flags.
    prev_passing_first = features.get('prev_passing_first')
    front_runner = (
        isinstance(prev_passing_first, (int, float))
        and prev_passing_first <= 3
    )
    course_aptitude = (
        (features.get('target_course_experience_count') or 0) > 0
        and (features.get('top3_rate_target_course') or 0) >= 0.5
    )
    shortening = features.get('is_shortening_2nd') == 1
    dirt_2nd = features.get('is_dirt_2nd') == 1
    features['shortening_2nd_front_runner'] = int(
        shortening and front_runner
    )
    features['shortening_2nd_dirt'] = int(
        shortening and ctx.target_race_surface == 'ダート'
    )
    features['shortening_2nd_course_aptitude'] = int(
        shortening and course_aptitude
    )
    features['dirt_2nd_decent_course'] = int(dirt_2nd and decent_course)
    features['dirt_2nd_front_runner'] = int(dirt_2nd and front_runner)


def add_surface_pace_passing_features(features, ctx):
    """対象馬場での直近ペース・通過順。

    ペース(ハロンタイム)と通過順は馬場で傾向が異なるため、
    混在の prev_*/recent_3_* とは別に対象馬場一致分のみで集計する。
    馬場替わりで同馬場データがなければNone。
    """
    race_history = ctx.race_history
    target_surface = ctx.target_race_surface
    surface_history = [
        race for race in race_history
        if target_surface and race.get('surface') == target_surface
    ]
    surface_races_3 = surface_history[:3]
    features['target_surface_recent_3_count'] = len(surface_races_3)

    # 対象馬場での直近レースの通過順(脚質)
    surface_positions = _passing_positions(
        surface_history[0].get('passing_order')
    ) if surface_history else []
    if surface_positions:
        features['prev_passing_first_target_surface'] = surface_positions[0]
        prev_field = surface_history[0].get('field_size')
        features['prev_passing_last_ratio_target_surface'] = (
            surface_positions[-1] / prev_field
            if isinstance(prev_field, (int, float)) and prev_field > 0
            else None
        )
    else:
        features['prev_passing_first_target_surface'] = None
        features['prev_passing_last_ratio_target_surface'] = None

    # 対象馬場直近3走のペース・最終コーナー通過順
    pace_diffs = []
    pace_firsts = []
    last_corner_positions = []
    for race in surface_races_3:
        pair = _pace_values(race.get('pace'))
        if pair:
            pace_firsts.append(pair[0])
            pace_diffs.append(pair[0] - pair[1])
        positions = _passing_positions(race.get('passing_order'))
        if positions:
            last_corner_positions.append(positions[-1])
    features['recent_3_avg_pace_first_target_surface'] = (
        sum(pace_firsts) / len(pace_firsts) if pace_firsts else None
    )
    features['recent_3_avg_pace_diff_target_surface'] = (
        sum(pace_diffs) / len(pace_diffs) if pace_diffs else None
    )
    features['recent_3_avg_passing_last_target_surface'] = (
        sum(last_corner_positions) / len(last_corner_positions)
        if last_corner_positions else None
    )


def add_race_detail_features(features, ctx):
    """Add all race-detail feature groups."""
    add_passing_features(features, ctx)
    add_pace_features(features, ctx)
    add_horse_weight_features(features, ctx)
    add_track_condition_features(features, ctx)
    add_course_change_features(features, ctx)
    add_margin_features(features, ctx)
    add_surface_pace_passing_features(features, ctx)
    add_flag_combo_features(features, ctx)
