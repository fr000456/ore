"""Aptitude features: distance, course, surface, class and change-of-condition."""

from .recent_form import JRA_COURSES

DISTANCE_BUCKETS = [1000, 1200, 1400, 1600, 1800, 2000, 2200, 2400, 2600, 3000]


def add_distance_features(features, ctx):
    """Add target-distance experience and per-distance top-3 rates."""
    race_history = ctx.race_history
    target_race_distance = ctx.target_race_distance

    dist_races = [
        race for race in race_history
        if target_race_distance
        and race.get('distance') == target_race_distance
        and race.get('finish_position') is not None
    ]
    features['top3_rate_target_distance'] = (
        sum(1 for race in dist_races if race['finish_position'] <= 3)
        / len(dist_races)
        if dist_races else 0
    )
    distance_surface_races = [
        race for race in race_history
        if target_race_distance
        and ctx.target_race_surface
        and race.get('distance') == target_race_distance
        and race.get('surface') == ctx.target_race_surface
        and race.get('finish_position') is not None
    ]
    features['target_distance_surface_experience_count'] = len(
        distance_surface_races
    )
    features['top3_rate_target_distance_surface'] = (
        sum(
            1 for race in distance_surface_races
            if race['finish_position'] <= 3
        ) / len(distance_surface_races)
        if distance_surface_races else None
    )
    features['avg_finish_target_distance_surface'] = (
        sum(race['finish_position'] for race in distance_surface_races)
        / len(distance_surface_races)
        if distance_surface_races else None
    )
    features['solid_rate_target_distance_surface'] = (
        sum(
            1 for race in distance_surface_races
            if race['finish_position'] <= 6
        ) / len(distance_surface_races)
        if distance_surface_races else None
    )

    # 「この距離で勝てるか」: top3率だけでは連対止まりと勝ち鞍を区別できない
    features['win_count_target_distance_surface'] = sum(
        1 for race in distance_surface_races
        if race['finish_position'] == 1
    )
    features['win_rate_target_distance_surface'] = (
        features['win_count_target_distance_surface'] / len(distance_surface_races)
        if distance_surface_races else None
    )
    features['best_finish_target_distance_surface'] = (
        min(race['finish_position'] for race in distance_surface_races)
        if distance_surface_races else None
    )
    # 経験あり未勝利: この距離・馬場で走ったことがあるのに勝ち鞍がない。
    # 初経験(None)と区別するため経験なしはNone。
    features['unwon_despite_target_distance_surface_experience'] = (
        int(
            len(distance_surface_races) > 0
            and features['win_count_target_distance_surface'] == 0
        )
        if distance_surface_races
        else None
    )
    features['win_count_target_distance'] = sum(
        1 for race in dist_races if race['finish_position'] == 1
    )
    features['win_rate_target_distance'] = (
        features['win_count_target_distance'] / len(dist_races)
        if dist_races else None
    )

    # === 距離実績の詳細化（各距離での3着内率） ===
    for dist in DISTANCE_BUCKETS:
        dist_races_detail = [
            race for race in race_history
            if race.get('distance') == dist
            and race.get('finish_position') is not None
        ]
        features[f'top3_rate_{dist}m'] = (
            sum(1 for race in dist_races_detail if race['finish_position'] <= 3)
            / len(dist_races_detail)
            if dist_races_detail else None
        )


