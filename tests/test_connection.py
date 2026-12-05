import re
import unittest
from pathlib import Path

import flet as ft

from app_state import AppState
from views.dashboard import _sync_status


def _ring_and_text(control):
    row = control.content
    ring = next(c for c in row.controls if isinstance(c, ft.ProgressRing))
    text = next(c for c in row.controls if isinstance(c, ft.Text))
    return ring, text


def _main_function(name: str) -> str:
    source = Path("main.py").read_text(encoding="utf-8")
    match = re.search(
        rf"    (?:async )?def {name}\(.*?\).*?:\n(?P<body>.*?)(?=\n    (?:async )?def |\n    [a-z_]+ = )",
        source,
        flags=re.S,
    )
    assert match, name
    return match.group("body")


class SyncStatusLineTest(unittest.TestCase):
    """La rotellina gira solo quando si sta davvero scaricando."""

    def test_not_ready_message_has_no_spinner(self):
        state = AppState()
        state.dashboard_status = "Sincronizzazione non ancora completata: torna al diario."
        state.sync_in_progress = False

        ring, text = _ring_and_text(_sync_status(state))

        self.assertFalse(ring.visible)
        self.assertIn("non ancora completata", text.value)

    def test_running_sync_has_spinner(self):
        state = AppState()
        state.dashboard_status = "Sincronizzazione 01/08 – 31/08 dal portale in corso..."
        state.sync_in_progress = True

        ring, _ = _ring_and_text(_sync_status(state))

        self.assertTrue(ring.visible)

    def test_offline_notice_without_spinner_even_if_history_was_running(self):
        state = AppState()
        state.connection_status = "Senza connessione: vedi i dati salvati sul telefono."
        state.history_status = "Storico: scarico marzo 2026..."
        state.history_running = True

        ring, text = _ring_and_text(_sync_status(state))

        self.assertFalse(ring.visible)
        self.assertIn("Senza connessione", text.value)

    def test_history_download_has_spinner(self):
        state = AppState()
        state.history_status = "Storico: scarico marzo 2026..."
        state.history_running = True

        ring, text = _ring_and_text(_sync_status(state))

        self.assertTrue(ring.visible)
        self.assertIn("marzo 2026", text.value)


class ConnectionWatchdogTest(unittest.TestCase):
    """Quando torna la rete, l'app riparte da sola mentre e' aperta."""

    def test_watchdog_starts_with_the_diary(self):
        self.assertIn("page.run_task(connection_watchdog)", _main_function("configure_webview"))

    def test_watchdog_reloads_the_portal_and_resumes_history(self):
        body = _main_function("connection_watchdog")
        self.assertIn("await asyncio.sleep(_WATCHDOG_SECONDS)", body)
        # Portale assente (rete staccata all'apertura): avviso, poi ricarica.
        self.assertIn("set_connection_status(OFFLINE_MESSAGE)", body)
        self.assertIn("refresh_webview(), timeout=_JS_CALL_TIMEOUT_SECONDS", body)
        # Portale tornato: avviso tolto, storico fermo fatto ripartire.
        self.assertIn('set_connection_status("")', body)
        self.assertIn("elif not state.history_running and not state.background_stats_pending:\n", body)
        # Solo sulle pagine del portale: un link esterno non e' "senza rete".
        self.assertLess(body.index("if not is_portal_url(state.last_loaded_url):"), body.index("portal_bridge_ready()"))
        self.assertIn("page.run_task(run_history_sync)", body)

    def test_paused_history_is_remembered_for_the_watchdog(self):
        self.assertIn("state.history_paused = result == HISTORY_PAUSED", _main_function("run_history_sync"))

    def test_sync_button_gives_up_after_two_minutes(self):
        source = Path("main.py").read_text(encoding="utf-8")
        self.assertIn("_SYNC_TIMEOUT_SECONDS = 120.0", source)
        # Un mese sono ~30 richieste: 90 secondi non bastavano col portale
        # lento (1.4.0), e il mese veniva buttato.
        self.assertIn("_HISTORY_MONTH_TIMEOUT_SECONDS = 180.0", source)
        self.assertIn("page.run_task(sync_timeout_guard, state.sync_token)", _main_function("sync_dashboard_period"))
        guard = _main_function("sync_timeout_guard")
        self.assertIn("state.sync_token == token", guard)
        self.assertIn("state.dashboard_status = SYNC_FAILED_MESSAGE", guard)



class StuckCallsTest(unittest.TestCase):
    """1.4.1: niente blocchi, niente mesi persi, niente doppioni."""

    def test_questions_to_the_page_cannot_hang(self):
        source = Path("main.py").read_text(encoding="utf-8")
        self.assertIn("_JS_CALL_TIMEOUT_SECONDS = 15.0", source)
        self.assertIn("timeout=_JS_CALL_TIMEOUT_SECONDS", _main_function("ask_page"))
        self.assertIn("timeout=_JS_CALL_TIMEOUT_SECONDS", _main_function("inject_automation"))

    def test_a_month_arriving_late_is_still_saved(self):
        collect = _main_function("collect_history_month")
        self.assertIn("state.history_late[month] = account", collect)
        persist = _main_function("persist_history_month")
        self.assertIn("state.history_late.pop(month, None)", persist)
        self.assertIn("mark_history_month(", persist)
        # ...ma mai dopo un logout o per un altro account.
        self.assertIn("late_account == state.account_id", persist)

    def test_no_second_download_while_one_is_running(self):
        self.assertIn("historyBusy()){return 'busy';}", _main_function("collect_history_month"))

    def test_pull_to_refresh_is_gone(self):
        source = Path("main.py").read_text(encoding="utf-8")
        self.assertNotIn("inject_ptr", source)
        self.assertNotIn("touchstart", source)

    def test_bug_report_shows_the_watchdog(self):
        body = _main_function("report_bug")
        self.assertIn('history["watchdog"]', body)
        self.assertIn("state.watchdog_last", body)


