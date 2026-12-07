"""同一レース名の過去開催における脚質バイアス特徴量。

G1など固有の開催は「このレースらしさ」がある
(例: 阪神JFは前走差し・中団脚質が好走しやすい)。
競馬場×馬場×距離の条件バイアス(condition_style_*)は
同条件の全レースをプールするため個別レースの傾向が薄まる。
ここでは race_master のレース名を正規化して同一レースを束ね、
過去開催での脚質別3着内率アドバンテージを特徴量化する。

出走表・結果ページで保存されたレースのみ名前を持つため、
未保存の古いレースでは特徴量は None になる。
"""

import re
from bisect import bisect_left
from collections import defaultdict
from functools import lru_cache

from .common import (
    get_connection,
    normalize_race_date,
    parse_field_size,
)
from .style import STYLE_GROUPS, classify_running_style

# 正規化後の名前が異なるが同一レースを指す別表記のエイリアス。
# netkeibaは正式名と略称が混在する(例: 阪神JF / 第N回阪神ジュベナイルF(GI))。
RACE_NAME_ALIASES = {
    '阪神JF': '阪神ジュベナイルF',
    '日本ダービー': '東京優駿',
    'NHKマイルチャンピオンシップ': 'NHKマイルC',
    '朝日杯フューチュリティステークス': '朝日杯FS',
    'ホープフルステークス': 'ホープフルS',
    '阪神牝馬ステークス': '阪神牝馬S',
    'ヴィクトリアマイルチャンピオンシップ': 'ヴィクトリアM',
    'ローズステークス': 'ローズS',
    'スプリンターズS': 'スプリンターズC',
}

PRIOR_STARTERS = 100


def normalize_race_name_key(name):
    """レース名を同一レース判定用のキーに正規化する。"""
    if not name:
        return None
    n = re.sub(r'第\s*\d+\s*回', '', name)
    # (GI) (G1) (JpnI) 等のグレード表記を除去。「（春）（秋）」は残す。
    n = re.sub(r'[（(][^（）()]*[GgＩI1-9][^（）()]*[）)]', '', n)
    n = re.sub(r'\s+', '', n)
    n = RACE_NAME_ALIASES.get(n, n)
    return n or None


@lru_cache(maxsize=1)
def get_race_name_style_history():
    """正規化レース名 -> [(date_str, style, top3, expected_top3), ...]。

    race_master の名前を持つレースについて、出走馬ごとの脚質と
    3着内成績を日付順に保持する。
    """
    conn = get_connection()
    try:
        name_by_race = {}
        for race_id, name in conn.execute(
            'SELECT race_id, race_name FROM race_master'
        ):
            key = normalize_race_name_key(name)
            if key:
                # dtl側のrace_idはinteger格納の行があるためstrで揃える
                name_by_race[str(race_id)] = key
        if not name_by_race:
            return {}

        races = defaultdict(list)
        for race_id, race_date, passing, field_size, finish in conn.execute(
            '''SELECT race_id, race_date, passing_order, field_size,
                      finish_position
               FROM horse_data_dtl'''
        ):
            key = name_by_race.get(str(race_id))
            if key is None:
                continue
            style = classify_running_style(passing, field_size)
            parsed_field = parse_field_size(field_size)
            if style is None or parsed_field is None:
                continue
            try:
                finish_int = int(finish)
            except (TypeError, ValueError):
                continue
            normalized_date = normalize_race_date(race_date)
            if normalized_date is None:
                continue
            races[key].append(
                (
                    normalized_date,
                    style,
                    1 if finish_int <= 3 else 0,
                    min(3, parsed_field) / parsed_field,
                )
            )
        return races
    finally:
        conn.close()


def _style_advantages(entries, target_date_str):
    """対象日より前の同名レースで脚質別アドバンテージを算出。"""
    starters = {style: 0 for style in STYLE_GROUPS}
    top3 = {style: 0 for style in STYLE_GROUPS}
    expected = {style: 0.0 for style in STYLE_GROUPS}
    race_dates = set()
    for race_date, style, is_top3, exp in entries:
        if target_date_str and race_date >= target_date_str:
            continue
        race_dates.add(race_date)
        starters[style] += 1
        top3[style] += is_top3
        expected[style] += exp

    result = {}
    total_starters = sum(starters.values())
    for style in STYLE_GROUPS:
        n = starters[style]
        if n == 0:
            result[style] = None
            continue
        observed = top3[style] / n
        expected_rate = expected[style] / n
        shrinkage = n / (n + PRIOR_STARTERS)
        result[style] = (observed - expected_rate) * shrinkage
    return len(race_dates), result


def _horse_style(ctx):
    """馬の直近8走の主脚質と前走脚質を返す。"""
    counts = {style: 0 for style in STYLE_GROUPS}
    used = 0
    for race in ctx.race_history[:8]:
        style = classify_running_style(
            race.get('passing_order'), race.get('field_size')
        )
        if style is None:
            continue
        counts[style] += 1
        used += 1
    if used == 0:
        return None, None
    dominant = max(counts, key=counts.get)
    prev_style = classify_running_style(
        ctx.race_history[0].get('passing_order'),
        ctx.race_history[0].get('field_size'),
    )
    return dominant, prev_style


def add_race_name_bias_features(features, ctx):
    """同一レース名の過去開催における脚質バイアスを追加する。"""
    name_key = normalize_race_name_key(ctx.target_race_name)
    target_date_str = ctx.target_gate_date or (
        ctx.target_race_date.strftime('%Y/%m/%d')
        if ctx.target_race_date
        else None
    )
    entries = get_race_name_style_history().get(name_key, []) if name_key else []
    race_count, advantages = _style_advantages(entries, target_date_str)

    dominant, prev_style = _horse_style(ctx)

    # 過去開催が無い(未知のレース名を含む)場合は欠損扱いにする。
    # 0は学習データに存在しない値でLightGBMの分岐を誤らせるため。
    features['same_race_name_count'] = (
        race_count if name_key and race_count else None
    )
    for style in STYLE_GROUPS:
        features[f'same_race_{style}_advantage'] = advantages.get(style)
    features['same_race_dominant_style_advantage'] = (
        advantages.get(dominant) if dominant else None
    )
    features['same_race_prev_style_advantage'] = (
        advantages.get(prev_style) if prev_style else None
    )
