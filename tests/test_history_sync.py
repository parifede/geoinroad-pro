import asyncio
import tempfile
import time
import unittest
from datetime import date
from pathlib import Path

from services.history_sync import (
    EMPTY_MONTHS_TO_STOP,
    HISTORY_COMPLETE,
    HISTORY_PAUSED,
    HISTORY_STOPPED,
    MONTH_UNAVAILABLE,
    failed_status,
    failure_is_month_specific,
    failure_reason,
    run_history,
    summarize_history,
    MONTH_DONE,
    MONTH_EMPTY,
    history_is_complete,
    month_bounds,
    next_history_month,
    payload_is_complete,
    payload_is_empty,
    wakeable_sleep,
)
from services.timelog_repository import TimelogRepository

_TODAY = date(2026, 11, 15)


class HistoryPlanTest(unittest.TestCase):
    def test_starts_from_the_previous_month(self):
        # Il mese in corso lo aggiorna gia' la sincronizzazione normale.
        self.assertEqual(next_history_month(_TODAY, {}), "2026-10")

    def test_goes_back_across_years_skipping_done_months(self):
        months = {f"2026-{m:02d}": MONTH_DONE for m in range(1, 11)}
        self.assertEqual(next_history_month(_TODAY, months), "2025-12")

    def test_stops_after_a_full_empty_year(self):
        months = {"2026-10": MONTH_DONE, "2026-09": MONTH_DONE}
        key_year, key_month = 2026, 8
        for _ in range(EMPTY_MONTHS_TO_STOP):
            months[f"{key_year}-{key_month:02d}"] = MONTH_EMPTY
            key_month -= 1
            if key_month == 0:
                key_year, key_month = key_year - 1, 12
        self.assertIsNone(next_history_month(_TODAY, months))
        self.assertTrue(history_is_complete(_TODAY, months))

    def test_a_short_gap_does_not_stop_the_history(self):
        # Es. una lunga assenza: pochi mesi vuoti non bastano a fermarsi.
        months = {"2026-10": MONTH_EMPTY, "2026-09": MONTH_EMPTY, "2026-08": MONTH_DONE}
        self.assertEqual(next_history_month(_TODAY, months), "2026-07")

    def test_a_new_month_makes_the_previous_one_due(self):
        months = {"2026-10": MONTH_DONE}
        self.assertEqual(next_history_month(date(2026, 12, 1), months), "2026-11")

    def test_month_bounds(self):
        self.assertEqual(
            month_bounds("2024-02"), (date(2024, 2, 1), date(2024, 2, 29))
        )
        self.assertEqual(
            month_bounds("2025-12"), (date(2025, 12, 1), date(2025, 12, 31))
        )

    def test_only_month_errors_count_as_failures(self):
        self.assertTrue(failure_is_month_specific(_MONTH_ERROR))
        self.assertTrue(failure_is_month_specific(
            {"debug": {"api_ready": True, "api_errors": ["calendar api: Error: Request failed with status code 404"]}}
        ))
        # Rete che cade con il portale gia' caricato: errori immediati, non
        # colpa del mese.
        for network_error in ("calendar api: TypeError: Failed to fetch",
                              "calendar api: TypeError: NetworkError when attempting to fetch resource.",
                              "calendar api: Error: Network Error",
                              "calendar api: SyntaxError: Unexpected token <"):
            self.assertFalse(failure_is_month_specific(
                {"debug": {"api_ready": True, "api_errors": [network_error]}}
            ), network_error)
        self.assertFalse(failure_is_month_specific({}))
        self.assertFalse(failure_is_month_specific({"debug": {"api_ready": False}}))
        self.assertFalse(failure_is_month_specific(
            {"debug": {"api_ready": True, "api_errors": ["portal api not ready"]}}
        ))
        self.assertFalse(failure_is_month_specific(
            {"debug": {"api_ready": True, "api_errors": ["calendar api: Error: HTTP 403"]}}
        ))

    def test_failure_counting_and_reasons(self):
        self.assertEqual(failed_status(None), "failed1")
        self.assertEqual(failed_status("failed1"), "failed2")
        self.assertEqual(failed_status("failed2"), MONTH_UNAVAILABLE)
        self.assertIn("tempo scaduto", failure_reason({}))
        self.assertEqual(
            failure_reason({"debug": {"api_ready": False}}), "portale non pronto"
        )
        self.assertIn(
            "403", failure_reason({"debug": {"api_ready": True, "api_errors": ["calendar api: 403"]}})
        )

    def test_history_summary_for_bug_reports(self):
        summary = summarize_history(
            {"2026-10": MONTH_DONE, "2026-09": "failed2", "2021-08": MONTH_UNAVAILABLE,
             "2021-07": MONTH_EMPTY}
        )
        self.assertEqual(summary["done"], 1)
        self.assertEqual(summary["empty"], 1)
        self.assertEqual(summary["unavailable"], ["2021-08"])
        self.assertEqual(summary["failed"], ["2026-09 (failed2)"])
        self.assertEqual(summary["oldest"], "2021-07")

    def test_payload_classification(self):
        self.assertFalse(payload_is_complete({"rows": []}))
        self.assertTrue(payload_is_complete({"sync_range": {"from": "a", "to": "b"}}))
        rest_only = {"rows": [{"value": "0", "work_marker": "R"}, {"value": "0"}]}
        self.assertTrue(payload_is_empty(rest_only))
        self.assertFalse(payload_is_empty({"rows": [{"value": "8.00", "work_marker": "S"}]}))
        # Malattia senza ore: il mese non e' vuoto, si lavorava gia'.
        self.assertFalse(payload_is_empty({"rows": [{"value": "0", "work_marker": "M"}]}))


