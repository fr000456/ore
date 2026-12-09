import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from flask_app import app
from migrate_race_entry_db import migrate
from race_entry_storage import create_race_entry_tables, save_race_flags
from race_page_parser import parse_race_page


SHUTUBA_HTML = """
<html><title>Test race</title><body>
<table class="Shutuba_Table"><tbody><tr class="HorseList">
<td class="Waku1 Txt_C">1</td><td class="Umaban1 Txt_C">2</td>
<td class="CheckMark">--</td>
<td class="HorseInfo"><a href="/horse/2024100001/">テスト馬</a></td>
<td class="Barei Txt_C">牡3</td><td class="Txt_C">56.0</td>
<td class="Jockey"><a href="/jockey/00001/">騎手名</a></td>
</tr></tbody></table>
</body></html>
"""

RESULT_HTML = """
<html><title>Test result</title><body>
<table class="race_table_01"><tbody><tr>
<td class="txt_r">2</td><td class="w4ml">1</td><td class="txt_r">2</td>
<td class="txt_l"><a href="/horse/2024100001/">テスト馬</a></td>
<td class="txt_c">牡3</td><td class="txt_c">56</td>
<td class="txt_l">騎手名</td>
</tr></tbody></table>
</body></html>
"""


class RaceEntryStorageTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temporary_directory.name) / "analysis.db"
        self.connection = sqlite3.connect(
            self.database_path, isolation_level=None
        )
        self.connection.execute("PRAGMA foreign_keys = ON")
        create_race_entry_tables(self.connection)
        self.client = app.test_client()
        self.race = {
            "race_id": "202611010101",
            "race_date": "2026/11/01",
            "course": "東京",
            "surface": "芝",
            "distance": 1600,
            "race_class": "3",
            "declared_field_size": 1,
            "race_name": "テストレース",
        }

    def tearDown(self):
        self.connection.close()
        self.temporary_directory.cleanup()

    def _post(self, page_type="shutuba", html=SHUTUBA_HTML, **extra):
        payload = {
            "race": self.race,
            "page_type": page_type,
            "fetched_at": "2026-11-06T00:00:00+00:00",
            "source_url": "https://example.test/race",
            "html": html,
        }
        payload.update(extra)
        with patch("flask_app.get_analysis_connection") as get_connection:
            get_connection.return_value = sqlite3.connect(
                self.database_path, isolation_level=None
            )
            response = self.client.post("/save_race", json=payload)
        return response

    def test_api_saves_race_entries_and_snapshot(self):
        response = self._post()
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual(response.get_json()["entry_count"], 1)

        race = self.connection.execute(
            "SELECT race_id, declared_field_size FROM race_master"
        ).fetchone()
        entry = self.connection.execute(
            """
            SELECT horse_number, horse_id, horse_name, gate, jockey,
                   carried_weight, finish_position
            FROM race_entry
            """
        ).fetchone()
        snapshot = self.connection.execute(
            """
            SELECT page_type, source_url, html_body, entries_json
            FROM race_entry_snapshot
            """
        ).fetchone()
        self.assertEqual(race, ("202611010101", 1))
        self.assertEqual(
            entry,
            (2, "2024100001", "テスト馬", 1, "騎手名", 56.0, None),
        )
        self.assertEqual(snapshot[0:3], (
            "shutuba",
            "https://example.test/race",
            SHUTUBA_HTML,
        ))
        self.assertEqual(json.loads(snapshot[3])[0]["horse_id"], "2024100001")

    def test_race_flags_report_missing_race_entry_record(self):
        save_race_flags(
            self.connection,
            [{
                "race_id": self.race["race_id"],
                "mares_only": 0,
                "acceleration_lap": 0,
            }],
            force=True,
        )

        with patch("flask_app.get_analysis_connection") as get_connection:
            get_connection.return_value = sqlite3.connect(
                self.database_path, isolation_level=None
            )
            response = self.client.get(
                f"/race_flags?race_id={self.race['race_id']}"
            )

        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual(
            response.get_json()["flags"][self.race["race_id"]],
            {
                "mares_only": 0,
                "acceleration_lap": 0,
                "has_race_entry": False,
            },
        )

    def test_result_pages_store_only_numeric_finish_and_keep_each_snapshot(self):
        first = self._post(
            page_type="result",
            html=RESULT_HTML,
            snapshot_id="retryable-snapshot",
        )
        retry = self._post(
            page_type="result",
            html=RESULT_HTML,
            snapshot_id="retryable-snapshot",
        )
        self.assertEqual(first.status_code, 200)
        self.assertEqual(retry.status_code, 200)
        self.assertEqual(
            self.connection.execute(
                "SELECT finish_position FROM race_entry"
            ).fetchone()[0],
            2,
        )
        self.assertEqual(
            self.connection.execute(
                "SELECT COUNT(*) FROM race_entry_snapshot"
            ).fetchone()[0],
            1,
        )

        nonnumeric = RESULT_HTML.replace(">2</td>", ">中</td>", 1)
        response = self._post(page_type="result", html=nonnumeric)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            self.connection.execute(
                "SELECT finish_position FROM race_entry"
            ).fetchone()[0],
            2,
        )
        self.assertEqual(
            self.connection.execute(
                "SELECT COUNT(*) FROM race_entry_snapshot"
            ).fetchone()[0],
            2,
        )

    def test_result_page_accepts_hk_race_id(self):
        response = self._post(
            page_type="result",
            html=RESULT_HTML,
            race={**self.race, "race_id": "2025H1020105"},
        )

        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual(
            self.connection.execute(
                "SELECT race_id FROM race_master"
            ).fetchone()[0],
            "2025H1020105",
        )

    def test_race_entries_accepts_hk_race_id(self):
        self.connection.execute(
            """
            CREATE TABLE horse_data_dtl (
                race_id INTEGER NOT NULL,
                horse_id TEXT,
                horse_number INTEGER,
                gate INTEGER,
                finish_position INTEGER
            )
            """
        )
        self.connection.executemany(
            """
            INSERT INTO horse_data_dtl
                (race_id, horse_id, horse_number, gate, finish_position)
            VALUES (?, ?, ?, ?, ?)
            """,
            [
                ("2024H1120805", "000a02487d", 1, None, 1),
                ("2024H1120805", "000a01fd92", 12, None, 2),
            ],
        )

        with patch("flask_app.get_analysis_connection") as get_connection:
            get_connection.return_value = sqlite3.connect(
                self.database_path, isolation_level=None
            )
            response = self.client.get("/race_entries/2024H1120805")

        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual(
            [entry["horse_id"] for entry in response.get_json()],
            ["000a02487d", "000a01fd92"],
        )

    def test_race_flags_read_write_and_preserve_known_values(self):
        race_id = self.race["race_id"]
        with patch("flask_app.get_analysis_connection") as get_connection:
            get_connection.return_value = sqlite3.connect(
                self.database_path, isolation_level=None
            )
            response = self.client.get(f"/race_flags?race_id={race_id}")
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual(
            response.get_json()["flags"][race_id],
            {
                "mares_only": None,
                "acceleration_lap": None,
                "has_race_entry": False,
            },
        )

        with patch("flask_app.get_analysis_connection") as get_connection:
            get_connection.return_value = sqlite3.connect(
                self.database_path, isolation_level=None
            )
            response = self.client.post(
                "/race_flags",
                json={
                    "race_flags": [{
                        "race_id": race_id,
                        "mares_only": True,
                        "acceleration_lap": 0,
                    }]
                },
            )
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual(response.get_json()["saved_count"], 1)

        with patch("flask_app.get_analysis_connection") as get_connection:
            get_connection.return_value = sqlite3.connect(
                self.database_path, isolation_level=None
            )
            response = self.client.post(
                "/race_flags",
                json={
                    "race_flags": [{
                        "race_id": race_id,
                        "mares_only": None,
                        "acceleration_lap": 1,
                    }]
                },
            )
        self.assertEqual(response.status_code, 200, response.get_json())

        with patch("flask_app.get_analysis_connection") as get_connection:
            get_connection.return_value = sqlite3.connect(
                self.database_path, isolation_level=None
            )
            response = self.client.get(f"/race_flags?race_id={race_id}")
        self.assertEqual(
            response.get_json()["flags"][race_id],
            {
                "mares_only": 1,
                "acceleration_lap": 0,
                "has_race_entry": False,
            },
        )

        with patch("flask_app.get_analysis_connection") as get_connection:
            get_connection.return_value = sqlite3.connect(
                self.database_path, isolation_level=None
            )
            response = self.client.post(
                "/race_flags",
                json={
                    "force": True,
                    "race_flags": [{
                        "race_id": race_id,
                        "mares_only": 0,
                        "acceleration_lap": 1,
                    }]
                },
            )
        self.assertEqual(response.status_code, 200, response.get_json())

        with patch("flask_app.get_analysis_connection") as get_connection:
            get_connection.return_value = sqlite3.connect(
                self.database_path, isolation_level=None
            )
            response = self.client.get(f"/race_flags?race_id={race_id}")
        self.assertEqual(
            response.get_json()["flags"][race_id],
            {
                "mares_only": 0,
                "acceleration_lap": 1,
                "has_race_entry": False,
            },
        )

        with patch("flask_app.get_analysis_connection") as get_connection:
            get_connection.return_value = sqlite3.connect(
                self.database_path, isolation_level=None
            )
            response = self.client.post(
                "/race_flags",
                json={
                    "force": True,
                    "race_flags": [{
                        "race_id": race_id,
                        "mares_only": 0,
                        "acceleration_lap": None,
                    }]
                },
            )
        self.assertEqual(response.status_code, 200, response.get_json())
        with patch("flask_app.get_analysis_connection") as get_connection:
            get_connection.return_value = sqlite3.connect(
                self.database_path, isolation_level=None
            )
            response = self.client.get(f"/race_flags?race_id={race_id}")
        self.assertEqual(
            response.get_json()["flags"][race_id],
            {
                "mares_only": 0,
                "acceleration_lap": None,
                "has_race_entry": False,
            },
        )

    def test_race_flags_reject_invalid_values(self):
        with patch("flask_app.get_analysis_connection") as get_connection:
            get_connection.return_value = sqlite3.connect(
                self.database_path, isolation_level=None
            )
            response = self.client.post(
                "/race_flags",
                json={
                    "race_flags": [{
                        "race_id": self.race["race_id"],
                        "mares_only": 2,
                        "acceleration_lap": 0,
                    }]
                },
            )
        self.assertEqual(response.status_code, 400, response.get_json())

    def test_null_values_do_not_replace_existing_entry_data(self):
        response = self._post(page_type="result", html=RESULT_HTML)
        self.assertEqual(response.status_code, 200)

        sparse_html = """
        <table class="Shutuba_Table"><tr class="HorseList">
        <td>1</td><td>2</td><td>--</td><td>テスト馬</td>
        </tr></table>
        """
        response = self._post(
            page_type="shutuba",
            html=sparse_html,
            race={"race_id": self.race["race_id"]},
        )
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual(
            self.connection.execute(
                """
                SELECT horse_id, horse_name, gate, jockey, carried_weight,
                       finish_position
                FROM race_entry
                """
            ).fetchone(),
            ("2024100001", "テスト馬", 1, "騎手名", 56.0, 2),
        )
        self.assertEqual(
            self.connection.execute(
                "SELECT race_name, declared_field_size FROM race_master"
            ).fetchone(),
            ("テストレース", 1),
        )

    def test_parser_keeps_horse_without_profile_link_and_rejects_bad_rows(self):
        html = SHUTUBA_HTML.replace(
            '<a href="/horse/2024100001/">テスト馬</a>', "テスト馬"
        )
        parsed = parse_race_page(html, "shutuba")
        self.assertEqual(parsed["entries"][0]["horse_id"], None)
        self.assertEqual(parsed["entries"][0]["horse_name"], "テスト馬")

        response = self._post(page_type="other")
        self.assertEqual(response.status_code, 400)

    def test_migration_backs_up_before_adding_only_new_tables(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "existing.db"
            connection = sqlite3.connect(database)
            connection.execute("CREATE TABLE legacy (id INTEGER PRIMARY KEY)")
            connection.execute("INSERT INTO legacy VALUES (1)")
            connection.commit()
            connection.close()

            backup = migrate(database)

            self.assertTrue(backup.is_file())
            backup_connection = sqlite3.connect(backup)
            try:
                self.assertEqual(
                    backup_connection.execute(
                        "SELECT COUNT(*) FROM legacy"
                    ).fetchone()[0],
                    1,
                )
                self.assertIsNone(
                    backup_connection.execute(
                        """
                        SELECT name FROM sqlite_master
                        WHERE type = 'table' AND name = 'race_master'
                        """
                    ).fetchone()
                )
            finally:
                backup_connection.close()
            migrated_connection = sqlite3.connect(database)
            try:
                self.assertEqual(
                    migrated_connection.execute(
                        "SELECT COUNT(*) FROM legacy"
                    ).fetchone()[0],
                    1,
                )
                self.assertEqual(
                    {
                        row[0]
                        for row in migrated_connection.execute(
                            """
                            SELECT name FROM sqlite_master
                            WHERE type = 'table'
                            """
                        )
                    },
                    {"legacy", "race_master", "race_entry", "race_entry_snapshot"},
                )
            finally:
                migrated_connection.close()

    def test_migration_adds_flags_to_existing_race_master(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "existing.db"
            connection = sqlite3.connect(database)
            connection.execute(
                """
                CREATE TABLE race_master (
                    race_id TEXT PRIMARY KEY NOT NULL,
                    race_date TEXT,
                    course TEXT,
                    surface TEXT,
                    distance INTEGER,
                    race_class TEXT,
                    declared_field_size INTEGER,
                    race_name TEXT,
                    race_status TEXT,
                    first_seen_at TEXT NOT NULL,
                    last_seen_at TEXT NOT NULL
                )
                """
            )
            connection.execute(
                """
                INSERT INTO race_master (race_id, first_seen_at, last_seen_at)
                VALUES ('202611010101', 'first', 'last')
                """
            )
            connection.commit()
            connection.close()

            backup = migrate(database)

            old_connection = sqlite3.connect(backup)
            try:
                old_columns = {
                    row[1]
                    for row in old_connection.execute("PRAGMA table_info(race_master)")
                }
                self.assertNotIn("mares_only", old_columns)
                self.assertNotIn("acceleration_lap", old_columns)
            finally:
                old_connection.close()

            migrated_connection = sqlite3.connect(database)
            try:
                columns = {
                    row[1]
                    for row in migrated_connection.execute(
                        "PRAGMA table_info(race_master)"
                    )
                }
                self.assertIn("mares_only", columns)
                self.assertIn("acceleration_lap", columns)
                self.assertEqual(
                    migrated_connection.execute(
                        """
                        SELECT mares_only, acceleration_lap
                        FROM race_master WHERE race_id = '202611010101'
                        """
                    ).fetchone(),
                    (None, None),
                )
            finally:
                migrated_connection.close()


if __name__ == "__main__":
    unittest.main()
