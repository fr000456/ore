"""Gate/post position features: course-level gate bias and horse gate preference."""

from bisect import bisect_left
from collections import defaultdict
from functools import lru_cache

from .common import (
    gate_position_group,
    get_connection,
    normalized_gate_position,
    parse_date,
    parse_field_size,
    parse_gate,
)

COURSE_GATE_BIAS_PRIOR_STARTERS = 100
HORSE_GATE_PREFERENCE_PRIOR_STARTS = 5
GATE_POSITION_GROUPS = ('inside', 'middle', 'outside')


@lru_cache(maxsize=1)
def get_course_gate_history():
    """Build daily cumulative gate outcomes by course, surface, and distance."""
    conn = get_connection()
    try:
        rows = conn.execute(
            '''
            SELECT race_date, course, surface, distance, race_id, field_size,
                   gate, finish_position
            FROM horse_data_dtl
            WHERE course IS NOT NULL AND surface IS NOT NULL
                  AND distance IS NOT NULL AND gate IS NOT NULL
            '''
        ).fetchall()
    finally:
        conn.close()

    daily = defaultdict(
        lambda: defaultdict(
            lambda: defaultdict(
                lambda: {
                    'starters': 0,
                    'top3': 0,
                    'expected_top3': 0.0,
                    'races': set(),
                }
            )
        )
    )
    for race_date, course, surface, distance, race_id, field_size, gate, finish in rows:
        parsed_date = parse_date(race_date)
        parsed_field_size = parse_field_size(field_size)
        parsed_gate = parse_gate(gate)
        if (
            parsed_date is None
            or parsed_field_size is None
            or parsed_gate is None
        ):
            continue
        group = gate_position_group(parsed_gate, parsed_field_size)
        if group is None:
            continue

        day = parsed_date.strftime('%Y/%m/%d')
        stats = daily[(course, surface, int(distance))][day][group]
        stats['starters'] += 1
        stats['top3'] += int(finish is not None and finish <= 3)
        stats['expected_top3'] += min(3, parsed_field_size) / parsed_field_size
        stats['races'].add(race_id)

    history = {}
    for condition, day_stats in daily.items():
        dates = sorted(day_stats)
        cumulative = {
            group: {
                'starters': [0],
                'top3': [0],
                'expected_top3': [0.0],
                'races': [0],
            }
            for group in range(len(GATE_POSITION_GROUPS))
        }
        for day in dates:
            for group in range(len(GATE_POSITION_GROUPS)):
                stats = day_stats[day].get(group, {})
                values = cumulative[group]
                values['starters'].append(
                    values['starters'][-1] + stats.get('starters', 0)
                )
                values['top3'].append(
                    values['top3'][-1] + stats.get('top3', 0)
                )
                values['expected_top3'].append(
                    values['expected_top3'][-1]
                    + stats.get('expected_top3', 0.0)
                )
                values['races'].append(
                    values['races'][-1] + len(stats.get('races', ()))
                )
        history[condition] = (dates, cumulative)
    return history


def get_course_gate_bias(course, surface, distance, race_date, gate, field_size):
    group = gate_position_group(gate, field_size)
    if group is None or not course or not surface or not distance or not race_date:
        return {
            'target_gate_group': group,
            'course_gate_group_starter_count': 0,
            'course_gate_group_race_count': 0,
            'course_gate_group_top3_rate': None,
            'course_gate_group_expected_rate': None,
            'course_gate_group_advantage': None,
        }

    condition_history = get_course_gate_history().get(
        (course, surface, int(distance))
    )
    if condition_history is None:
        return {
            'target_gate_group': group,
            'course_gate_group_starter_count': 0,
            'course_gate_group_race_count': 0,
            'course_gate_group_top3_rate': None,
            'course_gate_group_expected_rate': None,
            'course_gate_group_advantage': None,
        }

    dates, cumulative = condition_history
    index = bisect_left(dates, race_date)
    values = cumulative[group]
    starters = values['starters'][index]
    top3 = values['top3'][index]
    expected_top3 = values['expected_top3'][index]
    if starters == 0:
        return {
            'target_gate_group': group,
            'course_gate_group_starter_count': 0,
            'course_gate_group_race_count': 0,
            'course_gate_group_top3_rate': None,
            'course_gate_group_expected_rate': None,
            'course_gate_group_advantage': None,
        }

    observed_rate = top3 / starters
    expected_rate = expected_top3 / starters
    shrinkage = starters / (starters + COURSE_GATE_BIAS_PRIOR_STARTERS)
    return {
        'target_gate_group': group,
        'course_gate_group_starter_count': starters,
        'course_gate_group_race_count': values['races'][index],
        'course_gate_group_top3_rate': observed_rate,
        'course_gate_group_expected_rate': expected_rate,
        'course_gate_group_advantage': (
            (observed_rate - expected_rate) * shrinkage
        ),
    }


