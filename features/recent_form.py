"""Recent-form features: recent windows, surface splits, layoff intervals."""

import math

from .common import days_between, parse_date, parse_race_class

RECENT_PERFORMANCE_MARGIN_WEIGHT = 0.24
RECENT_PERFORMANCE_CLASS_WEIGHT = 0.86

JRA_COURSES = ['東京', '中京', '新潟', '中山', '福島', '函館', '札幌', '阪神', '京都', '小倉']


def add_recent_form_features(features, ctx):
    """Add recent performance, surface-split, overall and interval features."""
    race_history = ctx.race_history
    target_race_surface = ctx.target_race_surface
    target_race_date = ctx.target_race_date
    target_class = parse_race_class(ctx.target_race_class)

    # Recent form uses only matching-surface results within each recent-race window.
    recent_windows = {
        3: race_history[:3],
        5: race_history[:5],
    }
    recent_surface_races = [
        race for race in race_history
        if target_race_surface
        and race.get('surface') == target_race_surface
    ][:6]
    assessable_surface_races = []
    for race in recent_surface_races:
        finish = race.get('finish_position')
        try:
            margin = float(race.get('margin'))
        except (TypeError, ValueError):
            continue
        if finish is not None and math.isfinite(margin):
            assessable_surface_races.append((finish, margin))

    good_surface_race_count = sum(
        1 for finish, margin in assessable_surface_races
        if finish <= 5 and margin < 1.0
    )
    features['target_surface_recent_6_race_count'] = len(recent_surface_races)
    features['target_surface_recent_6_assessable_count'] = len(
        assessable_surface_races
    )
    features['target_surface_recent_6_good_count'] = good_surface_race_count
    features['target_surface_recent_6_good_rate'] = (
        good_surface_race_count / len(assessable_surface_races)
        if assessable_surface_races else None
    )
    features['target_surface_recent_6_has_good'] = (
        int(good_surface_race_count > 0)
        if recent_surface_races else None
    )

    for window_size, window_races in recent_windows.items():
        matching_races = [
            race for race in window_races
            if not target_race_surface or race.get('surface') == target_race_surface
        ]
        valid_finish = [
            race for race in matching_races
            if race.get('finish_position') is not None
        ]
        avg_key = f'recent_{window_size}_avg_finish'
        top3_key = f'recent_{window_size}_top3_rate'
        features[avg_key] = (
            sum(race['finish_position'] for race in valid_finish) / len(valid_finish)
            if valid_finish else None
        )
        features[top3_key] = (
            sum(1 for race in valid_finish if race['finish_position'] <= 3) / len(valid_finish)
            if valid_finish else None
        )

    target_surface_history = [
        race for race in race_history
        if not target_race_surface or race.get('surface') == target_race_surface
    ]
    for window_size in (1, 3, 5):
        recent_surface_races = target_surface_history[:window_size]
        valid_finish_races = [
            race for race in recent_surface_races
            if isinstance(race.get('finish_position'), (int, float))
        ]
        finishes = [race['finish_position'] for race in valid_finish_races]

        # 安定性: 平均化で潰れる「大敗の有無」を別途保持する
        features[f'recent_{window_size}_worst_finish_target_surface'] = (
            max(finishes) if finishes else None
        )
        features[f'recent_{window_size}_big_loss_count_target_surface'] = (
            sum(1 for f in finishes if f >= 9) if finishes else None
        )

        # 着順のばらつき（ムラ）: 平均・最悪値だけでは捉えきれない分散
        if window_size >= 3 and len(finishes) >= 2:
            mean_finish = sum(finishes) / len(finishes)
            features[f'recent_{window_size}_finish_std_target_surface'] = (
                math.sqrt(
                    sum((f - mean_finish) ** 2 for f in finishes)
                    / len(finishes)
                )
            )
        else:
            features[f'recent_{window_size}_finish_std_target_surface'] = None

        if window_size != 3:
            continue

        # 後処理(apply_recent_performance_balance)専用の複合スコア。
        # avg/margin/class_delta の個別特徴量はモデル未使用のため保持しない。
        avg_finish = sum(finishes) / len(finishes) if finishes else None
        valid_margins = []
        valid_class_deltas = []
        for race in valid_finish_races:
            try:
                margin = float(race.get('margin'))
            except (TypeError, ValueError):
                continue
            if math.isfinite(margin):
                valid_margins.append(margin)

            race_class = parse_race_class(race.get('race_class'))
            if target_class is not None and race_class is not None:
                valid_class_deltas.append(target_class - race_class)

        average_margin = (
            sum(valid_margins) / len(valid_margins)
            if valid_margins else None
        )
        average_class_delta = (
            sum(valid_class_deltas) / len(valid_class_deltas)
            if valid_class_deltas else None
        )
        features['recent_3_class_margin_finish'] = (
            avg_finish
            + RECENT_PERFORMANCE_MARGIN_WEIGHT * (average_margin or 0.0)
            + RECENT_PERFORMANCE_CLASS_WEIGHT * (average_class_delta or 0.0)
            if avg_finish is not None
            else None
        )

    # === 芝・ダート別の着順統計 ===

    # 全体の着順（芝）
    turf_races = [r for r in race_history if r.get('surface') == '芝']
    if turf_races:
        valid_finish = [r for r in turf_races if r.get('finish_position') is not None]
        if valid_finish:
            features['overall_avg_finish_turf'] = sum(r['finish_position'] for r in valid_finish) / len(valid_finish)
            features['overall_top3_rate_turf'] = sum(1 for r in valid_finish if r['finish_position'] <= 3) / len(valid_finish)
        else:
            features['overall_avg_finish_turf'] = None
            features['overall_top3_rate_turf'] = 0
    else:
        features['overall_avg_finish_turf'] = None
        features['overall_top3_rate_turf'] = 0

    # 全体の着順（ダート）
    dirt_races = [r for r in race_history if r.get('surface') == 'ダート']
    if dirt_races:
        valid_finish = [r for r in dirt_races if r.get('finish_position') is not None]
        if valid_finish:
            features['overall_avg_finish_dirt'] = sum(r['finish_position'] for r in valid_finish) / len(valid_finish)
            features['overall_top3_rate_dirt'] = sum(1 for r in valid_finish if r['finish_position'] <= 3) / len(valid_finish)
        else:
            features['overall_avg_finish_dirt'] = None
            features['overall_top3_rate_dirt'] = 0
    else:
        features['overall_avg_finish_dirt'] = None
        features['overall_top3_rate_dirt'] = 0

    # 対象馬場での通算安定性: 芝の大敗がダート戦の評価を下げないように
    # 馬場別のworst/big_lossを保持する(2023103931型の誤判定対策)
    target_surface_valid = [
        race for race in race_history
        if target_race_surface
        and race.get('surface') == target_race_surface
        and race.get('finish_position') is not None
    ]
    if target_surface_valid:
        features['overall_worst_finish_target_surface'] = max(
            race['finish_position'] for race in target_surface_valid
        )
        features['overall_big_loss_rate_target_surface'] = (
            sum(
                1 for race in target_surface_valid
                if race['finish_position'] >= 9
            ) / len(target_surface_valid)
        )
    else:
        features['overall_worst_finish_target_surface'] = None
        features['overall_big_loss_rate_target_surface'] = None

    for surface, suffix in (('芝', 'turf'), ('ダート', 'dirt')):
        for window_size, window_races in recent_windows.items():
            avg_key = f'recent_{window_size}_avg_finish_{suffix}'
            top3_key = f'recent_{window_size}_top3_rate_{suffix}'
            if target_race_surface and surface != target_race_surface:
                features[avg_key] = None
                features[top3_key] = None
                continue

            surface_races = [
                race for race in window_races
                if race.get('surface') == surface
            ]
            valid_finish = [
                race for race in surface_races
                if race.get('finish_position') is not None
            ]
            features[avg_key] = (
                sum(race['finish_position'] for race in valid_finish) / len(valid_finish)
                if valid_finish else None
            )
            features[top3_key] = (
                sum(1 for race in valid_finish if race['finish_position'] <= 3) / len(valid_finish)
                if valid_finish else None
            )

    # 全体の3着以内率
    valid_finish = [r for r in race_history if r.get('finish_position') is not None]
    if valid_finish:
        features['overall_top3_rate'] = sum(1 for r in valid_finish if r['finish_position'] <= 3) / len(valid_finish)
        features['overall_avg_finish'] = sum(r['finish_position'] for r in valid_finish) / len(valid_finish)
        # 通算勝利数: フィールド内比較・勝ち鞍評価の基礎情報
        features['overall_win_count'] = sum(
            1 for r in valid_finish if r['finish_position'] == 1
        )
        features['overall_win_rate'] = (
            features['overall_win_count'] / len(valid_finish)
        )
        # 通算の安定性: 直近だけでなくキャリア全体の大敗・最悪着順
        features['overall_worst_finish'] = max(
            r['finish_position'] for r in valid_finish
        )
        features['overall_big_loss_rate'] = (
            sum(1 for r in valid_finish if r['finish_position'] >= 9)
            / len(valid_finish)
        )
    else:
        features['overall_top3_rate'] = 0
        features['overall_avg_finish'] = None
        features['overall_worst_finish'] = None
        features['overall_big_loss_rate'] = None
        features['overall_win_count'] = 0
        features['overall_win_rate'] = None

    # === 安定性×調子の交互作用 ===
    # 「直近好調」に見えても大敗体質の馬は過大評価されやすい。
    # condition test期間: 直近3走好調かつ big_loss>0.2 の馬は top3率24.6%
    # (対照の安定馬は40.7%)。
    recent3_top3 = features.get('recent_3_top3_rate')
    # 馬場別の大敗率を優先(芝の大敗がダート評価を下げないように)。
    # 対象馬場の経験がない場合は通算値にフォールバック。
    big_loss = features.get('overall_big_loss_rate_target_surface')
    if big_loss is None:
        big_loss = features.get('overall_big_loss_rate')
    features['form_x_instability'] = (
        recent3_top3 * big_loss
        if isinstance(recent3_top3, (int, float))
        and isinstance(big_loss, (int, float))
        else None
    )

    # === 調子（フォームの方向性）===
    # 直近最大6走の着順系列から、上向き/下向きのトレンドを捉える。
    # 馬場は問わない（調子は馬場をまたいで持続するため）。
    form_finishes = [
        race['finish_position']
        for race in race_history
        if race.get('finish_position') is not None
    ][:6]
    if len(form_finishes) >= 3:
        # form_finishes は新しい順。古い順に並べ替えて回帰。
        seq = list(reversed(form_finishes))
        n = len(seq)
        mean_x = (n - 1) / 2
        mean_y = sum(seq) / n
        var_x = sum((x - mean_x) ** 2 for x in range(n))
        cov_xy = sum(
            (x - mean_x) * (y - mean_y)
            for x, y in enumerate(seq)
        )
        # 負のスロープ = 着順が小さくなっていく = 調子上向き
        features['recent_form_slope'] = (
            cov_xy / var_x if var_x else None
        )
        # 直近から遡って「1つ前の走より着順が良い」が連続する数
        improving_steps = 0
        for i in range(len(form_finishes) - 1):
            if form_finishes[i] < form_finishes[i + 1]:
                improving_steps += 1
            else:
                break
        features['recent_improving_steps'] = improving_steps
    else:
        features['recent_form_slope'] = None
        features['recent_improving_steps'] = None

    # === 休み明け・間隔系特徴量 ===

    if len(race_history) > 1 and target_race_date:
        # 前走からの間隔
        prev_date = parse_date(race_history[0].get('race_date'))
        days_since_last = days_between(target_race_date, prev_date)
        features['days_since_last_race'] = days_since_last

        # 休み明けフラグ（90日以上）
        features['is_long_break'] = 1 if days_since_last and days_since_last >= 90 else 0

        # 連闘フラグ（9日以内）
        features['is_consecutive'] = 1 if days_since_last and days_since_last <= 9 else 0

        # 中一週フラグ（10-16日）
        features['is_short_break'] = 1 if days_since_last and 10 <= days_since_last <= 16 else 0

        # 斟き目フラグ（休み明け後の2走目、3走目）
        for i in range(len(race_history) - 1):
            if i == 0:
                continue
            date1 = parse_date(race_history[i-1].get('race_date'))
            date2 = parse_date(race_history[i].get('race_date'))
            date_diff = days_between(date1, date2)
            if date_diff and date_diff >= 90:
                if i == 1:
                    features['is_tataki_2nd'] = 1
                elif i == 2:
                    features['is_tataki_3rd'] = 1
                break

        if 'is_tataki_2nd' not in features:
            features['is_tataki_2nd'] = 0
        if 'is_tataki_3rd' not in features:
            features['is_tataki_3rd'] = 0
    else:
        features['days_since_last_race'] = None
        features['is_long_break'] = 0
        features['is_consecutive'] = 0
        features['is_short_break'] = 0
        features['is_tataki_2nd'] = 0
        features['is_tataki_3rd'] = 0

    # === 休み明け適性（馬ごとの復帰戦・二戦目・三戦目成績） ===
    # race_history[j] と1つ古い race_history[j+1] の間隔が90日以上なら
    # race_history[j] は休み明け復帰戦。復帰戦の次走が二戦目、その次が三戦目。
    return_indices = []
    for j in range(len(race_history) - 1):
        race_date = parse_date(race_history[j].get('race_date'))
        prev_date = parse_date(race_history[j + 1].get('race_date'))
        if race_date is None or prev_date is None:
            continue
        if days_between(race_date, prev_date) >= 90:
            return_indices.append(j)

    for offset, prefix in (
        (0, 'layoff_return'),
        (1, 'tataki_2nd_return'),
        (2, 'tataki_3rd_return'),
    ):
        finishes = []
        for j in return_indices:
            idx = j - offset
            if idx < 0:
                continue
            finish = race_history[idx].get('finish_position')
            if finish is not None:
                finishes.append(finish)
        features[f'{prefix}_count'] = len(finishes)
        features[f'{prefix}_top3_rate'] = (
            sum(1 for f in finishes if f <= 3) / len(finishes)
            if finishes else None
        )
        features[f'{prefix}_avg_finish'] = (
            sum(finishes) / len(finishes) if finishes else None
        )

    # === 休み明け後の上昇トレンド ===
    # 復帰戦→二戦目→三戦目の着順系列で「叩いて上がってきたか」を見る。
    # 例: 休み明け12着→二戦目4着→三戦目2着 はプラス材料。
    sequence_slopes = []
    improved_sequences = 0
    assessed_sequences = 0
    for j in return_indices:
        # idx j=復帰戦, j-1=二戦目, j-2=三戦目。時系列順に集める。
        seq_finishes = []
        for idx in (j, j - 1, j - 2):
            if idx < 0 or idx >= len(race_history):
                continue
            finish = race_history[idx].get('finish_position')
            if finish is not None:
                seq_finishes.append(finish)
        if len(seq_finishes) < 2:
            continue
        assessed_sequences += 1
        if seq_finishes[-1] < seq_finishes[0]:
            improved_sequences += 1
        n = len(seq_finishes)
        mean_x = (n - 1) / 2
        mean_y = sum(seq_finishes) / n
        var_x = sum((x - mean_x) ** 2 for x in range(n))
        cov_xy = sum(
            (x - mean_x) * (y - mean_y)
            for x, y in enumerate(seq_finishes)
        )
        sequence_slopes.append(cov_xy / var_x if var_x else 0.0)

    features['layoff_sequence_count'] = assessed_sequences
    features['layoff_improvement_rate'] = (
        improved_sequences / assessed_sequences
        if assessed_sequences else None
    )
    features['layoff_trend_slope'] = (
        sum(sequence_slopes) / len(sequence_slopes)
        if sequence_slopes else None
    )


