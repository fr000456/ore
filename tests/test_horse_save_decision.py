import sqlite3
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from flask_app import app


class HorseSaveDecisionTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.analysis_database = Path(self.temporary_directory.name) / "analysis.db"
        connection = sqlite3.connect(self.analysis_database)
        connection.execute(
            "CREATE TABLE horse_data_dtl (horse_id TEXT, race_id TEXT)"
        )
        connection.execute(
            "INSERT INTO horse_data_dtl (horse_id, race_id) VALUES (?, ?)",
            ("2024100001", "202611010101"),
        )
        connection.commit()
        connection.close()
        self.client = app.test_client()

    def tearDown(self):
        self.temporary_directory.cleanup()

    def test_save_reports_when_race_count_makes_update_unnecessary(self):
        html = """
        <html><title>Test horse</title><body>
        <table class="db_h_race_results">
          <thead><tr><th>日付</th></tr></thead>
          <tbody><tr><td>2026/11/01</td></tr></tbody>
        </table>
        </body></html>
        """

        @contextmanager
        def analysis_connection():
            connection = sqlite3.connect(self.analysis_database)
            try:
                yield connection
            finally:
                connection.close()

        with patch("flask_app.get_analysis_connection", analysis_connection):
            response = self.client.post(
                "/save",
                json={"horseId": "2024100001", "html": html},
            )

        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertTrue(response.get_json()["skipped"])


if __name__ == "__main__":
    unittest.main()
