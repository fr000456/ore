"""Race-detail features: running position, pace, horse weight, track condition."""

import re

from .common import parse_date

POSITION_BUCKETS = [1000, 1200, 1400, 1600, 1800, 2000, 2200, 2400, 2600, 3000]
TRACK_CONDITIONS = ('良', '稍', '重', '不')

RACE_DETAIL_FEATURE_NAMES = (
    'prev_passing_first',
    'prev_passing_last',
    'prev_passing_gain',
    'prev_passing_last_ratio',
    'recent_5_avg_passing_last',
    'prev_pace_first',
    'prev_pace_second',
    'prev_pace_total',
    'recent_3_avg_pace_first',
    'recent_3_avg_pace_second',
    'prev_horse_weight',
    'horse_weight_delta',
    'recent_3_avg_horse_weight',
    'horse_weight_vs_avg',
    'target_horse_weight',
    'weight_vs_prev',
    'weight_vs_recent_avg',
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
    else:
        features['prev_pace_first'] = None
        features['prev_pace_second'] = None
        features['prev_pace_total'] = None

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
    else:
        features['recent_3_avg_pace_first'] = None
        features['recent_3_avg_pace_second'] = None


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


def add_race_detail_features(features, ctx):
    """Add all race-detail feature groups."""
    add_passing_features(features, ctx)
    add_pace_features(features, ctx)
    add_horse_weight_features(features, ctx)
    add_track_condition_features(features, ctx)
