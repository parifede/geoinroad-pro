import json
import shutil
import subprocess
import unittest
from pathlib import Path

_HARNESS = Path(__file__).resolve().parent / "js" / "scraper_harness.js"


@unittest.skipUnless(shutil.which("node"), "node non disponibile")
class ScraperBehaviorTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        output = subprocess.run(
            ["node", str(_HARNESS)],
            check=True,
            capture_output=True,
            text=True,
            timeout=60,
        ).stdout
        cls.results = json.loads(output)

    def test_page_date_comes_from_the_page_not_the_url(self):
        # Il portale ignora ?date= e mostra oggi: il turno resta su oggi
        # invece di finire sul giorno chiesto nell'URL.
        self.assertEqual(self.results["shown_date_wins"], ["2026-10-22"])
        self.assertEqual(self.results["current_page_rows"], ["2026-10-22"])

    def test_rows_are_dropped_when_the_page_date_cannot_be_verified(self):
        self.assertEqual(self.results["unverified_date_rows"], 0)

    def test_day_types_are_learned_only_from_past_days(self):
        # Il sabato futuro mostra la presenza pianificata (W): non deve
        # insegnare che activity 6 (riposo) significa "presente".
        self.assertEqual(self.results["learned"], 1)
        self.assertEqual(self.results["map_keys"], ["a:90"])

    def test_api_absences_use_learned_markers(self):
        rows = {row[0]: row[1:] for row in self.results["api_rows"]}
        # Ferie imparate dal calendario: sigla FA e 8 ore pagate.
        self.assertEqual(
            rows["2026-08-10"],
            ["FA", "8.00", "geoinroad_api/employees/driver_calendar-default"],
        )
        # Activity mai vista: riposo generico, nessuna ora.
        self.assertEqual(rows["2026-08-11"][:2], ["R", "0"])
        self.assertEqual(rows["2026-08-12"][1], "8.83")
        # Assenze future non ancora definitive: ignorate.
        self.assertNotIn("2026-10-25", rows)

    def test_real_day_types_and_hours_come_from_the_fixed_table(self):
        rows = self.results["table_rows"]
        # Ferie e festivi: sempre 8 ore (le ferie di agosto erano lette
        # come presenza).
        self.assertEqual(rows["2026-08-17"], ["F", "8.00", "table"])
        self.assertEqual(rows["2026-08-15"], ["GF", "8.00", "table"])
        # Presenze: solo l'orario del portale, mai 8 ore inventate.
        self.assertEqual(rows["2026-08-13"], ["S", "9.25", "table"])
        self.assertEqual(rows["2026-08-14"], ["S", "0", "table"])
        self.assertEqual(rows["2026-08-18"], ["P", "8.00", "table"])
        self.assertEqual(rows["2026-08-19"], ["W", "0", "table"])
        # Abortive: orario se c'e', altrimenti 8.
        self.assertEqual(rows["2026-09-18"], ["A", "8.50", "table"])
        self.assertEqual(rows["2026-09-20"], ["A", "8.00", "table"])
        # AA e infortunio hanno l'orario pur non essendo presenze.
        self.assertEqual(rows["2025-05-06"], ["AA", "2.00", "table"])
        self.assertEqual(rows["2025-03-20"], ["I", "6.50", "table"])
        # Malattia senza orario: 8 ore.
        self.assertEqual(rows["2025-03-21"], ["M", "8.00", "table"])
        # Corsi a orario; visite senza orario e assenze: 0 ore.
        self.assertEqual(rows["2022-09-15"], ["CA", "8.50", "table"])
        self.assertEqual(rows["2022-05-02"], ["VIS", "0", "table"])
        self.assertEqual(rows["2025-07-05"], ["PNR", "0", "table"])
        # Riposo: 0 ore anche se il portale scrive un orario.
        self.assertEqual(rows["2025-07-06"], ["RC", "0", "table"])

    def test_without_nuxt_the_portal_is_called_directly_with_the_session(self):
        direct = self.results["direct_cookie"]
        self.assertEqual(direct["sync_range"], {"from": "2026-08-01", "to": "2026-08-31"})
        self.assertEqual(direct["via"], "fetch:cookie")
        # Le ferie di agosto arrivano giuste anche senza lo strumento.
        self.assertEqual(direct["rows"], [["F", "8.00"]])
        # Solo indirizzi del portale stesso, con la sessione gia' aperta.
        self.assertTrue(direct["relative_urls"])
        self.assertEqual(direct["credentials"], ["include"])

    def test_portal_access_key_is_used_but_never_reported(self):
        direct = self.results["direct_token"]
        self.assertEqual(direct["sync_range"], {"from": "2026-08-01", "to": "2026-08-31"})
        self.assertEqual(direct["via"], "fetch:stored")
        # Numero dipendente preso dalle richieste del portale.
        self.assertEqual(direct["employee"], "2460")
        self.assertTrue(direct["employee_in_urls"])
        # Nei report solo il nome della chiave, mai il valore.
        self.assertTrue(direct["key_names"])
        self.assertFalse(direct["secret_leaked"])

    def test_script_does_nothing_outside_the_portal(self):
        # Credenziali mai scritte in un sito esterno, sosia o non https.
        for case in ("evil", "lookalike", "plain_http"):
            result = self.results["off_portal"][case]
            self.assertFalse(result["app"], case)
            self.assertEqual(result["touched"], [], case)

    def test_only_one_history_month_at_a_time(self):
        busy = self.results["history_busy"]
        self.assertTrue(busy["busy_during"])
        self.assertFalse(busy["busy_after"])
        # La richiesta di luglio, arrivata mentre agosto era in corso, non
        # e' partita: un solo payload, quello di agosto.
        self.assertEqual(busy["months"], ["2026-08"])

    def test_history_busy_survives_a_new_injection(self):
        self.assertTrue(self.results["history_busy_reinjected"])
        self.assertFalse(self.results["history_busy_reinjected_after"])

    def test_portal_requests_cannot_hang(self):
        self.assertIn("timeout 20 ms", self.results["request_timeout"])
        self.assertEqual(self.results["request_ok_in_time"], "ok")
        script = Path("assets/auto_login.js").read_text(encoding="utf-8")
        self.assertIn("withTimeout(axios.$get(path), requestTimeoutMs)", script)
        self.assertIn("withTimeout(doFetch(path, options), requestTimeoutMs)", script)
        self.assertIn("withTimeout(response.json(), requestTimeoutMs)", script)

    def test_default_hours_are_counted_once_per_day(self):
        self.assertEqual(self.results["default_rows_per_day"], 1)

    def test_history_month_uses_only_the_api(self):
        history = self.results["history"]
        # Un solo payload, senza risposta rapida dalla pagina di oggi.
        self.assertEqual(history["payload_count"], 1)
        # Calendario letto: il mese risulta completo e si puo' segnare.
        self.assertEqual(history["sync_range"], {"from": "2026-09-01", "to": "2026-09-30"})
        self.assertEqual(history["history_month"], "2026-09")
        self.assertTrue(history["background"])
        # Solo righe del mese chiesto, niente di oggi.
        self.assertEqual(history["row_dates"], ["2026-09-01", "2026-09-02"])
        # Nessuna richiesta della settimana corrente: una sola per il mese,
        # piu' le rotte dei giorni.
        self.assertEqual(history["calendar_calls"], 1)
        self.assertEqual(history["route_calls"], 2)


if __name__ == "__main__":
    unittest.main()
