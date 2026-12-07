"""Shared helpers and context for feature modules."""

import re
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime

DB_PATH = 'horse_analysis.db'


def get_connection():
    """データベース接続"""
    conn = sqlite3.connect(DB_PATH, timeout=10, isolation_level=None)
    conn.execute('PRAGMA journal_mode=WAL')
    return conn


def parse_date(date_str):
    """日付文字列をパース"""
    normalized_date = normalize_race_date(date_str)
    if normalized_date is None:
        return None
    try:
        return datetime.strptime(normalized_date, '%Y/%m/%d')
    except ValueError:
        return None


def normalize_race_date(date_str):
    """日付文字列から有効な末尾の日付を YYYY/MM/DD 形式で取得"""
    if not date_str:
        return None

    match = re.search(r'(\d{4}[/-]\d{2}[/-]\d{2})$', date_str.strip())
    if not match:
        return None

    normalized_date = match.group(1).replace('-', '/')
    try:
        datetime.strptime(normalized_date, '%Y/%m/%d')
    except ValueError:
        return None

    return normalized_date


def days_between(date1, date2):
    """2つの日付の間の日数を計算"""
    if not date1 or not date2:
        return None
    delta = date1 - date2
    return delta.days


def parse_gate(value):
    if value is None:
        return None
    try:
        gate = int(value)
    except (TypeError, ValueError):
        return None
    return gate if 1 <= gate <= 8 else None


def parse_field_size(value):
    if value is None:
        return None
    try:
        field_size = int(value)
    except (TypeError, ValueError):
        return None
    return field_size if 1 <= field_size <= 30 else None


def parse_race_class(value):
    if value is None:
        return None
    try:
        race_class = int(value)
    except (TypeError, ValueError):
        return None
    return race_class if 0 <= race_class <= 9 else None


def normalized_gate_position(gate, field_size):
    gate = parse_gate(gate)
    field_size = parse_field_size(field_size)
    if gate is None or field_size is None:
        return None

    gate_count = min(field_size, 8)
    if gate > gate_count:
        return None
    if gate_count == 1:
        return 0.0
    return (gate - 1) / (gate_count - 1)


LAYOFF_RESET_DAYS = 53


def is_layoff_return(race_history, index):
    """True when race_history[index] is a post-layoff start."""
    if index + 1 >= len(race_history):
        return False
    race_date = parse_date(race_history[index].get('race_date'))
    prev_date = parse_date(race_history[index + 1].get('race_date'))
    if race_date is None or prev_date is None:
        return False
    return days_between(race_date, prev_date) >= LAYOFF_RESET_DAYS


def second_start_flag(race_history, predicate):
    """「N戦目」フラグの判定。今回のレースが実質2戦目かどうかを返す。

    - 過去のマッチが1件 → 今回が literal 2戦目（休み明けでもフラグ）
    - 過去のマッチが2件 → literal 2戦目が休み明けなら、休み明けスキップの
      影響で今回が実質2戦目扱い → フラグ。literal 2戦目が通常なら今回は
      3戦目以降なのでフラグなし
    - 過去のマッチが3件以上 → フラグは既に確定済みなので今回には付かない
    """
    matches = [
        i
        for i in range(len(race_history) - 1, -1, -1)
        if predicate(race_history[i])
    ]
    if len(matches) == 1:
        return True
    if len(matches) == 2:
        return is_layoff_return(race_history, matches[1])
    return False


def parse_finish_time_seconds(value):
    """'1:24.8' → 84.8 のようにタイム文字列を秒に変換。失敗時None。"""
    if not isinstance(value, str):
        return None
    match = re.match(r'^(\d+):(\d+(?:\.\d+)?)$', value.strip())
    if not match:
        return None
    return int(match.group(1)) * 60 + float(match.group(2))


def gate_position_group(gate, field_size):
    position = normalized_gate_position(gate, field_size)
    if position is None:
        return None
    if position <= 1 / 3:
        return 0
    if position <= 2 / 3:
        return 1
    return 2


@dataclass
class FeatureContext:
    """Inputs shared by all feature modules for one (horse, target race) pair."""

    horse_id: str
    race_history: list  # sorted desc by race_date, already filtered to < target date
    target_race_date: datetime | None
    target_race_distance: int | None
    target_race_surface: str | None
    target_race_course: str | None  # digits already stripped
    target_race_class: int | None
    target_gate: int | None
    target_field_size: int | None
    target_gate_date: str | None = field(default=None)
    target_race_name: str | None = field(default=None)
    extra: dict = field(default_factory=dict)
