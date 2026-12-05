import unittest
from pathlib import Path


class SourcesCompileTest(unittest.TestCase):
    """Molti test leggono main.py come testo: questo verifica che ogni file
    Python dell'app sia almeno valido (un errore di rientro bloccherebbe
    l'app all'avvio senza che gli altri test se ne accorgano)."""

    def test_every_app_file_compiles(self):
        files = [Path("main.py"), Path("app_config.py"), Path("app_state.py")]
        files += sorted(Path("services").glob("*.py")) + sorted(Path("views").glob("*.py"))
        for path in files:
            with self.subTest(path=str(path)):
                compile(path.read_text(encoding="utf-8"), str(path), "exec")


if __name__ == "__main__":
    unittest.main()
