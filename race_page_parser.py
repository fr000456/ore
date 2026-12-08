"""Parsers for race-entry information in netkeiba shutuba and result pages."""

import re

from bs4 import BeautifulSoup


HORSE_ID_PATTERN = re.compile(r"/horse/([A-Za-z0-9-]+)")
INTEGER_PATTERN = re.compile(r"^\d+$")
DECIMAL_PATTERN = re.compile(r"^\d+(?:\.\d+)?$")


def _text(element):
    return element.get_text(" ", strip=True) if element else ""


def _integer(value):
    value = value.strip()
    return int(value) if INTEGER_PATTERN.fullmatch(value) else None


def _weight(value):
    value = value.strip()
    return float(value) if DECIMAL_PATTERN.fullmatch(value) else None


def _horse_link(row):
    for link in row.select("a[href]"):
        match = HORSE_ID_PATTERN.search(link.get("href", ""))
        if match:
            return link, match.group(1)
    return None, None


def _shutuba_entries(soup):
    table = soup.select_one("table.Shutuba_Table")
    if table is None:
        raise ValueError("shutuba table table.Shutuba_Table was not found")

    entries = []
    rows = table.select("tr.HorseList")
    if not rows:
        rows = [r for r in table.select("tr") if _horse_link(r)[0] is not None]

    for row in rows:
        horse_link, horse_id = _horse_link(row)

        # 1. 馬番の取得: class*="Umaban" を優先、なければセル走査で判定
        umaban_cell = row.select_one('td[class*="Umaban"]')
        horse_number = _integer(_text(umaban_cell)) if umaban_cell else None

        # 2. 枠番の取得: class*="Waku" を優先
        waku_cell = row.select_one('td[class*="Waku"]')
        gate = _integer(_text(waku_cell)) if waku_cell else None

        # フォールバック: セルから数値を順に探索
        cells = row.find_all(["td", "th"], recursive=False)
        if horse_number is None and len(cells) >= 2:
            num_cells = []
            for c in cells:
                val = _integer(_text(c))
                if val is not None and 1 <= val <= 30:
                    num_cells.append(val)
            if len(num_cells) == 1:
                horse_number = num_cells[0]
            elif len(num_cells) >= 2:
                if gate is None:
                    gate = num_cells[0]
                horse_number = num_cells[1]

        if horse_number is None:
            continue

        # 馬名の取得
        horse_name = _text(horse_link)
        if not horse_name:
            name_cell = row.select_one(".HorseName, .HorseInfo")
            horse_name = _text(name_cell) or (_text(cells[3]) if len(cells) > 3 else "")
        if not horse_name:
            continue

        jockey_cell = row.select_one("td.Jockey")
        weight_cell = row.select_one("td.Barei + td")
        if not weight_cell:
            weight_cell = row.select_one('td[class*="Weight"]')

        entries.append({
            "horse_number": horse_number,
            "horse_id": horse_id,
            "horse_name": horse_name,
            "gate": gate,
            "jockey": _text(jockey_cell) or None,
            "carried_weight": _weight(_text(weight_cell)) if weight_cell else None,
            "finish_position": None,
        })

    return table, entries


def _margin(value):
    if not value:
        return None
    v = value.strip().replace("-", "")
    try:
        return float(v)
    except ValueError:
        return None


def _horse_weight(value):
    if not value:
        return None
    m = re.match(r"^(\d+)", value.strip())
    return int(m.group(1)) if m else None


def _extract_track_condition(soup):
    intro = soup.select_one(".data_intro")
    if intro:
        text = _text(intro)
        m = re.search(r"(芝|ダ|障)[^0-9]*?:\s*(良|稍重|稍|重|不良|不)", text)
        if m:
            cond = m.group(2)
            return "稍" if cond == "稍重" else ("不" if cond == "不良" else cond)

    # メインサイト結果ページ: .RaceData01 内の馬場状態表記
    race_data = soup.select_one(".RaceData01")
    if race_data:
        for el in race_data.find_all(True):
            t = _text(el)
            if t in ("良", "稍重", "稍", "重", "不良", "不"):
                return "稍" if t == "稍重" else ("不" if t == "不良" else t)
        m = re.search(r"(?:^|[\s/])（良|稍重|稍|重|不良|不）(?=[\s/]|$)", _text(race_data))
        if m:
            cond = m.group(1)
            return "稍" if cond == "稍重" else ("不" if cond == "不良" else cond)
    return None


