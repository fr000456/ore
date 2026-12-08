"""Build the unified horse-race prediction dataset.

Scans horse_data_dtl for JRA races with recorded results and computes
features for every runner, producing one pickle with all samples:

    {
        'samples': [
            {
                'features': {...},          # calculate_horse_features output
                'target_top3': 0/1,
                'target_win': 0/1,
                'race_id': str,
                'race_date': 'YYYY/MM/DD',
                'horse_id': str,
                'division': 'maiden|condition|open|gi',
                'course': str, 'surface': str,
                'distance': int, 'race_class': int,
            }, ...
        ],
        'meta': {...},
    }

Usage:
    python build_dataset.py [--years N] [--out dataset_v2.pkl] [--min-horses 3]
"""

import argparse
import pickle
import re
import sqlite3
import sys
import time
from collections import defaultdict
from datetime import datetime, timedelta

from feature_engineering import calculate_horse_features, parse_date

DB_PATH = 'horse_analysis.db'
JRA_COURSES = (
    '東京', '中山', '京都', '阪神', '新潟',
    '中京', '札幌', '函館', '福島', '小倉',
)

DIVISIONS = {
    'maiden': (0, 1),
    'condition': (2, 4),
    'open': (5, 8),
    'gi': (9, 9),
}


def division_of(race_class):
    for name, (lo, hi) in DIVISIONS.items():
        if lo <= race_class <= hi:
            return name
    return None


def get_connection():
    conn = sqlite3.connect(DB_PATH, timeout=10, isolation_level=None)
    conn.execute('PRAGMA journal_mode=WAL')
    return conn


def get_target_races(conn, years=None, min_horses=3):
    """Return list of (race_id, race_date, course, surface, distance, race_class, n)."""
    placeholders = ','.join('?' * len(JRA_COURSES))
    query = f'''
        SELECT race_id, race_date, course, surface, distance, race_class,
               COUNT(*) AS n
        FROM horse_data_dtl
        WHERE course IN ({placeholders})
          AND race_class IS NOT NULL
          AND finish_position IS NOT NULL
        GROUP BY race_id
        HAVING n >= ?
        ORDER BY race_date
    '''
    rows = conn.execute(query, (*JRA_COURSES, min_horses)).fetchall()
    if years:
        cutoff = (datetime.now() - timedelta(days=years * 365)).strftime('%Y/%m/%d')
        rows = [r for r in rows if r[1] and r[1] >= cutoff]
    return rows


def get_race_entries(conn, race_id):
    cur = conn.execute(
        '''SELECT horse_id, gate, horse_number, field_size, finish_position,
                  horse_weight
           FROM horse_data_dtl WHERE race_id = ? ORDER BY horse_number''',
        (race_id,),
    )
    columns = [d[0] for d in cur.description]
    return [dict(zip(columns, row)) for row in cur.fetchall()]


def get_horse_history(conn, horse_id):
    cur = conn.execute(
        'SELECT * FROM horse_data_dtl WHERE horse_id = ?',
        (horse_id,),
    )
    columns = [d[0] for d in cur.description]
    return [dict(zip(columns, row)) for row in cur.fetchall()]


def normalize_course(course):
    return re.sub(r'[0-9]', '', course) if course else course


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--years', type=int, default=0,
                        help='limit to last N years (0 = all)')
    parser.add_argument('--out', default='dataset_v2.pkl')
    parser.add_argument('--min-horses', type=int, default=3)
    parser.add_argument('--limit-races', type=int, default=0,
                        help='process at most N races (for smoke tests)')
    parser.add_argument('--surface', default=None,
                        help="only build races on this surface (e.g. 'ダート')")
    parser.add_argument('--division', default=None,
                        help="only build races in this division (e.g. 'maiden')")
    args = parser.parse_args()

    conn = get_connection()
    races = get_target_races(conn, years=args.years or None,
                             min_horses=args.min_horses)
    if args.limit_races:
        races = races[:args.limit_races]
    print(f'Target races: {len(races)}')

    race_name_map = {
        rid: name
        for rid, name in conn.execute(
            'SELECT race_id, race_name FROM race_master'
        )
    }

    history_cache = {}
    samples = []
    skipped = defaultdict(int)
    t0 = time.time()

    for i, race in enumerate(races, 1):
        (race_id, race_date, course, surface, distance,
         race_class_raw, n_horses) = race
        parsed_date = parse_date(race_date)
        if parsed_date is None:
            skipped['bad_date'] += 1
            continue
        try:
            race_class = int(race_class_raw)
        except (TypeError, ValueError):
            skipped['bad_class'] += 1
            continue
        if not 0 <= race_class <= 9:
            skipped['class_range'] += 1
            continue
        division = division_of(race_class)
        if division is None:
            skipped['no_division'] += 1
            continue
        if args.division and division != args.division:
            skipped['division_filter'] += 1
            continue
        if args.surface and surface != args.surface:
            skipped['surface_filter'] += 1
            continue

        course_norm = normalize_course(course)
        entries = get_race_entries(conn, race_id)
        field_size = max(
            (e.get('field_size') or 0 for e in entries),
            default=len(entries),
        ) or len(entries)

        race_entries = []
        for entry in entries:
            horse_id = entry.get('horse_id')
            finish = entry.get('finish_position')
            if horse_id is None or finish is None:
                skipped['no_finish'] += 1
                continue
            if horse_id not in history_cache:
                history_cache[horse_id] = get_horse_history(conn, horse_id)
            history = [
                r for r in history_cache[horse_id]
                if r.get('race_id') != race_id
            ]
            features = calculate_horse_features(
                horse_id,
                history,
                parsed_date,
                distance,
                surface,
                course_norm,
                race_class,
                target_gate=entry.get('gate'),
                target_field_size=field_size,
                target_horse_weight=entry.get('horse_weight'),
                field_gates=[e.get('gate') for e in entries],
                target_race_name=race_name_map.get(str(race_id)),
            )
            race_entries.append((entry, features, finish))
        from features.field_compare import add_field_compare_features
        add_field_compare_features([f for _, f, _ in race_entries])
        for entry, features, finish in race_entries:
            samples.append({
                'features': features,
                'target_top3': int(finish <= 3),
                'target_win': int(finish == 1),
                'race_id': str(race_id),
                'race_date': parsed_date.strftime('%Y/%m/%d'),
                'horse_id': str(entry.get('horse_id')),
                'division': division,
                'course': course_norm,
                'surface': surface,
                'distance': distance,
                'race_class': race_class,
            })

        if i % 500 == 0:
            elapsed = time.time() - t0
            print(f'  {i}/{len(races)} races, {len(samples)} samples, '
                  f'{elapsed:.0f}s', flush=True)

    conn.close()

    from collections import Counter
    div_counts = Counter(s['division'] for s in samples)
    dataset = {
        'samples': samples,
        'meta': {
            'built_at': datetime.now().isoformat(),
            'races': len(races),
            'samples': len(samples),
            'division_counts': dict(div_counts),
            'skipped': dict(skipped),
            'years': args.years or None,
        },
    }
    with open(args.out, 'wb') as f:
        pickle.dump(dataset, f, protocol=pickle.HIGHEST_PROTOCOL)
    print(f'Saved {len(samples)} samples to {args.out}')
    print(f'Division counts: {dict(div_counts)}')
    print(f'Skipped: {dict(skipped)}')
    print(f'Elapsed: {time.time() - t0:.0f}s')


if __name__ == '__main__':
    main()
