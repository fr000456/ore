"""horse_data_dtl にある class>=7(重賞)レースのうち race_master に
名前が無いものについて、netkeiba結果ページからレース名を取得して
race_master を補完するバッチスクリプト。

- メタデータ(race_date/course/surface/distance/race_class)は dtl から採用
- 名前は db.netkeiba.com 優先、未反映(1970ページ)なら race.netkeiba.com にフォールバック
- 冪等: 既に race_master にある race_id はスキップ
"""

import re
import sqlite3
import sys
import time
import urllib.request
from datetime import datetime, timezone

DB_PATH = 'horse_analysis.db'
UA = {'User-Agent': 'Mozilla/5.0'}
SLEEP_SEC = 0.35


def fetch(url):
    req = urllib.request.Request(url, headers=UA)
    return urllib.request.urlopen(req, timeout=30).read().decode(
        'utf-8', errors='replace'
    )


def extract_name_db(html):
    """db版結果ページの .data_intro h1 からレース名を取る。"""
    if '1970年01月01日' in html:
        return None
    m = re.search(
        r'class="data_intro"[^>]*>.*?<h1[^>]*>(.*?)</h1>', html, re.S
    )
    if not m:
        return None
    name = re.sub(r'<[^>]+>', '', m.group(1)).strip()
    return name or None


def extract_name_main(html):
    """メインサイト結果ページの .RaceName からレース名を取る。"""
    m = re.search(
        r'class="RaceName[^"]*"[^>]*>(.*?)</(div|p|span)>', html, re.S
    )
    if not m:
        return None
    name = re.sub(r'<[^>]+>', '', m.group(1)).strip()
    return name or None


def get_name(race_id):
    try:
        html = fetch(f'https://db.netkeiba.com/race/{race_id}/')
        name = extract_name_db(html)
        if name:
            return name, 'db'
    except Exception:
        pass
    try:
        html = fetch(
            f'https://race.netkeiba.com/race/result.html?race_id={race_id}'
        )
        name = extract_name_main(html)
        if name:
            return name, 'main'
    except Exception:
        pass
    return None, None


def main():
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.execute('PRAGMA journal_mode=WAL')

    # dtlにあってrace_masterに無い class>=7 レース + メタデータ
    rows = conn.execute(
        '''
        SELECT CAST(d.race_id AS TEXT) AS rid,
               MIN(d.race_date) AS race_date,
               MIN(d.course) AS course,
               MIN(d.surface) AS surface,
               MIN(d.distance) AS distance,
               MIN(CAST(d.race_class AS TEXT)) AS race_class,
               COUNT(*) AS n
        FROM horse_data_dtl d
        LEFT JOIN race_master m ON CAST(d.race_id AS TEXT) = m.race_id
        WHERE CAST(d.race_class AS INTEGER) >= 7
          AND m.race_id IS NULL
        GROUP BY rid
        ORDER BY race_date
        '''
    ).fetchall()
    print(f'targets: {len(rows)}')

    now = datetime.now(timezone.utc).isoformat()
    done = failed = 0
    failures = []
    for i, (rid, race_date, course, surface, distance, rclass, n) in enumerate(
        rows, 1
    ):
        # 既に入っていたらスキップ(冪等)
        if conn.execute(
            'SELECT 1 FROM race_master WHERE race_id = ?', (rid,)
        ).fetchone():
            continue
        name, source = get_name(rid)
        if not name:
            failed += 1
            failures.append(rid)
            if failed <= 20 or failed % 50 == 0:
                print(f'  [{i}/{len(rows)}] FAIL {rid}')
        else:
            course_norm = re.sub(r'[0-9]', '', course or '')
            conn.execute(
                '''INSERT INTO race_master (
                    race_id, race_date, course, surface, distance,
                    race_class, declared_field_size, race_name,
                    race_status, first_seen_at, last_seen_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?)''',
                (
                    rid,
                    race_date,
                    course_norm or None,
                    surface,
                    int(distance) if distance else None,
                    str(rclass),
                    int(n),
                    name,
                    now,
                    now,
                ),
            )
            conn.commit()
            done += 1
        if i % 100 == 0:
            print(f'  [{i}/{len(rows)}] done={done} failed={failed}')
        time.sleep(SLEEP_SEC)

    print(f'finished: inserted={done} failed={failed}')
    if failures:
        with open('race_name_failures.txt', 'w', encoding='utf-8') as f:
            f.write('\n'.join(failures))
        print(f'failures written to race_name_failures.txt ({len(failures)})')
    conn.close()


if __name__ == '__main__':
    main()
