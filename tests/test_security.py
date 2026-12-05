"""Controlli di sicurezza (riferimento: OWASP MASVS v2).

Ogni test indica il controllo MASVS che copre.
"""

import json
import re
import tempfile
import unittest
from pathlib import Path

from services.bug_report import clear_saved_reports, list_saved_reports, save_report
from services.js_bridge import PORTAL_HOST, build_auto_login_script, is_portal_url


class PortalOnlyCredentialsTest(unittest.TestCase):
    """MASVS-PLATFORM-2 / MASVS-AUTH: credenziali solo verso il portale."""

    def test_only_https_portal_pages_are_trusted(self):
        self.assertEqual(PORTAL_HOST, "geoinroad.dimetior.com")
        self.assertTrue(is_portal_url("https://geoinroad.dimetior.com/driver"))
        self.assertTrue(is_portal_url("https://geoinroad.dimetior.com/login?next=/"))
        for url in (
            "http://geoinroad.dimetior.com/login",
            "https://geoinroad.dimetior.com.evil.example/login",
            "https://evil.example/geoinroad.dimetior.com",
            "https://user@evil.example/",
            "about:blank",
            "",
            None,
        ):
            self.assertFalse(is_portal_url(url), url)

    def test_injection_is_guarded_by_the_page_address(self):
        source = Path("main.py").read_text(encoding="utf-8")
        body = re.search(
            r"async def inject_automation\(\) -> None:\n(?P<body>.*?)(?=\n    [a-z_]+ = |\n    async def |\n    def )",
            source,
            flags=re.S,
        ).group("body")
        self.assertLess(
            body.index("is_portal_url(state.last_loaded_url)"),
            body.index("build_auto_login_script("),
        )
        script = Path("assets/auto_login.js").read_text(encoding="utf-8")
        self.assertLess(script.index("if (!onPortal) return;"), script.index("__USERNAME__"))


class CredentialEncodingTest(unittest.TestCase):
    """MASVS-CODE-4: i valori non possono uscire dalla stringa JS."""

    def test_odd_characters_stay_inside_the_strings(self):
        username = 'mario"; alert(1); //__PASSWORD__'
        password = "p\\a\"ss'\n </script>__USERNAME__"
        script = build_auto_login_script(username=username, password=password)

        first_lines = script.split("\n")[0:20]
        user_line = next(line for line in first_lines if "const username" in line)
        pass_line = next(line for line in first_lines if "const password" in line)
        self.assertEqual(json.loads(user_line.split("=", 1)[1].strip().rstrip(";")), username)
        self.assertEqual(json.loads(pass_line.split("=", 1)[1].strip().rstrip(";")), password)
        # Nessun segnaposto rimasto e nessun valore riletto come segnaposto.
        self.assertNotIn("__PORTAL_HOST__", script)
        self.assertEqual(script.count('"geoinroad.dimetior.com"'), 1)


class LocalDataTest(unittest.TestCase):
    """MASVS-STORAGE-2 / MASVS-PRIVACY: niente dati personali dopo il logout."""

    def test_saved_bug_reports_are_deleted(self):
        with tempfile.TemporaryDirectory() as base:
            save_report(Path(base), {"captured_at": "2026-12-03T10:00:00+00:00", "route": "/diario"})
            self.assertEqual(len(list_saved_reports(Path(base))), 1)

            clear_saved_reports(Path(base))

            self.assertEqual(list_saved_reports(Path(base)), [])

    def test_logout_and_credential_removal_clear_reports(self):
        source = Path("main.py").read_text(encoding="utf-8")
        for name in ("logout", "clear_credentials"):
            body = re.search(
                rf"async def {name}\(\) -> None:\n(?P<body>.*?)(?=\n    async def )",
                source,
                flags=re.S,
            ).group("body")
            self.assertIn("clear_saved_reports(reports_base_dir())", body, name)
            self.assertIn("clear_account_data", body, name)
            self.assertIn("settings_key(account_to_clear)", body, name)

    def test_android_backup_is_disabled(self):
        # Credenziali e storico non finiscono nei backup cloud di Android.
        source = Path("pyproject.toml").read_text(encoding="utf-8")
        self.assertIn('"allowBackup" = "false"', source)
        self.assertIn('"fullBackupContent" = "false"', source)