# db版(race_table_01)とメインサイト版(RaceTable01)でヘッダー表記が異なるため、
# 代表的な表記をcanonical名に正規化する
_RESULT_HEADER_ALIASES = {
    "着順": "着順",
    "枠": "枠番",
    "枠番": "枠番",
    "馬番": "馬番",
    "馬名": "馬名",
    "斤量": "斤量",
    "騎手": "騎手",
    "タイム": "タイム",
    "着差": "着差",
    "通過": "通過",
    "コーナー通過順": "通過",
    "上り": "上り",
    "後3F": "上り",
    "後3ハロン": "上り",
    "人気": "人気",
    "備考": "備考",
}


_TRAINER_CELL_PATTERN = re.compile(r"^\[(東|西|中|栗|美|外)\]")


def _bikou_text(cell):
    """備考セルのテキストを返す。列ズレで調教師名([東]等)が入った場合はNone。"""
    text = _text(cell) if cell is not None else ""
    if not text or _TRAINER_CELL_PATTERN.match(text):
        return None
    return text


def _result_entries(soup):
    table = soup.select_one("table.race_table_01") or soup.select_one(
        "table.RaceTable01"
    )
    if table is None:
        raise ValueError(
            "result table (race_table_01 / RaceTable01) was not found"
        )

    track_cond = _extract_track_condition(soup)

    # ヘッダー行から列indexを特定する。
    # 「その後」列やタイム指数列(通常/マスター)の展開状態で列位置が
    # 変わるため、固定indexではなくヘッダー文字列で対応付ける。
    col_index = {}
    for tr in table.select("tr"):
        header_cells = tr.find_all(["th", "td"], recursive=False)
        header_texts = [_text(c).replace(" ", "") for c in header_cells]
        canonical = [_RESULT_HEADER_ALIASES.get(t) for t in header_texts]
        if "馬番" in canonical and "着順" in canonical:
            for pos, label in enumerate(canonical):
                if label and label not in col_index:
                    col_index[label] = pos
            for pos, t in enumerate(header_texts):
                if t.startswith("馬体重") and "馬体重" not in col_index:
                    col_index["馬体重"] = pos
            break

    # ヘッダーが取れない場合のフォールバック。
    # db版は「その後」・タイム指数列の有無で列位置が変わるため行の
    # セル数で判定し、メインサイト版は独自レイアウトを使う。
    is_main_table = "RaceTable01" in (table.get("class") or [])
    max_cells = max(
        (len(r.find_all(["td", "th"], recursive=False)) for r in table.select("tr")),
        default=0,
    )
    if is_main_table:
        # 着順/枠/馬番/馬名/性齢/斤量/騎手/タイム/着差/人気/単勝オッズ/後3F/通過順/厩舎/馬体重
        fallback_index = {
            "着順": 0, "枠番": 1, "馬番": 2, "馬名": 3, "斤量": 5,
            "騎手": 6, "タイム": 7, "着差": 8, "人気": 9,
            "通過": 12, "上り": 11, "馬体重": 14,
        }
    elif max_cells >= 18:
        fallback_index = {
            "着順": 0, "枠番": 1, "馬番": 2, "馬名": 3, "斤量": 6,
            "騎手": 7, "タイム": 8, "着差": 9, "通過": 15, "上り": 16,
            "人気": 18, "馬体重": 19,
        }
    else:
        fallback_index = {
            "着順": 0, "枠番": 1, "馬番": 2, "馬名": 3, "斤量": 5,
            "騎手": 6, "タイム": 7, "着差": 8, "通過": 10, "上り": 11,
            "人気": 13, "馬体重": 14,
        }

    # ヘッダー行が見つかった場合はそれを正とし、存在しない列は
    # フォールバックindexに逃がさない（別レイアウトで誤読するため）
    header_found = bool(col_index)

    def cell_at(cells, label):
        idx = col_index.get(label) if header_found else fallback_index.get(label)
        if idx is None or idx >= len(cells):
            return None
        return cells[idx]

    def cell_text(cells, label):
        cell = cell_at(cells, label)
        return _text(cell) if cell is not None else ""

    entries = []
    for row in table.select("tr"):
        horse_link, horse_id = _horse_link(row)
        cells = row.find_all(["td", "th"], recursive=False)
        if len(cells) < 4:
            continue
        horse_number = _integer(cell_text(cells, "馬番"))
        if horse_number is None:
            continue
        horse_name = _text(horse_link) or cell_text(cells, "馬名")
        if not horse_name:
            continue

        last_3f_cell = cell_at(cells, "上り")
        last_3f = _weight(_text(last_3f_cell)) if last_3f_cell else None
        last_3f_rank = None
        if last_3f_cell:
            try:
                from race_metadata import get_last_3f_rank
                last_3f_rank = get_last_3f_rank(last_3f_cell)
            except Exception:
                pass

        popularity = _integer(cell_text(cells, "人気"))
        horse_weight = _horse_weight(cell_text(cells, "馬体重"))

        entries.append({
            "horse_number": horse_number,
            "horse_id": horse_id,
            "horse_name": horse_name,
            "gate": _integer(cell_text(cells, "枠番")),
            "jockey": cell_text(cells, "騎手") or None,
            "carried_weight": _weight(cell_text(cells, "斤量")),
            "finish_position": _integer(cell_text(cells, "着順")),
            "finish_time": cell_text(cells, "タイム") or None,
            "margin": _margin(cell_text(cells, "着差")),
            "passing_order": cell_text(cells, "通過") or None,
            "last_3f": last_3f,
            "last_3f_rank": last_3f_rank,
            "popularity": popularity,
            "horse_weight": horse_weight,
            "track_condition": track_cond,
            "bikou": _bikou_text(cell_at(cells, "備考")),
        })

    # メインサイト版は上り3Fセルに順位クラスが無く get_last_3f_rank が
    # 全頭4を返してしまうため、タイム値から順位を再計算する
    # (db版と同じく3位以内は実順位、それ以外は4)
    if is_main_table:
        timed = sorted(
            {e["last_3f"] for e in entries if e["last_3f"] is not None}
        )
        rank_map = {v: i + 1 for i, v in enumerate(timed)}
        for e in entries:
            if e["last_3f"] is not None:
                r = rank_map[e["last_3f"]]
                e["last_3f_rank"] = r if r <= 3 else 4

    return table, entries


def parse_race_page(html, page_type):
    """Parse horse rows from a page; status text is retained only in the HTML."""
    if not isinstance(html, str) or not html.strip():
        raise ValueError("html must be a non-empty string")
    soup = BeautifulSoup(html, "html.parser")
    if page_type == "shutuba":
        table, entries = _shutuba_entries(soup)
    elif page_type == "result":
        table, entries = _result_entries(soup)
    else:
        raise ValueError("page_type must be 'shutuba' or 'result'")

    if not entries:
        raise ValueError(f"{page_type} page contained no horse rows")
    if any(entry["horse_number"] is None for entry in entries):
        raise ValueError(f"{page_type} page contained a row without a horse number")
    horse_numbers = [entry["horse_number"] for entry in entries]
    if len(horse_numbers) != len(set(horse_numbers)):
        raise ValueError(f"{page_type} page contained duplicate horse numbers")

    return {
        "entries": entries,
        "page_title": _text(soup.title),
        "table_class": table.get("class", []),
    }
