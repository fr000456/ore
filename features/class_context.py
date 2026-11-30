"""Race-class context features: class transitions and class-level aptitude."""

from .common import parse_race_class


def is_unwon_maiden_class_challenge(race_history, target_race_class):
    """Identify a first one-win-class start after maiden starts without a win."""
    if parse_race_class(target_race_class) != 2:
        return False

    maiden_starts = [
        race for race in race_history
        if parse_race_class(race.get('race_class')) == 1
    ]
    if not maiden_starts:
        return False

    has_maiden_win = any(race.get('finish_position') == 1 for race in maiden_starts)
    has_one_win_class_start = any(
        parse_race_class(race.get('race_class')) == 2
        for race in race_history
    )
    return not has_maiden_win and not has_one_win_class_start


def add_class_context_features(features, ctx):
    """Add race-class transition and target-class experience features."""
    race_history = ctx.race_history
    target_class = parse_race_class(ctx.target_race_class)
    previous_class = (
        parse_race_class(race_history[0].get('race_class'))
        if race_history else None
    )
    features['target_race_class'] = target_class
    features['prev_race_class'] = previous_class
    features['race_class_change'] = (
        target_class - previous_class
        if target_class is not None and previous_class is not None
        else None
    )
    features['is_class_up'] = (
        int(target_class > previous_class)
        if target_class is not None and previous_class is not None
        else None
    )
    features['is_class_down'] = (
        int(target_class < previous_class)
        if target_class is not None and previous_class is not None
        else None
    )
    features['is_unwon_maiden_class_challenge'] = int(
        is_unwon_maiden_class_challenge(race_history, target_class)
    )
    target_class_races = [
        race for race in race_history
        if target_class is not None
        and parse_race_class(race.get('race_class')) == target_class
        and race.get('finish_position') is not None
    ]
    features['target_class_experience_count'] = len(target_class_races)
    features['top3_rate_target_class'] = (
        sum(
            1 for race in target_class_races
            if race['finish_position'] <= 3
        ) / len(target_class_races)
        if target_class_races else None
    )
