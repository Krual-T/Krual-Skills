"""Blind contract tests for workspace-bootstrap and its public scope manifest."""

import json
import os
from pathlib import Path
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "workspace-bootstrap" / "bootstrap.py"
SCOPES = ROOT / "workspace-bootstrap" / "feishu-scopes.json"


class BootstrapContractTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.workspace = Path(self.temp.name) / "fixture-workspace"

    def run_bootstrap(self, *extra: str) -> tuple[subprocess.CompletedProcess, dict]:
        result = subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "--workspace",
                str(self.workspace),
                "--skills-root",
                str(ROOT),
                "--json",
                *extra,
            ],
            capture_output=True,
            text=True,
        )
        report = json.loads(result.stdout) if result.stdout.strip() else {}
        return result, report

    @staticmethod
    def snapshot(root: Path) -> dict[str, tuple]:
        if not root.exists():
            return {}
        result = {}
        for path in sorted(root.rglob("*")):
            relative = str(path.relative_to(root))
            if path.is_symlink():
                result[relative] = ("symlink", os.readlink(path))
            elif path.is_file():
                result[relative] = ("file", path.read_bytes(), path.stat().st_mode)
        return result

    def test_dry_run_reports_without_writing_anything(self):
        before = self.snapshot(self.workspace)

        result, report = self.run_bootstrap(
            "--owner",
            "Fixture Owner",
            "--handle",
            "fixture",
            "--workspace-name",
            "FixtureWorkspace",
            "--with-review",
            "--with-codex-guards",
            "--dry-run",
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(report["dry_run"])
        self.assertIn("created", report)
        self.assertIn("skipped", report)
        self.assertIn("symlinks", report)
        self.assertEqual(self.snapshot(self.workspace), before)

    def test_first_run_creates_templates_links_review_files_and_codex_guard(self):
        result, report = self.run_bootstrap(
            "--owner",
            "Fixture Owner",
            "--handle",
            "fixture",
            "--workspace-name",
            "FixtureWorkspace",
            "--with-review",
            "--with-codex-guards",
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        for relative in (
            "Soul.md",
            "AGENTS.md",
            "review.config.yaml",
            "feishu/scope.yaml",
            "sources/projects.json",
            ".codex/config.toml",
            ".codex/codex-rg-guard.py",
        ):
            self.assertTrue((self.workspace / relative).exists(), relative)

        review_config = (self.workspace / "review.config.yaml").read_text(
            encoding="utf-8"
        )
        self.assertIn("Fixture Owner", review_config)
        self.assertIn("FixtureWorkspace", review_config)
        links = [
            path
            for path in (self.workspace / ".agents/skills").rglob("*")
            if path.is_symlink()
        ]
        self.assertTrue(links, report)
        config = (self.workspace / ".codex/config.toml").read_text(encoding="utf-8")
        self.assertIn(str(self.workspace), config)
        machine_home = "/".join(("", "home", "S" + "haokun.Tang"))
        self.assertNotIn(machine_home, config)
        guard = self.workspace / ".codex/codex-rg-guard.py"
        self.assertTrue(guard.stat().st_mode & stat.S_IXUSR)
        generated_files = [
            path
            for path in self.workspace.rglob("*")
            if path.is_file() and not path.is_symlink()
        ]
        for path in generated_files:
            text = path.read_text(encoding="utf-8", errors="ignore")
            self.assertNotIn(machine_home, text, str(path))

    def test_second_run_is_idempotent_and_force_can_replace_existing_files(self):
        first, _ = self.run_bootstrap(
            "--owner",
            "Fixture Owner",
            "--handle",
            "fixture",
            "--with-review",
            "--with-codex-guards",
        )
        self.assertEqual(first.returncode, 0, first.stderr)
        protected = (
            "Soul.md",
            "AGENTS.md",
            "review.config.yaml",
            "feishu/scope.yaml",
            "sources/projects.json",
            ".codex/config.toml",
        )
        sentinels = {}
        for relative in protected:
            path = self.workspace / relative
            sentinel = f"preserve-{relative}\n".encode("utf-8")
            path.write_bytes(sentinel)
            sentinels[relative] = sentinel

        second, report = self.run_bootstrap(
            "--owner",
            "Replacement Owner",
            "--handle",
            "replacement",
            "--with-review",
            "--with-codex-guards",
        )
        self.assertEqual(second.returncode, 0, second.stderr)
        skipped = json.dumps(report.get("skipped", []), ensure_ascii=False)
        for relative, sentinel in sentinels.items():
            self.assertEqual((self.workspace / relative).read_bytes(), sentinel)
            self.assertIn(relative, skipped)

        forced, _ = self.run_bootstrap(
            "--owner",
            "Replacement Owner",
            "--handle",
            "replacement",
            "--with-review",
            "--with-codex-guards",
            "--force",
        )
        self.assertEqual(forced.returncode, 0, forced.stderr)
        self.assertNotEqual((self.workspace / "Soul.md").read_bytes(), sentinels["Soul.md"])
        self.assertNotEqual(
            (self.workspace / "review.config.yaml").read_bytes(),
            sentinels["review.config.yaml"],
        )

    def test_feishu_scope_manifest_is_valid_and_contains_all_required_scopes(self):
        payload = json.loads(SCOPES.read_text(encoding="utf-8"))
        self.assertIsInstance(payload, dict)
        self.assertIn("tenant", payload["scopes"])
        self.assertIn("user", payload["scopes"])
        self.assertEqual(
            len(payload["scopes"]["tenant"]),
            len(set(payload["scopes"]["tenant"])),
        )
        self.assertEqual(
            len(payload["scopes"]["user"]),
            len(set(payload["scopes"]["user"])),
        )
        self.assertTrue(
            {
                "im:message",
                "im:message:send_as_bot",
            }.issubset(payload["scopes"]["tenant"])
        )
        self.assertTrue(
            {
                "offline_access",
                "calendar:calendar:read",
                "calendar:calendar.event:read",
                "vc:meeting.search:read",
                "vc:note:read",
                "minutes:minutes.artifacts:read",
                "task:task:read",
                "search:docs:read",
                "drive:drive",
                "component:selector",
                "component:user_profile",
                "contact:user.base:readonly",
            }.issubset(payload["scopes"]["user"])
        )

    def test_public_directories_contain_no_personal_literals(self):
        forbidden = (
            "Shaokun",
            "tangshaokun",
            "少坤",
            "蛋炒饭",
            "采方",
            "W49-W51",
            "xiaoxin",
        )
        roots = (
            ROOT / "skills/write-dev-plan",
            ROOT / "skills/periodic-review",
            ROOT / "workspace-bootstrap",
        )
        files = []
        for root in roots:
            self.assertTrue(root.exists(), str(root))
            files.extend(path for path in root.rglob("*") if path.is_file())
        html_agents = ROOT / "skills/html-slide-deck/tests/AGENTS.md"
        self.assertTrue(html_agents.is_file(), str(html_agents))
        files.append(html_agents)
        current_test = Path(__file__).resolve()
        leaked = {}
        for path in files:
            if (
                not path.exists()
                or path.resolve() == current_test
                or "__pycache__" in path.parts
                or path.suffix == ".pyc"
            ):
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            hits = [token for token in forbidden if token in text]
            if hits:
                leaked[str(path.relative_to(ROOT))] = hits
        self.assertEqual(leaked, {})


if __name__ == "__main__":
    unittest.main()