_COMPLETE = {"sync_range": {"from": "x", "to": "y"}}
# Il portale ha risposto, ma con un errore per quel mese.
_MONTH_ERROR = {"debug": {"api_ready": True, "api_errors": ["calendar api: Error: HTTP 500"]}}
_WORKED = {**_COMPLETE, "rows": [{"value": "8.00", "work_marker": "S"}]}


class _FakePortal:
    """Portale finto: mesi lavorati fino a una data, poi vuoti."""

    def __init__(self, first_worked_month: str, failing=(), failure=_MONTH_ERROR, down_for=0) -> None:
        self.first_worked_month = first_worked_month
        self.failing = list(failing)
        # Rete (o portale) giu' per i primi `down_for` tentativi, ogni mese.
        self.down_for = down_for
        self.failure = failure
        self.sleeps = []
        self.saved = {}
        self.requested = []
        self.statuses = []
        self.active = True

    async def fetch_months(self):
        return dict(self.saved)

    async def collect_month(self, month):
        self.requested.append(month)
        if self.down_for > 0:
            self.down_for -= 1
            return self.failure
        if self.failing and self.failing[0] == month:
            self.failing.pop(0)
            return self.failure
        return _WORKED if month >= self.first_worked_month else _COMPLETE

    async def mark_month(self, month, status):
        self.saved[month] = status

    def is_active(self):
        return self.active

    async def sleep(self, seconds):
        self.sleeps.append(seconds)
        return None

    async def run(self, today=_TODAY):
        return await run_history(
            today=lambda: today,
            fetch_months=self.fetch_months,
            collect_month=self.collect_month,
            mark_month=self.mark_month,
            is_active=self.is_active,
            set_status=self.statuses.append,
            sleep=self.sleep,
        )


