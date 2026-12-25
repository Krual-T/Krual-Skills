"""Contract tests for the self-contained HTML slide deck builder."""

import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


SKILL_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = SKILL_ROOT / "scripts" / "build_deck.py"
SPEC = importlib.util.spec_from_file_location("build_deck_v3", SCRIPT)
builder = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(builder)


def deck_spec(mode):
    return {
        "title": f"Fixture {mode} deck",
        "mode": mode,
        "meta": {"date": "2026-12-25", "owner": "fixture"},
        "slides": [
            {
                "title": "Fixture opening",
                "notes": "fixture speaker note",
                "body": "Fixture body",
            }
        ],
    }


class BuildDeckTests(unittest.TestCase):
    def assert_self_contained_contract(self, html, mode):
        self.assertIn("1280px", html)
        self.assertIn("720px", html)
        self.assertIn(".notes-drawer", html)
        self.assertIn("ArrowLeft", html)
        self.assertIn("ArrowRight", html)
        self.assertIn("Space", html)
        self.assertIn("Home", html)
        self.assertIn("End", html)
        self.assertIn("notes-drawer", html)
        self.assertIn("Fixture", html)
        self.assertIn(mode, html)
        self.assertIsNone(
            re.search(r"""(?:src|href)\s*=\s*["']https?://""", html),
            html,
        )
        self.assertNotIn("http://", html)
        self.assertNotIn("https://", html)

    def test_render_deck_supports_sync_and_sharing_as_single_files(self):
        for mode in ("sync", "sharing"):
            with self.subTest(mode=mode):
                html = builder.render_deck(deck_spec(mode))
                self.assertIsInstance(html, str)
                self.assertTrue(html.lstrip().lower().startswith("<!doctype html"))
                self.assert_self_contained_contract(html, mode)

    def test_cli_writes_the_same_self_contained_html_contract(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            input_path = root / "spec.json"
            output_path = root / "deck.html"
            input_path.write_text(
                json.dumps(deck_spec("sharing"), ensure_ascii=False), encoding="utf-8"
            )
            subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT),
                    "--input",
                    str(input_path),
                    "--output",
                    str(output_path),
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            self.assertTrue(output_path.is_file())
            self.assert_self_contained_contract(
                output_path.read_text(encoding="utf-8"), "sharing"
            )


if __name__ == "__main__":
    unittest.main()
