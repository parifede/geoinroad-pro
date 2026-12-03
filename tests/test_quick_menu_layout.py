import unittest
from pathlib import Path


class QuickMenuLayoutTest(unittest.TestCase):
    def test_menu_button_keeps_clearance_from_virtual_navigation_bar(self):
        source = Path("views/web_view.py").read_text(encoding="utf-8")
        # Il menu sta dentro la SafeArea, che tiene gia' conto della barra
        # di Android: il tasto puo' stare piu' in basso (32 invece di 56)
        # e il pannello si apre sempre 88 sopra il tasto.
        self.assertIn("bottom=32", source)
        self.assertIn("bottom=120", source)
        self.assertIn("content=webview_stack", source)
        self.assertNotIn("bottom=24", source)

    def test_menu_offers_credentials_shortcut_for_password_changes(self):
        source = Path("views/web_view.py").read_text(encoding="utf-8")
        self.assertIn('"Credenziali", on_open_vault', source)


if __name__ == "__main__":
    unittest.main()