class SyncButtonWakesHistoryTest(unittest.IsolatedAsyncioTestCase):
    """La rotellina sveglia lo storico che aspetta la rete."""

    async def test_the_wait_ends_early_when_woken(self):
        wake = asyncio.Event()
        asyncio.get_running_loop().call_later(0.05, wake.set)
        started = time.monotonic()

        self.assertTrue(await wakeable_sleep(wake, 30.0))

        self.assertLess(time.monotonic() - started, 5.0)
        # Sveglia usata: la prossima attesa e' di nuovo piena.
        self.assertFalse(wake.is_set())
        self.assertFalse(await wakeable_sleep(wake, 0.01))

    async def test_history_waiting_for_the_network_retries_at_once(self):
        network_down = {"debug": {"api_ready": True,
                                  "api_errors": ["calendar api: TypeError: Failed to fetch"]}}
        portal = _FakePortal(first_worked_month="2026-09", down_for=3, failure=network_down)
        wake = asyncio.Event()
        # Due mesi diversi falliti per la rete, poi attesa di 10 minuti... ma
        # dopo un attimo il portale risponde alla rotellina.
        asyncio.get_running_loop().call_later(0.1, wake.set)
        started = time.monotonic()

        result = await run_history(
            today=lambda: _TODAY,
            fetch_months=portal.fetch_months,
            collect_month=portal.collect_month,
            mark_month=portal.mark_month,
            is_active=portal.is_active,
            set_status=portal.statuses.append,
            sleep=lambda seconds: wakeable_sleep(wake, seconds),
            pause_seconds=0.0,
            network_delays=(600.0,),
        )

        self.assertEqual(result, HISTORY_COMPLETE)
        self.assertLess(time.monotonic() - started, 5.0)
        self.assertEqual(portal.requested[:3], ["2026-10", "2026-10", "2026-09"])
        self.assertEqual(portal.saved["2026-10"], MONTH_DONE)
        self.assertTrue(any("riprovo da solo tra 600 secondi" in s for s in portal.statuses))