def add_course_features(features, ctx):
    """Add target-course top-3 rate and per-course rates."""
    race_history = ctx.race_history
    target_race_course = ctx.target_race_course

    if target_race_course:
        # 今回のコースでの3着以内率
        course_races = [r for r in race_history if target_race_course in r.get('course', '')]
        if course_races:
            valid_finish = [r for r in course_races if r.get('finish_position') is not None]
            if valid_finish:
                features['top3_rate_target_course'] = sum(1 for r in valid_finish if r['finish_position'] <= 3) / len(valid_finish)
                features['avg_finish_target_course'] = (
                    sum(r['finish_position'] for r in valid_finish)
                    / len(valid_finish)
                )
                features['solid_rate_target_course'] = (
                    sum(1 for r in valid_finish if r['finish_position'] <= 6)
                    / len(valid_finish)
                )
            else:
                features['top3_rate_target_course'] = 0
                features['avg_finish_target_course'] = None
                features['solid_rate_target_course'] = None
        else:
            features['top3_rate_target_course'] = 0
            features['avg_finish_target_course'] = None
            features['solid_rate_target_course'] = None
    else:
        features['top3_rate_target_course'] = 0
        features['avg_finish_target_course'] = None
        features['solid_rate_target_course'] = None

    # 「この競馬場で勝てるか」: 距離と同じく勝ち鞍の有無を区別する
    course_valid = []
    if target_race_course:
        course_valid = [
            r for r in race_history
            if target_race_course in (r.get('course') or '')
            and r.get('finish_position') is not None
        ]
    features['win_count_target_course'] = sum(
        1 for r in course_valid if r['finish_position'] == 1
    )
    features['win_rate_target_course'] = (
        features['win_count_target_course'] / len(course_valid)
        if course_valid else None
    )
    features['best_finish_target_course'] = (
        min(r['finish_position'] for r in course_valid)
        if course_valid else None
    )
    # 経験あり未勝利: この競馬場で走ったことがあるのに勝ち鞍がない
    features['unwon_despite_target_course_experience'] = (
        int(len(course_valid) > 0 and features['win_count_target_course'] == 0)
        if course_valid
        else None
    )

    # === 競馬場実績の詳細化（各競馬場での3着内率） ===
    for course in JRA_COURSES:
        course_races_detail = [
            race for race in race_history
            if course in race.get('course', '')
            and race.get('finish_position') is not None
        ]
        features[f'top3_rate_{course}'] = (
            sum(1 for race in course_races_detail if race['finish_position'] <= 3)
            / len(course_races_detail)
            if course_races_detail else None
        )


def add_surface_features(features, ctx):
    """Add target-surface aptitude and combined condition experience."""
    race_history = ctx.race_history
    target_race_surface = ctx.target_race_surface
    target_race_course = ctx.target_race_course
    target_race_distance = ctx.target_race_distance

    surface_races = [
        race for race in race_history
        if target_race_surface
        and race.get('surface') == target_race_surface
        and race.get('finish_position') is not None
    ]
    features['top3_rate_target_surface'] = (
        sum(1 for race in surface_races if race['finish_position'] <= 3)
        / len(surface_races)
        if surface_races else 0
    )

    target_course_races = [
        race for race in race_history
        if target_race_course
        and target_race_course in (race.get('course') or '')
        and race.get('finish_position') is not None
    ]
    target_condition_races = [
        race for race in race_history
        if target_race_course
        and target_race_surface
        and target_race_distance
        and target_race_course in (race.get('course') or '')
        and race.get('surface') == target_race_surface
        and race.get('distance') == target_race_distance
        and race.get('finish_position') is not None
    ]
    features['target_course_experience_count'] = len(target_course_races)
    features['target_surface_experience_count'] = len(surface_races)
    features['target_condition_experience_count'] = len(target_condition_races)
    features['top3_rate_target_condition'] = (
        sum(
            1 for race in target_condition_races
            if race['finish_position'] <= 3
        ) / len(target_condition_races)
        if target_condition_races else None
    )
    features['avg_finish_target_condition'] = (
        sum(race['finish_position'] for race in target_condition_races)
        / len(target_condition_races)
        if target_condition_races else None
    )
    features['solid_rate_target_condition'] = (
        sum(
            1 for race in target_condition_races
            if race['finish_position'] <= 6
        ) / len(target_condition_races)
        if target_condition_races else None
    )


