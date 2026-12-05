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

    # 近走のクラス構成: 「同じクラスでの直近成績」と「近走が下級クラス中心か」を分離する。
    # recent_N_avg_finish等はクラスを問わず混在するため、昇級馬の下級クラスでの
    # 好走が「近走好調」として過大評価される問題への対応。
    if target_class is not None:
        # 直近3走(全体)のうち対象クラスだった数
        last3 = ctx.race_history[:3]
        features['recent_3_same_class_count'] = sum(
            1 for race in last3
            if parse_race_class(race.get('race_class')) == target_class
        )
        # 直近3走の(対象クラス - 実施クラス)平均。正=近走は下級中心、負=上級での実績
        class_diffs = []
        for race in last3:
            rc = parse_race_class(race.get('race_class'))
            if rc is not None:
                class_diffs.append(target_class - rc)
        features['recent_3_avg_class_diff'] = (
            sum(class_diffs) / len(class_diffs) if class_diffs else None
        )
        # 直近の同クラス戦(最大3走)の成績
        recent_same = [
            race for race in race_history
            if parse_race_class(race.get('race_class')) == target_class
            and race.get('finish_position') is not None
        ][:3]
        features['recent_3_avg_finish_target_class'] = (
            sum(r['finish_position'] for r in recent_same) / len(recent_same)
            if recent_same else None
        )
        features['recent_3_top3_rate_target_class'] = (
            sum(1 for r in recent_same if r['finish_position'] <= 3)
            / len(recent_same)
            if recent_same else None
        )
    else:
        features['recent_3_same_class_count'] = None
        features['recent_3_avg_class_diff'] = None
        features['recent_3_avg_finish_target_class'] = None
        features['recent_3_top3_rate_target_class'] = None

    # OP以上での前走クラス×前走着順特徴量
    # OP戦（target_class >= 4 or 9）でのみ計算
    if target_class is not None and target_class >= 4:
        if race_history and race_history[0].get('finish_position') is not None:
            prev_finish = race_history[0].get('finish_position')
            prev_class = previous_class
            # 前走クラス×前走着順の組み合わせ特徴量
            # 例：前走G2(8)で10着、前走条件戦(3)で1着
            if prev_class is not None and prev_finish is not None:
                # 着順をカテゴリ化（1-3, 4-8, 9+）
                if prev_finish <= 3:
                    finish_cat = 'top3'
                elif prev_finish <= 8:
                    finish_cat = 'mid'
                else:
                    finish_cat = 'poor'
                # 前走クラスをカテゴリ化（条件戦以下 vs OP以上）
                if prev_class <= 3:
                    class_cat = 0  # cond_or_below
                else:
                    class_cat = 1  # open_or_above
                # 着順カテゴリを数値化
                finish_map = {'top3': 0, 'mid': 1, 'poor': 2}
                features['prev_class_finish_combo'] = class_cat * 3 + finish_map[finish_cat]
            else:
                features['prev_class_finish_combo'] = None
        else:
            features['prev_class_finish_combo'] = None
    else:
        features['prev_class_finish_combo'] = None