def get_horse_gate_preference(race_history, gate, field_size):
    group = gate_position_group(gate, field_size)
    valid_history = [
        race for race in race_history
        if race.get('finish_position') is not None
    ]
    overall_rate = (
        sum(race['finish_position'] <= 3 for race in valid_history)
        / len(valid_history)
        if valid_history
        else None
    )
    group_history = [
        race for race in valid_history
        if gate_position_group(race.get('gate'), race.get('field_size')) == group
    ] if group is not None else []
    group_top3 = sum(race['finish_position'] <= 3 for race in group_history)
    group_rate = (
        group_top3 / len(group_history)
        if group_history
        else None
    )
    advantage = None
    if group_history and overall_rate is not None:
        shrunk_rate = (
            group_top3 + HORSE_GATE_PREFERENCE_PRIOR_STARTS * overall_rate
        ) / (
            len(group_history) + HORSE_GATE_PREFERENCE_PRIOR_STARTS
        )
        advantage = shrunk_rate - overall_rate
    return {
        'horse_gate_group_experience_count': len(group_history),
        'horse_gate_group_top3_rate': group_rate,
        'horse_gate_group_advantage': advantage,
    }


def add_gate_features(features, ctx):
    """Add gate/position features (target gate, course gate bias, horse preference)."""
    target_gate = parse_gate(ctx.target_gate)
    target_field_size = parse_field_size(ctx.target_field_size)
    features['target_gate'] = target_gate
    features['target_field_size'] = target_field_size
    features['target_gate_position'] = normalized_gate_position(
        target_gate,
        target_field_size,
    )
    features.update(
        get_course_gate_bias(
            ctx.target_race_course,
            ctx.target_race_surface,
            ctx.target_race_distance,
            ctx.target_gate_date,
            target_gate,
            target_field_size,
        )
    )
    features.update(
        get_horse_gate_preference(
            ctx.race_history,
            target_gate,
            target_field_size,
        )
    )
    add_field_gate_features(features, ctx, target_gate, target_field_size)


def add_field_gate_features(features, ctx, target_gate, target_field_size):
    """Race-level gate composition: how the whole field is distributed.

    field_gates is the list of gate numbers for every starter, passed
    via ctx.extra by the caller (build_dataset / predict endpoint).
    """
    field_gates = ctx.extra.get('field_gates')
    if not field_gates:
        features['field_gate_inside_count'] = None
        features['field_gate_middle_count'] = None
        features['field_gate_outside_count'] = None
        features['field_gate_same_group_count'] = None
        features['field_gate_same_gate_count'] = None
        return

    parsed_gates = [
        g for g in (parse_gate(v) for v in field_gates) if g is not None
    ]
    effective_field_size = target_field_size or len(parsed_gates)
    group_counts = [0, 0, 0]
    for gate in parsed_gates:
        group = gate_position_group(gate, effective_field_size)
        if group is not None:
            group_counts[group] += 1
    features['field_gate_inside_count'] = group_counts[0]
    features['field_gate_middle_count'] = group_counts[1]
    features['field_gate_outside_count'] = group_counts[2]

    target_group = gate_position_group(target_gate, effective_field_size)
    features['field_gate_same_group_count'] = (
        group_counts[target_group] if target_group is not None else None
    )
    features['field_gate_same_gate_count'] = (
        sum(1 for gate in parsed_gates if gate == target_gate)
        if target_gate is not None else None
    )
