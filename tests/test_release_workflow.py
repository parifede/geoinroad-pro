import unittest
from pathlib import Path


class ReleaseWorkflowTest(unittest.TestCase):
    def test_release_tag_points_at_the_built_commit(self):
        # Con "Run workflow" su un branch il tag finiva su master (codice
        # vecchio) mentre l'APK veniva dal branch: ora segue il commit.
        source = Path(".github/workflows/release.yml").read_text(encoding="utf-8")
        self.assertIn("target_commitish: ${{ github.sha }}", source)

    def test_release_runs_on_lowercase_v_tags(self):
        source = Path(".github/workflows/release.yml").read_text(encoding="utf-8")
        self.assertIn('- "v*"', source)


if __name__ == "__main__":
    unittest.main()