def add_race_context_features(features, ctx):
    """Add last-race popularity/finish and average popularity features."""
    race_history = ctx.race_history
    target_race_surface = ctx.target_race_surface

    if len(race_history) > 0:
        features['last_popularity'] = race_history[0].get('popularity')
        last_race_matches_surface = (
            not target_race_surface
            or race_history[0].get('surface') == target_race_surface
        )
        features['last_finish'] = (
            race_history[0].get('finish_position')
            if last_race_matches_surface else None
        )
    else:
        features['last_popularity'] = None
        features['last_finish'] = None

    valid_pop = [r for r in race_history if r.get('popularity') is not None]
    if valid_pop:
        features['avg_popularity'] = sum(r['popularity'] for r in valid_pop) / len(valid_pop)
    else:
        features['avg_popularity'] = None


def add_last3f_features(features, ctx):
    """Add average last-3F feature."""
    valid_last3f = [
        r for r in ctx.race_history
        if r.get('last_3f') and r.get('last_3f') != ''
    ]
    if valid_last3f:
        last3f_numeric = []
        for r in valid_last3f:
            try:
                last3f_numeric.append(float(r['last_3f']))
            except Exception:
                pass
        if last3f_numeric:
            features['avg_last_3f'] = sum(last3f_numeric) / len(last3f_numeric)
        else:
            features['avg_last_3f'] = None
    else:
        features['avg_last_3f'] = None

    # 上がり3Fは芝とダートで基準が異なるため、対象馬場のみで平均する。
    # 馬場替わりで同馬場のデータがない場合はNone(モデルは場替わり特徴量に頼る)。
    target_surface = ctx.target_race_surface
    surface_last3f = []
    if target_surface:
        for race in ctx.race_history:
            if race.get('surface') != target_surface:
                continue
            raw = race.get('last_3f')
            if not raw:
                continue
            try:
                surface_last3f.append(float(raw))
            except (TypeError, ValueError):
                continue
    features['avg_last_3f_target_surface'] = (
        sum(surface_last3f) / len(surface_last3f)
        if surface_last3f else None
    )

