"""Backfill horse_data_dtl.bikou from stored horse-profile HTML.

horse_html.db stores gzipped+base64 db.netkeiba.com horse pages whose
past-results table (table.db_h_race_results) includes a 備考 column
(出遅れ, S不利, etc.) that result-page scraping did not capture.

Parses every stored profile, extracts (horse_id, race_id, bikou) and
updates horse_data_dtl. Resumable by nature (UPDATE only).

Usage:
    python backfill_bikou_from_profiles.py [--limit N]
"""

import argparse
import base64
import gzip
import re
import sqlite3

from bs4 import BeautifulSoup

RACE_ID_RE = re.compile(r'/race/(\d{12})')


def decode_html(b64):
    try:
        return gzip.decompress(base64.b64decode(b64)).decode('utf-8', 'ignore')
    except Exception:
        return None


def parse_profile_results(html):
    """Yield (race_id, bikou) for each past-result row."""
    soup = BeautifulSoup(html, 'html.parser')
    for table in soup.select('table.db_h_race_results'):
        bikou_col = None
        rows = table.find_all('tr')
        for tr in rows:
            cells = tr.find_all(['th', 'td'], recursive=False)
            texts = [c.get_text(' ', strip=True).replace(' ', '') for c in cells]
            # ヘッダー行: '備考' を含み、かつ結果表らしい列を持つ。
            # 'レース名' はバリアントによりヘッダーが空なので要求しない。
            if '備考' in texts and ('人気' in texts or '着順' in texts):
                bikou_col = texts.index('備考')
                header_pos = rows.index(tr)
                break
        if bikou_col is None:
            continue
        for tr in rows[header_pos + 1:]:
            cells = tr.find_all(['td', 'th'], recursive=False)
            if len(cells) <= bikou_col:
                continue
            m = RACE_ID_RE.search(str(tr))
            if not m:
                continue
            bikou = cells[bikou_col].get_text(' ', strip=True) or None
            yield m.group(1), bikou


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--db', default='horse_analysis.db')
    ap.add_argument('--html-db', default='horse_html.db')
    args = ap.parse_args()

    html_con = sqlite3.connect(args.html_db)
    ana_con = sqlite3.connect(args.db)
    ana_con.execute('PRAGMA journal_mode=WAL')

    q = 'SELECT horse_id, html FROM horse_html'
    if args.limit:
        q += f' LIMIT {args.limit}'
    rows = html_con.execute(q).fetchall()
    print(f'{len(rows)} profiles')

    parsed_rows = updated = skipped = 0
    for i, (horse_id, blob) in enumerate(rows, 1):
        html = decode_html(blob)
        if not html:
            skipped += 1
            continue
        cur = ana_con.cursor()
        n = 0
        for race_id, bikou in parse_profile_results(html):
            if not bikou:
                continue
            parsed_rows += 1
            cur.execute(
                'UPDATE horse_data_dtl SET bikou = ? '
                'WHERE horse_id = ? AND CAST(race_id AS TEXT) = ?',
                (bikou, horse_id, race_id),
            )
            n += cur.rowcount
        updated += n
        if i % 1000 == 0:
            ana_con.commit()
            print(f'[{i}/{len(rows)}] parsed={parsed_rows} updated={updated}',
                  flush=True)
    ana_con.commit()

    total = ana_con.execute(
        "SELECT COUNT(*) FROM horse_data_dtl WHERE bikou IS NOT NULL AND bikou != ''"
    ).fetchone()[0]
    print(f'DONE profiles={len(rows)} skipped={skipped} '
          f'bikou_cells={parsed_rows} rows_updated={updated} '
          f'total_bikou_in_dtl={total}')


if __name__ == '__main__':
    main()
