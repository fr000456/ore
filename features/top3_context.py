"""「展開・上がりで頑張った」過去走の特徴量。

各過去走について、馬自身の脚質とそのレースのメンバー構成を比較し、
「いつもと違う脚質で好走した」「先行馬だらけの展開で追い込んだ」
「掲示板内で上がり3Fが頭一つ抜けていた」といった隠れた底力を拾う。

- style_switch_*: 主脚質と異なる脚質で走って3着内に入った回数
- nonfront_to_front_*: 主脚質が前以外(差し・追込)なのに前で競馬して3着内
- back_in_front_race_*: 先行馬が多いレース構成の中で後方脚質が3着内
- board_l3f_*: 3着内に入ったレースで、他の3着内馬との上がり3F差
"""

import re
from functools import lru_cache

from .common import get_connection, parse_field_size
from .last3f_field import _parse_last3f, _parse_finish, get_race_last3f_entries
from .style import STYLE_GROUPS, classify_running_style

HISTORY_LIMIT = 8
FRONT_RACE_RATIO_THRESHOLD = 0.4
BOARD_FINISH = 3


def _passing_positions(value):
    if value is None:
        return []
    return [int(n) for n in re.findall(r'\d+', str(value))]


@lru_cache(maxsize=1)
def get_race_style_entries():
    """race_id -> [(horse_id, is_front, last_pos_ratio), ...] を一括構築。"""
    conn = get_connection()
    try:
        cur = conn.execute(
            '''SELECT race_id, horse_id, passing_order, field_size
               FROM horse_data_dtl
               WHERE race_id IS NOT NULL'''
        )
        races = {}
        for race_id, horse_id, passing, field_size in cur.fetchall():
            positions = _passing_positions(passing)
            if not positions:
                continue
            parsed_field = parse_field_size(field_size)
            races.setdefault(race_id, []).append(
                (
                    horse_id,
                    positions[0] <= 3,
                    positions[-1] / parsed_field
                    if parsed_field else None,
                )
            )
        return races
    finally:
        conn.close()


def _dominant_style(styles):
    counts = {style: 0 for style in STYLE_GROUPS}
    for style in styles:
        if style in counts:
            counts[style] += 1
    best = max(counts, key=counts.get)
    return best if counts[best] > 0 else None


def _board_l3f_metrics(race, l3f_races):
    """3着内の過去走について、他の3着内馬との上がり3F差を返す。

    戻り値: (best_among_board, diff_vs_board_mean) or None
    """
    finish = _parse_finish(race.get('finish_position'))
    if finish is None or finish > BOARD_FINISH:
        return None
    race_id = race.get('race_id')
    own_horse_id = race.get('horse_id')
    own_l3f = _parse_last3f(race.get('last_3f'))
    if race_id is None or own_l3f is None:
        return None
    entries = l3f_races.get(race_id)
    if not entries:
        return None
    board = [
        (t, hid)
        for t, f, hid in entries
        if f is not None and f <= BOARD_FINISH and hid != own_horse_id
    ]
    if not board:
        return None
    board_times = [t for t, _ in board]
    best_among_board = own_l3f <= min(board_times)
    board_mean = sum(board_times) / len(board_times)
    return best_among_board, own_l3f - board_mean


def add_top3_context_features(features, ctx):
    """展開・上がり対比較の特徴量を追加する。"""
    race_history = ctx.race_history[:HISTORY_LIMIT]
    style_races = get_race_style_entries()
    l3f_races = get_race_last3f_entries()

    own_styles = []
    nige_count = 0
    style_sample = 0
    race_infos = []

    for race in race_history:
        positions = _passing_positions(race.get('passing_order'))
        if not positions:
            continue
        style = classify_running_style(
            race.get('passing_order'), race.get('field_size')
        )
        if style is None:
            continue
        style_sample += 1
        own_styles.append(style)
        is_nige = positions[0] == 1
        if is_nige:
            nige_count += 1

        entries = style_races.get(race.get('race_id'), [])
        others = [e for e in entries if e[0] != race.get('horse_id')]
        front_count = sum(1 for e in others if e[1])
        field_size = len(others) + 1
        front_ratio = front_count / field_size if field_size else None
        finish = _parse_finish(race.get('finish_position'))
        race_infos.append(
            {
                'style': style,
                'is_nige': is_nige,
                'front_ratio': front_ratio,
                'finish': finish,
            }
        )

    dominant = _dominant_style(own_styles)

    features['top3_context_sample_count'] = style_sample
    features['nige_rate_recent'] = (
        nige_count / style_sample if style_sample else None
    )

    prev_race = ctx.race_history[0] if ctx.race_history else None
    if prev_race is not None:
        prev_positions = _passing_positions(prev_race.get('passing_order'))
        prev_style = (
            classify_running_style(
                prev_race.get('passing_order'), prev_race.get('field_size')
            )
            if prev_positions
            else None
        )
        features['prev_race_nige'] = (
            int(prev_positions[0] == 1) if prev_positions else None
        )
        features['prev_nige_hanshin_turf_1600'] = int(
            ctx.target_race_course == '阪神'
            and ctx.target_race_surface == '芝'
            and ctx.target_race_distance == 1600
            and bool(prev_positions)
            and prev_positions[0] == 1
        )
        features['prev_race_style_group'] = (
            STYLE_GROUPS.index(prev_style) if prev_style else None
        )
    else:
        features['prev_race_nige'] = None
        features['prev_nige_hanshin_turf_1600'] = 0
        features['prev_race_style_group'] = None

    switch_top3 = 0
    nonfront_to_front_top3 = 0
    back_in_front_race_top3 = 0
    for info in race_infos:
        finish = info['finish']
        if finish is None or finish > BOARD_FINISH:
            continue
        if dominant is not None and info['style'] != dominant:
            switch_top3 += 1
        if (
            dominant is not None
            and dominant != 'front'
            and info['style'] == 'front'
        ):
            nonfront_to_front_top3 += 1
        if (
            info['style'] != 'front'
            and info['front_ratio'] is not None
            and info['front_ratio'] >= FRONT_RACE_RATIO_THRESHOLD
        ):
            back_in_front_race_top3 += 1

    features['style_switch_top3_count'] = switch_top3 if style_sample else None
    features['nonfront_to_front_top3_count'] = (
        nonfront_to_front_top3 if style_sample else None
    )
    features['back_in_front_race_top3_count'] = (
        back_in_front_race_top3 if style_sample else None
    )

    # 掲示板(3着内)に入ったレースでの上がり3F対比較
    board_diffs = []
    board_best_count = 0
    board_count = 0
    for race in race_history:
        m = _board_l3f_metrics(race, l3f_races)
        if m is None:
            continue
        best_among_board, diff = m
        board_count += 1
        board_diffs.append(diff)
        if best_among_board:
            board_best_count += 1

    features['board_l3f_count'] = board_count
    features['board_l3f_best_count'] = board_best_count
    features['board_l3f_avg_diff'] = (
        sum(board_diffs) / len(board_diffs) if board_diffs else None
    )