def add_prev_condition_flags(features, ctx):
    """Add last-race distance/course and their one-hot flags."""
    race_history = ctx.race_history

    # 前走の距離
    if len(race_history) >= 1:
        prev_distance = race_history[0].get('distance')
        features['prev_distance'] = prev_distance

        # 前走の距離フラグ
        for dist in DISTANCE_BUCKETS:
            features[f'prev_distance_is_{dist}m'] = (
                1 if prev_distance == dist else 0
                if prev_distance is not None else None
            )
    else:
        features['prev_distance'] = None
        for dist in DISTANCE_BUCKETS:
            features[f'prev_distance_is_{dist}m'] = None

    # 前走の競馬場
    if len(race_history) >= 1:
        prev_course = race_history[0].get('course')
        features['prev_course'] = prev_course

        # 前走の競馬場フラグ
        for course in JRA_COURSES:
            features[f'prev_course_is_{course}'] = (
                1 if course in (prev_course or '') else 0
                if prev_course is not None else None
            )
    else:
        features['prev_course'] = None
        for course in JRA_COURSES:
            features[f'prev_course_is_{course}'] = None


def add_target_condition_flags(features, ctx):
    """Target race condition identity: course/surface/distance.

    The model otherwise only sees horse-vs-condition aggregates and cannot
    learn condition-specific patterns (e.g. course-level base rates).
    """
    target_course = ctx.target_race_course
    target_surface = ctx.target_race_surface
    target_distance = ctx.target_race_distance

    features['target_distance'] = (
        target_distance
        if isinstance(target_distance, (int, float)) else None
    )

    for course in JRA_COURSES:
        if not target_course:
            features[f'target_course_is_{course}'] = None
        else:
            features[f'target_course_is_{course}'] = int(course in target_course)

    features['target_surface_is_turf'] = (
        1 if target_surface == '芝' else 0 if target_surface else None
    )
    features['target_surface_is_dirt'] = (
        1 if target_surface == 'ダート' else 0 if target_surface else None
    )


def add_distance_change_features(features, ctx):
    """Add distance shortening/expansion and target-distance experience."""
    race_history = ctx.race_history
    target_race_distance = ctx.target_race_distance
    target_race_surface = ctx.target_race_surface

    if target_race_distance and len(race_history) >= 1:
        prev_distance = race_history[0].get('distance')
        if prev_distance:
            features['prev_distance_diff'] = target_race_distance - prev_distance
            features['is_distance_shortening'] = 1 if target_race_distance < prev_distance else 0
            features['is_distance_expanding'] = 1 if target_race_distance > prev_distance else 0
        else:
            features['prev_distance_diff'] = None
            features['is_distance_shortening'] = 0
            features['is_distance_expanding'] = 0

        # 今回の距離経験回数
        same_distance_count = sum(1 for r in race_history if r.get('distance') == target_race_distance)
        features['target_distance_experience_count'] = same_distance_count
        features['is_first_time_distance'] = 1 if same_distance_count == 0 else 0
    else:
        features['prev_distance_diff'] = None
        features['is_distance_shortening'] = 0
        features['is_distance_expanding'] = 0
        features['target_distance_experience_count'] = 0
        features['is_first_time_distance'] = int(bool(target_race_distance))


def add_course_change_score(features, ctx):
    """Add target-course top-3 rate when switching courses."""
    race_history = ctx.race_history
    target_race_course = ctx.target_race_course

    if target_race_course and len(race_history) >= 1:
        prev_course = race_history[0].get('course')
        # 前走と今回でコースが異なる場合
        if prev_course and target_race_course not in prev_course:
            # 今回のコースでの成績を計算
            course_races = [r for r in race_history if target_race_course in r.get('course', '')]
            if course_races:
                valid_finish = [r for r in course_races if r.get('finish_position') is not None]
                if valid_finish:
                    features['prev_course_change_score'] = sum(1 for r in valid_finish if r['finish_position'] <= 3) / len(valid_finish)
                else:
                    features['prev_course_change_score'] = 0
            else:
                features['prev_course_change_score'] = 0
        else:
            features['prev_course_change_score'] = 0
    else:
        features['prev_course_change_score'] = 0
