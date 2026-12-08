"""Fetch netkeiba DB result pages and backfill horse_data_dtl.bikou.

Target set: races that are the immediate previous start of any runner in
a dirt maiden race (surface='ダート', race_class 0/1) — the 'prev race'
whose 備考 (出遅れ etc.) matters for longshot-pattern analysis.

Fetches https://db.netkeiba.com/race/{race_id}/ (contains race_table_01
with the 備考 column), parses with race_page_parser, updates bikou.
Resumable: races are skipped when every runner already has bikou.

Usage:
    python fetch_bikou.py [--limit N] [--delay 0.4]
"""

import argparse
import sqlite3
import time
import urllib.request
from collections import defaultdict

from race_page_parser import parse_race_page

DB = 'horse_analysis.db'
UA = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'}


def dirt_maiden_prev_race_ids(conn):
    dm = {
        str(r[0])
        for r in conn.execute(
            "SELECT DISTINCT race_id FROM horse_data_dtl "
            "WHERE surface='ダート' AND race_class IN ('0','1') "
            "AND finish_position IS NOT NULL"
        )
    }
    rows = conn.execute(
        'SELECT horse_id, race_id, race_date FROM horse_data_dtl'
    ).fetchall()
    hist = defaultdict(list)
    for h, r, d in rows:
        hist[h].append((str(d), str(r)))
    prev_ids = set()
    for races in hist.values():
        races.sort()
        for i, (_, rid) in enumerate(races):
            if rid in dm and i > 0:
                prev_ids.add(races[i - 1][1])
    return prev_ids


def races_with_full_bikou(conn):
    """race_ids where every dtl row already has bikou."""
    done = set()
    for rid, total, filled in conn.execute(
        'SELECT CAST(race_id AS TEXT), COUNT(*), '
        "SUM(CASE WHEN bikou IS NOT NULL AND bikou != '' THEN 1 ELSE 0 END) "
        'FROM horse_data_dtl GROUP BY CAST(race_id AS TEXT)'
    ):
        if filled >= total:
            done.add(rid)
    return done


def fetch(url, retries=3):
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=UA)
            return urllib.request.urlopen(req, timeout=20).read().decode(
                'utf-8', 'ignore')
        except Exception:
            if attempt == retries - 1:
                raise
            time.sleep(2 * (attempt + 1))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--delay', type=float, default=0.4)
    args = ap.parse_args()

    conn = sqlite3.connect(DB)
    conn.execute('PRAGMA journal_mode=WAL')

    targets = sorted(dirt_maiden_prev_race_ids(conn))
    done = races_with_full_bikou(conn)
    todo = [r for r in targets if r not in done]
    print(f'target prev races: {len(targets)}, already done: {len(done)}, '
          f'todo: {len(todo)}')
    if args.limit:
        todo = todo[:args.limit]

    ok = fail = updated = 0
    t0 = time.time()
    for i, rid in enumerate(todo, 1):
        try:
            html = fetch(f'https://db.netkeiba.com/race/{rid}/')
            parsed = parse_race_page(html, 'result')
        except Exception as e:
            fail += 1
            print(f'[{i}] {rid} FAIL {e}', flush=True)
            continue
        cur = conn.cursor()
        n = 0
        for e in parsed['entries']:
            if not e.get('bikou') or not e.get('horse_id'):
                continue
            cur.execute(
                'UPDATE horse_data_dtl SET bikou = ? '
                'WHERE horse_id = ? AND CAST(race_id AS TEXT) = ?',
                (e['bikou'], e['horse_id'], rid),
            )
            n += cur.rowcount
        conn.commit()
        updated += n
        ok += 1
        if i % 100 == 0:
            el = time.time() - t0
            print(f'[{i}/{len(todo)}] ok={ok} fail={fail} '
                  f'bikou_rows={updated} {el:.0f}s '
                  f'ETA {(len(todo)-i)*el/i:.0f}s', flush=True)
        time.sleep(args.delay)

    print(f'DONE ok={ok} fail={fail} bikou_rows_updated={updated} '
          f'elapsed={time.time()-t0:.0f}s')
    conn.close()


if __name__ == '__main__':
    main()
