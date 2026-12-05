"""上がり3Fのレース内フィールド相対特徴量。

各過去走について、馬自身の上がり3Fを同一レースの他馬と比較した
差分を算出し、直近成績として集計する。

- diff_best: 自身の上がり - レース最速(0なら上がり最速)
- diff_second: 自身の上がり - レース2番手(負なら上がり1位を差で制した)
- diff_board: 自身の上がり - 着順1-4の馬の平均(掲示板争いの上がり差)
- field_rank: レース内の上がり3F順位(自前計算。last_3f_rankは欠損が多い)

全て同一レース内の差分なので馬場状態・馬場種別に依存しない。
"""

from functools import lru_cache

from .common import get_connection


def _parse_last3f(value):
    if value is None or value == '':
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    # 妥当範囲外を除外: '<25'はほぼ障害戦、'45+'は長距離戦等の異常値。
    # 通常の上がり3F(約600m)は30-45秒に収まる。
    if not 30.0 <= v <= 45.0:
        return None
    return v


def _parse_finish(value):
    if value is None or value == '':
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


@lru_cache(maxsize=1)
def get_race_last3f_entries():
    """race_id -> [(last_3f, finish_position, horse_id), ...] を一括構築。"""
    conn = get_connection()
    try:
        cur = conn.execute(
            '''SELECT race_id, last_3f, finish_position, horse_id
               FROM horse_data_dtl
               WHERE last_3f IS NOT NULL AND last_3f != ''
                 AND race_id IS NOT NULL'''
        )
        races = {}
        for race_id, last_3f, finish, horse_id in cur.fetchall():
            value = _parse_last3f(last_3f)
            if value is None:
                continue
            races.setdefault(race_id, []).append(
                (value, _parse_finish(finish), horse_id)
            )
        return races
    finally:
        conn.close()


def _race_stats(entries, own_horse_id):
    """レース統計を算出。(best, second, board4_mean_excluding_self)"""
    if len(entries) < 2:
        return None
    times = sorted(e[0] for e in entries)
    best = times[0]
    second = times[1] if len(times) >= 2 else None
    board = [
        t for t, f, hid in entries
        if f is not None and f <= 4 and hid != own_horse_id
    ]
    board_mean = sum(board) / len(board) if board else None
    return best, second, board_mean


def _field_rank(entries, own_last3f):
    """自身の上がり3Fのレース内順位(同タイは同順位)。"""
    faster = sum(1 for t, _, _ in entries if t < own_last3f)
    return faster + 1


def _race_l3f_metrics(race, races):
    """1過去走の上がり3Fフィールド相対指標を返す。"""
    race_id = race.get('race_id')
    own_last3f = _parse_last3f(race.get('last_3f'))
    if race_id is None or own_last3f is None:
        return None
    entries = races.get(race_id)
    if not entries or len(entries) < 2:
        return None
    stats = _race_stats(entries, race.get('horse_id'))
    if stats is None:
        return None
    best, second, board_mean = stats
    return {
        'diff_best': own_last3f - best,
        'diff_second': (own_last3f - second) if second is not None else None,
        'diff_board': (own_last3f - board_mean) if board_mean is not None else None,
        'field_rank': _field_rank(entries, own_last3f),
    }


def _aggregate(metrics_list, key, limit=5):
    values = [m[key] for m in metrics_list[:limit] if m.get(key) is not None]
    if not values:
        return None
    return sum(values) / len(values)


def _count_top(metrics_list, limit, rank_max=None, key='field_rank'):
    values = [
        m[key] for m in metrics_list[:limit]
        if m.get(key) is not None
    ]
    if not values:
        return None
    if rank_max is None:
        return len(values)
    return sum(1 for v in values if v <= rank_max)


def add_last3f_field_features(features, ctx):
    """上がり3Fのレース内相対特徴量を追加する。"""
    races = get_race_last3f_entries()

    all_metrics = []
    surface_metrics = []
    for race in ctx.race_history:
        m = _race_l3f_metrics(race, races)
        if m is None:
            continue
        all_metrics.append(m)
        if ctx.target_race_surface and race.get('surface') == ctx.target_race_surface:
            surface_metrics.append(m)

    for suffix, metrics in (('', all_metrics), ('_target_surface', surface_metrics)):
        features[f'recent_5_avg_l3f_diff_best{suffix}'] = _aggregate(
            metrics, 'diff_best'
        )
        features[f'recent_5_avg_l3f_diff_board{suffix}'] = _aggregate(
            metrics, 'diff_board'
        )
        features[f'recent_5_avg_l3f_diff_second{suffix}'] = _aggregate(
            metrics, 'diff_second'
        )
        features[f'recent_5_l3f_rank1_count{suffix}'] = _count_top(
            metrics, 5, rank_max=1
        )
        features[f'recent_5_l3f_top3_count{suffix}'] = _count_top(
            metrics, 5, rank_max=3
        )

    # 前走(履歴先頭)の値
    if ctx.race_history:
        prev = _race_l3f_metrics(ctx.race_history[0], races)
    else:
        prev = None
    features['prev_l3f_diff_best'] = prev['diff_best'] if prev else None
    features['prev_l3f_diff_board'] = prev['diff_board'] if prev else None
    features['prev_l3f_diff_second'] = prev['diff_second'] if prev else None
    features['prev_l3f_field_rank'] = prev['field_rank'] if prev else None
