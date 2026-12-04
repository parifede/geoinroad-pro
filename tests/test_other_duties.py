import tempfile
import unittest
from pathlib import Path

from services.timelog_repository import TimelogRepository


class OtherDutiesDayTest(unittest.TestCase):
    """AA "altri adempimenti": giornata rosa, ore solo se il portale le da'."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = TimelogRepository()
        self.repo.db_path = Path(self._tmp.name) / "aa.sqlite3"
        self.repo._ensure_schema()

    def tearDown(self):
        self._tmp.cleanup()

    def test_aa_days_are_typed_with_or_without_hours(self):
        self.repo._save_snapshot_sync(
            self.repo.db_path,
            {
                "captured_at": "2026-09-30T10:00:00+00:00",
                "sync_range": {"from": "2026-09-01", "to": "2026-09-30"},
                "rows": [
                    # Con orario dal portale: ore pagate e giornata AA.
                    {"label": "Turno 08:00-15:00", "value": "7.00", "date": "2026-09-01",
                     "status": "Altri adempimenti", "work_marker": "AA"},
                    {"label": "Turno 08:00-15:00", "value": "7.00", "date": "2026-09-01",
                     "source": "geoinroad_api/planner/route"},
                    # Senza orario: nessuna ora inventata.
                    {"label": "MAR 2 Altri adempimenti (HPI7)", "value": "0",
                     "date": "2026-09-02", "status": "Altri adempimenti", "work_marker": "AA"},
                ],
            },
            account_id="acc",
        )
        daily = self.repo._fetch_period_daily_totals_sync(
            self.repo.db_path, account_id="acc", period="week", anchor_date="2026-09-01"
        )
        by_day = {item["day"]: item for item in daily}

        self.assertEqual(by_day["2026-09-01"]["status"], "adempimenti")
        self.assertAlmostEqual(by_day["2026-09-01"]["total_value"], 7.0)
        self.assertEqual(by_day["2026-09-02"]["status"], "adempimenti")
        self.assertEqual(by_day["2026-09-02"]["total_value"], 0)


    def test_portal_markers_decide_the_day_even_with_hours(self):
        self.repo._save_snapshot_sync(
            self.repo.db_path,
            {
                "captured_at": "2026-09-30T10:00:00+00:00",
                "sync_range": {"from": "2026-09-01", "to": "2026-09-30"},
                "rows": [
                    # Malattia con orario: ore pagate, ma resta malattia.
                    {"label": "Turno 06:25-12:55", "value": "6.50", "date": "2026-09-03",
                     "status": "Malattia", "work_marker": "M"},
                    # Abortive: la rotta della giornata non la fa "lavorato".
                    {"label": "Turno 06:25-14:55", "value": "8.50", "date": "2026-09-04",
                     "status": "Abortive", "work_marker": "A"},
                    {"label": "Turno 06:25-14:55", "value": "8.50", "date": "2026-09-04",
                     "source": "geoinroad_api/planner/route"},
                    {"label": "Turno 08:00-16:30", "value": "8.50", "date": "2026-09-07",
                     "status": "Corsi", "work_marker": "CA"},
                    {"label": "Visite", "value": "0", "date": "2026-09-08",
                     "status": "Visite", "work_marker": "VIS"},
                    {"label": "Giornata Festiva", "value": "8.00", "date": "2026-09-09",
                     "status": "Giornata Festiva", "work_marker": "GF"},
                    {"label": "Turno 07:00-15:00", "value": "8.00", "date": "2026-09-10",
                     "status": "Presente", "work_marker": "P"},
                ],
            },
            account_id="acc",
        )
        daily = self.repo._fetch_period_daily_totals_sync(
            self.repo.db_path, account_id="acc", period="month", anchor_date="2026-09-01"
        )
        by_day = {item["day"]: (item["status"], item["total_value"]) for item in daily}

        self.assertEqual(by_day["2026-09-03"], ("malattia", 6.5))
        self.assertEqual(by_day["2026-09-04"][0], "abortive")
        self.assertEqual(by_day["2026-09-07"], ("corsi", 8.5))
        self.assertEqual(by_day["2026-09-08"], ("visite", 0))
        self.assertEqual(by_day["2026-09-09"], ("festivo", 8.0))
        self.assertEqual(by_day["2026-09-10"], ("lavorato", 8.0))


    def test_table_typed_rest_day_replaces_a_wrong_saved_type(self):
        # Versioni precedenti: un riposo salvato per errore come malattia.
        self.repo._save_snapshot_sync(
            self.repo.db_path,
            {"captured_at": "2026-08-30T10:00:00+00:00",
             "rows": [{"label": "Malattia", "value": "0", "date": "2026-08-22",
                       "status": "Malattia", "work_marker": "M"}]},
            account_id="acc",
        )
        # Lo storico riscaricato con la tabella delle sigle dice riposo.
        self.repo._save_snapshot_sync(
            self.repo.db_path,
            {"captured_at": "2026-08-30T10:00:00+00:00",
             "sync_range": {"from": "2026-08-01", "to": "2026-08-31"},
             "rows": [{"label": "Libero", "value": "0", "date": "2026-08-22",
                       "status": "Libero", "work_marker": "R", "day_type_via": "table"}]},
            account_id="acc",
        )
        daily = self.repo._fetch_period_daily_totals_sync(
            self.repo.db_path, account_id="acc", period="month", anchor_date="2026-08-01"
        )
        by_day = {item["day"]: item["status"] for item in daily}
        self.assertEqual(by_day["2026-08-22"], "riposo")


if __name__ == "__main__":
    unittest.main()