class RepositoryHygieneTest(unittest.TestCase):
    """MASVS-CODE / supply chain: niente segreti nel repository."""

    def test_no_signing_keys_in_the_repository(self):
        tracked = [
            path for path in Path(".").rglob("*")
            if ".git" not in path.parts and path.is_file()
        ]
        self.assertFalse(
            [p for p in tracked if p.suffix.lower() in {".jks", ".keystore", ".p12", ".pem"}]
        )

    def test_dependencies_are_pinned(self):
        requirements = Path("requirements.txt").read_text(encoding="utf-8").split()
        self.assertTrue(requirements)
        self.assertTrue(all("==" in line for line in requirements))


if __name__ == "__main__":
    unittest.main()


class BugReportPrivacyTest(unittest.TestCase):
    """MASVS-PRIVACY-1: la segnalazione non porta nome ne' numero dipendente."""

    def test_name_and_employee_number_are_removed_everywhere(self):
        from services.bug_report import redact_personal_data

        inner = {
            "debug": {
                "text_sample": "Mario R.\nDRIVER\nDATA:\nM\nMalattia",
                "api_debugs": [{
                    "employee_id": "2460",
                    "calendar_samples": [json.dumps({"employee_id": 2460, "day": "2026-03-31"})],
                }],
            },
            "rows": [{"raw": "LUN 31 \nS\nPresente\n(HPI7)", "value": "8.92"}],
        }
        report = {
            "last_console_message": "GEOINROAD_APP::STATS::" + json.dumps(inner),
            "last_stats_debug": {
                "text_sample": "Mario R.\nDRIVER",
                "expanded_fetches": [{"url": "/geoinroad_api/planner/route?day=2026-09-01&employee=2460"}],
            },
            "daily_totals": [{"day": "2026-03-31", "h": 8.92, "s": "lavorato"}],
        }

        cleaned = redact_personal_data(report)
        text = json.dumps(cleaned, ensure_ascii=False)

        self.assertNotIn("Mario", text)
        self.assertNotIn("2460", text)
        # Quello che serve alla diagnosi resta.
        self.assertIn("Presente", text)
        self.assertIn("8.92", text)
        self.assertEqual(cleaned["daily_totals"], report["daily_totals"])
        # Il messaggio dello script resta JSON leggibile.
        message = cleaned["last_console_message"]
        parsed = json.loads(message[len("GEOINROAD_APP::STATS::"):])
        self.assertEqual(parsed["debug"]["text_sample"], "[rimosso]")
        # Il report originale non viene modificato.
        self.assertIn("Mario", report["last_stats_debug"]["text_sample"])

    def test_injection_errors_never_show_the_script(self):
        # 1.4.1: lo script contiene utente e password; il testo di un errore
        # della WebView puo' ripeterlo, e la riga di stato va nei report bug.
        source = Path("main.py").read_text(encoding="utf-8")
        body = re.search(
            r"async def inject_automation\(\) -> None:\n(?P<body>.*?)(?=\n    [a-z_]+ = |\n    async def |\n    def )",
            source,
            flags=re.S,
        ).group("body")
        self.assertIn("type(exc).__name__", body)
        self.assertNotRegex(body, r"\{exc\}|\{exc!|str\(exc\)")

    def test_bug_report_is_redacted_before_saving_or_sending(self):
        source = Path("main.py").read_text(encoding="utf-8")
        body = re.search(
            r"async def report_bug\(\) -> None:\n(?P<body>.*?)(?=\n    async def )",
            source,
            flags=re.S,
        ).group("body")
        self.assertLess(
            body.index("report = redact_personal_data(report)"),
            body.index("save_report("),
        )
