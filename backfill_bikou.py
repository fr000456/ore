"""Backfill horse_data_dtl.bikou from stored result-page HTML snapshots.

Re-parses race_entry_snapshot.html_body (page_type='result') with the
updated race_page_parser and writes the 備考 text into horse_data_dtl.

Usage:
    python backfill_bikou.py [--db horse_analysis.db]
"""

import argparse
import sqlite3

from race_page_parser import parse_race_page


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--db', default='horse_analysis.db')
    args = parser.parse_args()

    conn = sqlite3.connect(args.db)
    conn.execute('PRAGMA journal_mode=WAL')

    snapshots = conn.execute(
        "SELECT race_id, html_body FROM race_entry_snapshot "
        "WHERE page_type = 'result'"
    ).fetchall()
    print(f'{len(snapshots)} result snapshots')

    updated_rows = 0
    races_ok = 0
    races_fail = 0
    for race_id, html in snapshots:
        try:
            parsed = parse_race_page(html, 'result')
        except Exception as e:
            races_fail += 1
            print(f'  race {race_id}: parse failed: {e}')
            continue
        entries = [e for e in parsed['entries'] if e.get('bikou')]
        if not entries:
            races_ok += 1
            continue
        cur = conn.cursor()
        for e in entries:
            # dtl.race_id may be stored as INTEGER; match on str() comparison
            cur.execute(
                'UPDATE horse_data_dtl SET bikou = ? '
                'WHERE horse_id = ? AND CAST(race_id AS TEXT) = ?',
                (e['bikou'], e['horse_id'], str(race_id)),
            )
            updated_rows += cur.rowcount
        races_ok += 1
    conn.commit()

    total = conn.execute(
        "SELECT COUNT(*) FROM horse_data_dtl WHERE bikou IS NOT NULL AND bikou != ''"
    ).fetchone()[0]
    print(f'races parsed: {races_ok}, failed: {races_fail}')
    print(f'rows updated: {updated_rows}')
    print(f'total bikou rows in dtl: {total}')
    conn.close()


if __name__ == '__main__':
    main()
