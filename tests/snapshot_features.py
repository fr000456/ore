"""Snapshot current calculate_horse_features output for regression checks.

Samples (horse, target race) pairs from horse_data_dtl the same way
prepare_training_data_by_condition does, computes features with the
current implementation, and stores them as JSON. After refactoring the
feature pipeline, run compare_feature_snapshot.py to verify identical output.

Usage:
    python snapshot_features.py [--count 40] [--out tests/feature_snapshot.json]
"""

import argparse
import json
import random
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from feature_engineering import calculate_horse_features, parse_date

DB_PATH = 'horse_analysis.db'
JRA_COURSES = (
    '東京', '中山', '京都', '阪神', '新潟',
    '中京', '札幌', '函館', '福島', '小倉',
)


def get_connection():
    conn = sqlite3.connect(DB_PATH, timeout=10, isolation_level=None)
    conn.execute('PRAGMA journal_mode=WAL')
    return conn


def sample_target_races(count, seed=42):
    """Pick diverse JRA races across classes/conditions."""
    conn = get_connection()
    try:
        placeholders = ','.join('?' * len(JRA_COURSES))
        rows = conn.execute(
            f'''
            SELECT race_id, race_date, course, surface, distance,
                   race_class, COUNT(*) AS n
            FROM horse_data_dtl
            WHERE course IN ({placeholders})
              AND race_class IS NOT NULL
              AND finish_position IS NOT NULL
            GROUP BY race_id
            HAVING n >= 3
            ORDER BY RANDOM()
            LIMIT ?
            ''',
            (*JRA_COURSES, count),
        ).fetchall()
    finally:
        conn.close()
    return rows


def load_histories(horse_ids):
    conn = get_connection()
    histories = {horse_id: [] for horse_id in horse_ids}
    try:
        for horse_id in horse_ids:
            cur = conn.execute(
                'SELECT * FROM horse_data_dtl WHERE horse_id = ?',
                (horse_id,),
            )
            columns = [d[0] for d in cur.description]
            histories[horse_id] = [
                dict(zip(columns, row)) for row in cur.fetchall()
            ]
    finally:
        conn.close()
    return histories


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--count', type=int, default=40)
    parser.add_argument('--seed', type=int, default=42)
    parser.add_argument('--out', default='tests/feature_snapshot.json')
    args = parser.parse_args()

    random.seed(args.seed)
    races = sample_target_races(args.count * 3, seed=args.seed)

    # For each sampled race take up to 2 horses to bound runtime.
    entries = []
    needed_horses = set()
    conn = get_connection()
    try:
        for race in races:
            if len(entries) >= args.count:
                break
            race_id = race[0]
            cur = conn.execute(
                '''SELECT horse_id, gate, horse_number, field_size
                   FROM horse_data_dtl WHERE race_id = ?
                   ORDER BY horse_number LIMIT 2''',
                (race_id,),
            )
            for horse_id, gate, horse_number, field_size in cur.fetchall():
                if horse_id is None:
                    continue
                entries.append({
                    'race_id': race_id,
                    'race_date': race[1],
                    'course': race[2],
                    'surface': race[3],
                    'distance': race[4],
                    'race_class': race[5],
                    'horse_id': horse_id,
                    'gate': gate,
                    'field_size': field_size,
                })
                needed_horses.add(horse_id)
    finally:
        conn.close()

    histories = load_histories(needed_horses)

    snapshots = []
    for entry in entries:
        history = [
            r for r in histories.get(entry['horse_id'], [])
            if r.get('race_id') != entry['race_id']
        ]
        parsed_date = parse_date(entry['race_date'])
        if parsed_date is None:
            continue
        try:
            race_class = int(entry['race_class'])
        except (TypeError, ValueError):
            continue
        entry['_history'] = history
        features = calculate_horse_features(
            entry['horse_id'],
            history,
            parsed_date,
            entry['distance'],
            entry['surface'],
            entry['course'],
            race_class,
            target_gate=entry['gate'],
            target_field_size=entry['field_size'],
        )
        snapshots.append({
            'input': entry,
            'features': features,
        })

    with open(args.out, 'w', encoding='utf-8') as f:
        json.dump(snapshots, f, ensure_ascii=False, sort_keys=True)
    print(f'Saved {len(snapshots)} snapshots to {args.out}')


if __name__ == '__main__':
    main()