class HistoryRunTest(unittest.IsolatedAsyncioTestCase):
    async def test_downloads_newest_first_and_stops_after_an_empty_year(self):
        portal = _FakePortal(first_worked_month="2026-03")

        self.assertEqual(await portal.run(), HISTORY_COMPLETE)

        # Da ottobre 2026 indietro fino a marzo, poi 12 mesi vuoti e stop.
        self.assertEqual(portal.requested[0], "2026-10")
        self.assertEqual(portal.requested[7], "2026-03")
        self.assertEqual(len(portal.requested), 8 + EMPTY_MONTHS_TO_STOP)
        self.assertEqual(portal.requested[-1], "2025-03")
        self.assertEqual(portal.saved["2026-03"], MONTH_DONE)
        self.assertEqual(portal.saved["2026-02"], MONTH_EMPTY)
        self.assertEqual(portal.statuses[0], "Storico: scarico ottobre 2026...")
        self.assertEqual(portal.statuses[-1], "")

    async def test_finished_history_never_touches_the_portal_again(self):
        portal = _FakePortal(first_worked_month="2026-03")
        await portal.run()
        portal.requested.clear()

        # Riavvio: stessi mesi in SQLite, nessuna richiesta.
        self.assertEqual(await portal.run(), HISTORY_COMPLETE)
        self.assertEqual(portal.requested, [])

    async def test_resumes_where_it_stopped(self):
        portal = _FakePortal(first_worked_month="2020-01")
        calls = {"n": 0}

        def stop_after_three():
            calls["n"] += 1
            return calls["n"] <= 3

        portal.is_active = stop_after_three
        self.assertEqual(await portal.run(), HISTORY_STOPPED)
        done_before = set(portal.saved)

        portal.is_active = lambda: True
        portal.requested.clear()
        portal.first_worked_month = "2026-09"
        await portal.run()

        # Ottobre era finito e segnato; settembre era a meta' quando l'app
        # si e' fermata, quindi si riparte proprio da settembre.
        self.assertEqual(done_before, {"2026-10"})
        self.assertFalse(done_before & set(portal.requested))
        self.assertEqual(portal.requested[0], "2026-09")





    async def test_a_bad_month_goes_in_the_bag_and_the_others_continue(self):
        portal = _FakePortal(first_worked_month="2026-08", failing=["2026-10", "2026-10"])

        self.assertEqual(await portal.run(), HISTORY_COMPLETE)

        # Ottobre fallisce: messo da parte, si va avanti con settembre e
        # prima di ogni mese nuovo si riprova ottobre, finche' arriva.
        self.assertEqual(portal.requested[:4], ["2026-10", "2026-10", "2026-09", "2026-10"])
        self.assertEqual(portal.saved["2026-10"], MONTH_DONE)
        self.assertEqual(portal.saved["2026-09"], MONTH_DONE)
        self.assertFalse(any("pausa" in s for s in portal.statuses))
        self.assertFalse([v for v in portal.saved.values() if v.startswith("failed")])

    async def test_a_month_that_never_arrives_is_retried_until_it_does(self):
        # Nessun limite di tentativi: i mesi sono quelli, prima o poi
        # arrivano. Intanto lo storico va fino in fondo.
        portal = _FakePortal(first_worked_month="2026-08", failing=["2026-10"] * 40)

        self.assertEqual(await portal.run(), HISTORY_COMPLETE)

        self.assertEqual(portal.saved["2026-10"], MONTH_DONE)
        first_done_october = len(portal.requested) - 1 - portal.requested[::-1].index("2026-10")
        self.assertLess(portal.requested.index("2025-08"), first_done_october)
        self.assertTrue(any("mesi da riprovare" in s for s in portal.statuses))

    async def test_without_network_it_waits_instead_of_running_through_months(self):
        network_down = {"debug": {"api_ready": True,
                                  "api_errors": ["calendar api: TypeError: Failed to fetch"]}}
        for failure in ({}, {"debug": {"api_ready": False}}, network_down, _MONTH_ERROR,
                        {"debug": {"api_ready": True, "api_errors": ["calendar api: Error: HTTP 401"]}}):
            portal = _FakePortal(first_worked_month="2026-09", down_for=7, failure=failure)

            # Torna la rete dopo 7 tentativi: tutto riparte senza riaprire.
            self.assertEqual(await portal.run(), HISTORY_COMPLETE)

            # Ottobre fallisce, riprovato fallisce di nuovo, settembre pure:
            # due mesi diversi, da li' un tentativo solo per ogni attesa.
            self.assertEqual(portal.requested[:3], ["2026-10", "2026-10", "2026-09"])
            self.assertEqual(portal.sleeps[:5], [10.0, 30.0, 60.0, 120.0, 120.0])
            self.assertEqual(portal.saved["2026-10"], MONTH_DONE)
            self.assertEqual(portal.saved["2026-09"], MONTH_DONE)
            self.assertFalse([v for v in portal.saved.values() if v.startswith("failed")])
            self.assertTrue(any("riprovo da solo tra 120 secondi" in s for s in portal.statuses))
            self.assertFalse(any("pausa" in s for s in portal.statuses))

    async def test_a_broken_month_never_blocks_the_others(self):
        # Revisione rc2: un mese che fallisce senza codice HTTP (sembra la
        # rete) teneva fermo lo storico per sempre.
        network_like = {"debug": {"api_ready": True, "api_errors": ["stats: TypeError: x is undefined"]}}
        portal = _FakePortal(first_worked_month="2026-03", failing=["2026-10"] * 30, failure=network_like)

        self.assertEqual(await portal.run(), HISTORY_COMPLETE)

        self.assertEqual(portal.saved["2026-10"], MONTH_DONE)
        for month in ("2026-09", "2026-05", "2026-03"):
            self.assertEqual(portal.saved[month], MONTH_DONE)

    async def test_a_portal_in_error_is_not_flooded(self):
        # Revisione rc2: con il portale sempre in errore (502/503) partivano
        # migliaia di richieste prima della prima attesa.
        gateway = {"debug": {"api_ready": True, "api_errors": ["calendar api: Error: HTTP 503"]}}
        portal = _FakePortal(first_worked_month="2026-03", down_for=40, failure=gateway)

        self.assertEqual(await portal.run(), HISTORY_COMPLETE)

        # Due mesi diversi falliti, poi subito l'attesa...
        first_wait = portal.statuses.index(next(s for s in portal.statuses if "riprovo da solo tra" in s))
        tries_before_wait = sum(1 for s in portal.statuses[:first_wait] if s.startswith("Storico: "))
        self.assertLessEqual(tries_before_wait, 3)
        # ...e durante il guasto un tentativo per ogni attesa.
        failed_tries = 40
        waits = [x for x in portal.sleeps if x >= 10.0]
        self.assertGreaterEqual(len(waits), failed_tries - 3)

    async def test_a_month_left_in_the_bag_is_retried_at_the_next_opening(self):
        portal = _FakePortal(first_worked_month="2026-09", failing=["2026-10"] * 3)
        calls = {"n": 0}

        def close_soon():
            calls["n"] += 1
            return calls["n"] <= 4

        portal.is_active = close_soon
        self.assertEqual(await portal.run(), HISTORY_STOPPED)
        # Ottobre non e' arrivato e non e' segnato: resta da scaricare.
        self.assertNotIn("2026-10", portal.saved)

        portal.is_active = lambda: True
        portal.failing.clear()
        portal.requested.clear()
        self.assertEqual(await portal.run(), HISTORY_COMPLETE)
        self.assertEqual(portal.requested[0], "2026-10")
        self.assertEqual(portal.saved["2026-10"], MONTH_DONE)

    async def test_a_single_failure_is_retried(self):
        portal = _FakePortal(first_worked_month="2026-09", failing=["2026-10"])

        self.assertEqual(await portal.run(), HISTORY_COMPLETE)

        self.assertEqual(portal.requested[:2], ["2026-10", "2026-10"])
        self.assertEqual(portal.saved["2026-10"], MONTH_DONE)


class HistoryRepositoryTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "history.sqlite3"

    def tearDown(self):
        self._tmp.cleanup()

    def _repo(self) -> TimelogRepository:
        repo = TimelogRepository()
        repo.db_path = self.db_path
        repo._ensure_schema()
        return repo

    def test_history_survives_a_restart(self):
        repo = self._repo()
        repo._mark_history_month_sync(self.db_path, "acc", "2026-10", MONTH_DONE)
        repo._mark_history_month_sync(self.db_path, "acc", "2026-09", MONTH_EMPTY)

        reopened = self._repo()
        self.assertEqual(
            reopened._fetch_history_months_sync(self.db_path, "acc"),
            {"2026-10": MONTH_DONE, "2026-09": MONTH_EMPTY},
        )

    def test_history_is_downloaded_again_once_when_rules_change(self):
        repo = self._repo()
        repo._mark_history_month_sync(self.db_path, "acc", "2026-08", MONTH_DONE)

        # Primo avvio con le regole nuove: i mesi vecchi si dimenticano...
        self.assertTrue(repo._reset_history_if_outdated_sync(self.db_path, "acc", 2))
        self.assertEqual(repo._fetch_history_months_sync(self.db_path, "acc"), {})
        repo._mark_history_month_sync(self.db_path, "acc", "2026-08", MONTH_DONE)

        # ...una volta sola: ai riavvii successivi restano.
        self.assertFalse(self._repo()._reset_history_if_outdated_sync(self.db_path, "acc", 2))
        self.assertEqual(
            repo._fetch_history_months_sync(self.db_path, "acc"), {"2026-08": MONTH_DONE}
        )

        # rc4: i mesi "non disponibili" della rc2 si dimenticano anche loro.
        repo._mark_history_month_sync(self.db_path, "acc", "2026-07", MONTH_UNAVAILABLE)
        self.assertTrue(repo._reset_history_if_outdated_sync(self.db_path, "acc", 3))
        self.assertEqual(repo._fetch_history_months_sync(self.db_path, "acc"), {})

    def test_history_is_per_account_and_cleared_at_logout(self):
        repo = self._repo()
        repo._mark_history_month_sync(self.db_path, "acc", "2026-10", MONTH_DONE)
        repo._mark_history_month_sync(self.db_path, "other", "2026-10", MONTH_DONE)

        repo._clear_account_data_sync(self.db_path, "acc")

        self.assertEqual(repo._fetch_history_months_sync(self.db_path, "acc"), {})
        self.assertEqual(
            repo._fetch_history_months_sync(self.db_path, "other"),
            {"2026-10": MONTH_DONE},
        )


if __name__ == "__main__":
    unittest.main()
