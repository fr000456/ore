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


def counted_history(race_history):
    """Return race_history without post-layoff starts.

    A race that is >= LAYOFF_RESET_DAYS after the immediately preceding
    race is treated as a layoff return and excluded from "Nth start"
    counting. The gap is measured against the previous race in the full
    history, so consecutive layoff returns are each excluded.
    """
    counted = []
    previous_date = None
    for race in reversed(race_history):
        race_date = parse_date(race.get('race_date'))
        if (
            previous_date is not None
            and race_date is not None
            and days_between(race_date, previous_date) >= LAYOFF_RESET_DAYS
        ):
            previous_date = race_date
            continue
        counted.append(race)
        if race_date is not None:
            previous_date = race_date
    counted.reverse()
    return counted


def target_is_after_layoff(race_history, target_race_date):
    """True when the target race is itself a post-layoff start."""
    if not race_history or target_race_date is None:
        return False
    last_date = parse_date(race_history[0].get('race_date'))
    if last_date is None:
        return False
    gap = days_between(target_race_date, last_date)
    return gap is not None and gap >= LAYOFF_RESET_DAYS


def campaign_positions(race_history, predicate):
    """Campaign position (Nth start) for each race matching predicate.

    race_history is newest-first. A matching race that is
    >= LAYOFF_RESET_DAYS after the immediately preceding race (any
    condition) resets the campaign: it becomes position 1. Returns
    {index_in_race_history: position}.
    """
    positions = {}
    pos = 0
    for i in range(len(race_history) - 1, -1, -1):
        race = race_history[i]
        if not predicate(race):
            continue
        race_date = parse_date(race.get('race_date'))
        prev_date = (
            parse_date(race_history[i + 1].get('race_date'))
            if i + 1 < len(race_history) else None
        )
        post_layoff = (
            prev_date is not None
            and race_date is not None
            and days_between(race_date, prev_date) >= LAYOFF_RESET_DAYS
        )
        # 休み明けをスキップするが、2走目が休み明けでスキップされている場合は
        # その2走目に positions[i] = 2 を設定してフラグを立てる
        if post_layoff:
            if pos == 1:  # 2走目が休み明けの場合
                positions[i] = 2  # 2走目としてカウント
            continue
        pos = pos + 1
        positions[i] = pos
    return positions


def target_campaign_position(race_history, predicate, target_race_date):
    """Return (target_pos, prior_count, newest_index) for a condition series.

    target_pos is the campaign position the target race would have:
    1 when the target itself is a post-layoff start, otherwise
    last_position + 1. prior_count is the number of matching past races.
    """
    positions = campaign_positions(race_history, predicate)
    if not positions:
        return 1, 0, None
    newest_index = min(positions)
    series_pos = positions[newest_index]
    if target_is_after_layoff(race_history, target_race_date):
        return None, len(positions), newest_index  # スキップ（カウントしない）
    return series_pos + 1, len(positions), newest_index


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
    extra: dict = field(default_factory=dict)
