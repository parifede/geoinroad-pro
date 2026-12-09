import tomllib
import unittest
from pathlib import Path

_NOTICE = "Required Notice: Copyright 2026 parifede (https://github.com/parifede)"


class LicenseTest(unittest.TestCase):
    """La licenza e' la stessa ovunque: file, README, pyproject."""

    def test_license_file_is_the_official_polyform_noncommercial(self):
        text = Path("LICENSE.md").read_text(encoding="utf-8")
        self.assertTrue(text.startswith(_NOTICE + "\n"))
        self.assertIn("# PolyForm Noncommercial License 1.0.0", text)
        self.assertIn("<https://polyformproject.org/licenses/noncommercial/1.0.0>", text)
        # Le parti che contano: niente uso commerciale, fork permessi.
        self.assertIn("Any noncommercial purpose is a permitted purpose.", text)
        self.assertIn("make changes and new works based on the software for any permitted purpose", text)

    def test_pyproject_declares_the_same_license(self):
        project = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))["project"]
        self.assertEqual(project["license"], "PolyForm-Noncommercial-1.0.0")
        self.assertEqual(project["license-files"], ["LICENSE.md"])

    def test_readme_explains_it_simply(self):
        readme = Path("README.md").read_text(encoding="utf-8")
        section = readme[readme.index("## Licenza"):]
        self.assertIn("PolyForm Noncommercial 1.0.0", section)
        self.assertIn("**parifede**", section)
        self.assertIn("Un'azienda non può", section)
        self.assertIn("Permesso in più dell'autore", section)


if __name__ == "__main__":
    unittest.main()
