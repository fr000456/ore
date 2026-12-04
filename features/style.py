"""Running-style features: condition-level style bias and horse style stats.

Two layers, mirroring the gate-bias design in gates.py:

1. Condition x style bias: for every past race in horse_data_dtl, classify
   each starter's running style from passing_order (front / middle / closer)
   and accumulate daily top-3 rates by (course, surface, distance, style).
   This captures patterns like "Tokyo turf 1600 favors front runners".

2. Horse style stats: the horse's own dominant style over recent
   target-surface races, plus its record when running each style.
"""

import re
from bisect import bisect_left
from collections import defaultdict
from functools import lru_cache

from .common import get_connection, parse_date, parse_field_size

STYLE_GROUPS = ('front', 'middle', 'closer')
STYLE_BIAS_PRIOR_STARTERS = 100
FRONT_POSITION_THRESHOLD = 3
CLOSER_LAST_RATIO_THRESHOLD = 0.75


def _passing_positions(value):
    if value is None:
        return []
    return [int(n) for n in re.findall(r'\d+', str(value))]


def classify_running_style(passing_order, field_size):
    """Classify a race's running style from passing_order.

    Returns 'front' / 'middle' / 'closer' or None when data is missing.
    Consistent with field_compare.py thresholds.
    """
    positions = _passing_positions(passing_order)
    if not positions:
        return None
    if positions[0] <= FRONT_POSITION_THRESHOLD:
        return 'front'
    parsed_field = parse_field_size(field_size)
    if (
        parsed_field
        and positions[-1] / parsed_field >= CLOSER_LAST_RATIO_THRESHOLD
    ):
        return 'closer'
    return 'middle'


@lru_cache(maxsize=1)
def get_condition_style_history():
    """Daily cumulative style outcomes by (course, surface, distance)."""
    conn = get_connection()
    try:
        rows = conn.execute(
            '''
            SELECT race_date, course, surface, distance, race_id, field_size,
                   passing_order, finish_position
            FROM horse_data_dtl
            WHERE course IS NOT NULL AND surface IS NOT NULL
                  AND distance IS NOT NULL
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
    # daily[(course,surface,dist)][day] is a single dict with per-style keys
    for race_date, course, surface, distance, race_id, field_size, passing, finish in rows:
        parsed_date = parse_date(race_date)
        parsed_field = parse_field_size(field_size)
        style = classify_running_style(passing, field_size)
        if parsed_date is None or parsed_field is None or style is None:
            continue
        day = parsed_date.strftime('%Y/%m/%d')
        stats = daily[(course, surface, int(distance))][day][style]
        stats['starters'] += 1
        stats['top3'] += int(finish is not None and finish <= 3)
        stats['expected_top3'] += min(3, parsed_field) / parsed_field
        stats['races'].add(race_id)

    history = {}
    for condition, day_stats in daily.items():
        dates = sorted(day_stats)
        cumulative = {
            style: {
                'starters': [0],
                'top3': [0],
                'expected_top3': [0.0],
                'races': [0],
            }
            for style in STYLE_GROUPS
        }
        for day in dates:
            for style in STYLE_GROUPS:
                stats = day_stats[day].get(style, {})
                values = cumulative[style]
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


def get_condition_style_bias(course, surface, distance, race_date, style):
    """Shrunk top-3 advantage of a running style at a condition."""
    empty = {
        'style_starter_count': 0,
        'style_race_count': 0,
        'style_top3_rate': None,
        'style_expected_rate': None,
        'style_advantage': None,
    }
    if (
        style not in STYLE_GROUPS
        or not course or not surface or not distance or not race_date
    ):
        return empty
    condition_history = get_condition_style_history().get(
        (course, surface, int(distance))
    )
    if condition_history is None:
        return empty
    dates, cumulative = condition_history
    index = bisect_left(dates, race_date)
    values = cumulative[style]
    starters = values['starters'][index]
    top3 = values['top3'][index]
    expected_top3 = values['expected_top3'][index]
    if starters == 0:
        return empty
    observed_rate = top3 / starters
    expected_rate = expected_top3 / starters
    shrinkage = starters / (starters + STYLE_BIAS_PRIOR_STARTERS)
    return {
        'style_starter_count': starters,
        'style_race_count': values['races'][index],
        'style_top3_rate': observed_rate,
        'style_expected_rate': expected_rate,
        'style_advantage': (observed_rate - expected_rate) * shrinkage,
    }


def _horse_style_counts(race_history, target_surface, limit=8):
    """Count running styles over recent target-surface races."""
    counts = {'front': 0, 'middle': 0, 'closer': 0}
    used = 0
    for race in race_history:
        if target_surface and race.get('surface') != target_surface:
            continue
        style = classify_running_style(
            race.get('passing_order'), race.get('field_size')
        )
        if style is None:
            continue
        counts[style] += 1
        used += 1
        if used >= limit:
            break
    return counts, used


def add_style_features(features, ctx):
    """Add horse style stats and condition-level style bias."""
    race_history = ctx.race_history
    target_surface = ctx.target_race_surface

    counts, used = _horse_style_counts(race_history, target_surface)
    features['style_sample_count'] = used
    if used:
        features['style_front_rate'] = counts['front'] / used
        features['style_closer_rate'] = counts['closer'] / used
        # 主脚質: 逃げ・差しの多い方。拮抗時はmiddle扱いにしないで優先度順。
        if counts['front'] >= counts['closer'] and counts['front'] > 0:
            dominant = 'front'
        elif counts['closer'] > 0:
            dominant = 'closer'
        else:
            dominant = 'middle'
        features['style_dominant_group'] = STYLE_GROUPS.index(dominant)
    else:
        features['style_front_rate'] = None
        features['style_closer_rate'] = None
        features['style_dominant_group'] = None

    # 対象馬場での脚質別成績(その脚質で走ったレースのみ)
    for style in ('front', 'closer'):
        finishes = []
        for race in race_history:
            if target_surface and race.get('surface') != target_surface:
                continue
            if classify_running_style(
                race.get('passing_order'), race.get('field_size')
            ) != style:
                continue
            finish = race.get('finish_position')
            if finish is not None:
                finishes.append(finish)
            if len(finishes) >= 10:
                break
        key_rate = f'{style}_top3_rate_target_surface'
        key_count = f'{style}_count_target_surface'
        features[key_count] = len(finishes)
        features[key_rate] = (
            sum(1 for f in finishes if f <= 3) / len(finishes)
            if finishes else None
        )

    # 条件×脚質バイアス: 3グループ分のadvantageと、馬の主脚質のadvantage
    for style in STYLE_GROUPS:
        bias = get_condition_style_bias(
            ctx.target_race_course,
            target_surface,
            ctx.target_race_distance,
            ctx.target_gate_date,
            style,
        )
        features[f'condition_style_{style}_advantage'] = bias['style_advantage']
        features[f'condition_style_{style}_starter_count'] = (
            bias['style_starter_count']
        )
    dominant_idx = features.get('style_dominant_group')
    if isinstance(dominant_idx, int) and 0 <= dominant_idx < len(STYLE_GROUPS):
        features['dominant_style_condition_advantage'] = (
            features[
                f'condition_style_{STYLE_GROUPS[dominant_idx]}_advantage'
            ]
        )
    else:
        features['dominant_style_condition_advantage'] = None