class SyncButtonStartsHistoryTest(unittest.TestCase):
    """1.4.1: la rotellina, se il portale risponde, fa ripartire lo storico."""

    def test_both_answers_to_the_button_resume_the_history(self):
        body = _main_function("persist_scraped_stats")
        self.assertEqual(body.count("resume_history_after_button(payload)"), 2)

    def test_only_when_the_portal_answered(self):
        body = _main_function("resume_history_after_button")
        self.assertLess(
            body.index("if not payload_is_complete(payload):\n            return"),
            body.index("page.run_task(run_history_sync)"),
        )

    def test_wakes_the_running_history_instead_of_starting_a_second_one(self):
        body = _main_function("resume_history_after_button")
        self.assertIn("if state.history_running:\n            state.history_wake.set()\n        else:", body)
        # E lo storico non parte due volte comunque.
        self.assertIn("if state.history_running or", _main_function("run_history_sync"))

    def test_history_waits_can_be_woken(self):
        self.assertIn(
            "sleep=lambda seconds: wakeable_sleep(state.history_wake, seconds)",
            _main_function("run_history_sync"),
        )


class PageAnswersTest(unittest.TestCase):
    """rc2: la WebView non restituisce i risultati, le risposte arrivano
    dalla console. Prima l'app leggeva un risultato sempre vuoto e vedeva
    "Senza connessione" anche con la rete."""

    def test_the_webview_really_returns_nothing(self):
        # Se un aggiornamento di flet_webview cambia questo, ce ne accorgiamo.
        import inspect

        import flet_webview

        source = inspect.getsource(flet_webview.WebView.run_javascript)
        self.assertNotIn("return", source.split('"""')[-1])

    def test_no_code_reads_the_result_of_run_javascript(self):
        source = Path("main.py").read_text(encoding="utf-8")
        self.assertNotRegex(source, r"=\s*await[^\n]*run_javascript")
        self.assertNotRegex(source, r"=\s*await asyncio\.wait_for\(\s*[^\n]*\.run_javascript")
        # Solo due chiamate: la domanda (ask_page) e l'iniezione dello script.
        self.assertEqual(source.count(".run_javascript("), 2)
        for name in ("portal_bridge_ready", "start_background_stats_sync",
                     "collect_history_month", "request_work_stats"):
            self.assertIn("await ask_page(", _main_function(name), name)

    def test_answers_are_picked_up_from_the_console(self):
        body = _main_function("on_console_message")
        self.assertLess(body.index("parse_page_answer("), body.index("state.last_console_message ="))
        self.assertIn("future.set_result(value)", body)

    def test_only_a_real_ok_means_the_portal_is_there(self):
        body = _main_function("portal_bridge_ready")
        self.assertIn('ready = answer == "ok"', body)
        self.assertIn("pagina senza risposta", body)

    def test_history_month_does_not_wait_for_a_missing_portal(self):
        body = _main_function("collect_history_month")
        self.assertLess(body.index('if answer == "started":'), body.index("await asyncio.wait_for(future"))
        self.assertIn('if answer == "busy" and loop.time() < busy_until and still_ours():', body)

    def test_background_sync_is_retried_when_the_portal_was_not_ready(self):
        body = _main_function("start_background_stats_sync")
        self.assertIn('if answer != "started":\n            # Portale', body)
        self.assertIn("state.background_stats_started = False", body)


class ReviewFixesTest(unittest.TestCase):
    """rc2: correzioni dalla revisione del percorso completo."""

    def test_a_new_page_releases_the_month_in_flight(self):
        body = _main_function("on_page_started")
        self.assertIn("for _, future in list(state.history_waiters.values()):", body)
        self.assertIn("future.set_result({})", body)
        self.assertIn("state.background_stats_started = False", body)

    def test_background_sync_is_tracked_until_it_answers(self):
        self.assertIn("state.background_stats_pending = True", _main_function("start_background_stats_sync"))
        self.assertIn("state.background_stats_pending = False", _main_function("persist_scraped_stats"))

    def test_logout_wakes_the_waiting_history(self):
        self.assertIn("state.history_wake.set()", _main_function("stop_history_sync"))

    def test_a_good_answer_to_the_button_clears_the_offline_notice(self):
        self.assertIn('set_connection_status("")', _main_function("resume_history_after_button"))

    def test_an_empty_answer_keeps_the_live_portal(self):
        body = _main_function("persist_scraped_stats")
        empty_branch = body[body.index("if not payload or not payload.get(\"rows\"):"):body.index("payload = dict(payload)")]
        self.assertLess(empty_branch.index("show_dashboard_over_live_webview()"), empty_branch.index("await go_to(ROUTE_DASHBOARD)"))


if __name__ == "__main__":
    unittest.main()
