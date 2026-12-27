"""Contract tests for portable periodic-review configuration and prompts."""

from pathlib import Path
import os
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import yaml


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import config_loader


class PortableConfigTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name)

    def write_yaml(self, path: Path, value: dict) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            yaml.safe_dump(value, allow_unicode=True, sort_keys=False),
            encoding="utf-8",
        )
        return path

    def test_load_review_config_precedence_and_recursive_merge(self):
        project_config = self.write_yaml(
            self.project / "review.config.yaml",
            {
                "workspace": {"name": "project-file"},
                "runner": {"model": "project-model"},
            },
        )
        env_config = self.write_yaml(
            self.project / "env.yaml",
            {
                "workspace": {"name": "environment-file"},
                "storage": {"backend": "s3"},
            },
        )
        explicit_config = self.write_yaml(
            self.project / "explicit.yaml",
            {"workspace": {"name": "explicit-file"}},
        )

        with patch.dict(
            os.environ, {"PERIODIC_REVIEW_CONFIG": str(env_config)}, clear=False
        ):
            selected = config_loader.load_review_config(
                self.project, explicit_config
            )
            self.assertEqual(selected["workspace"]["name"], "explicit-file")
            self.assertEqual(selected["storage"]["backend"], "local")
            self.assertFalse(selected["runner"]["lock_model"])

            selected = config_loader.load_review_config(self.project)
            self.assertEqual(selected["workspace"]["name"], "environment-file")
            self.assertEqual(selected["storage"]["backend"], "s3")
            self.assertEqual(selected["runner"]["model"], "gemini-4-neon-high")

            del os.environ["PERIODIC_REVIEW_CONFIG"]
            selected = config_loader.load_review_config(self.project)
            self.assertEqual(selected["workspace"]["name"], "project-file")
            self.assertEqual(selected["runner"]["model"], "project-model")
            self.assertEqual(selected["workspace"]["memory_dir"], "memory")
            self.assertEqual(selected["workspace"]["data_dir"], "data")

        project_config.unlink()
        selected = config_loader.load_review_config(self.project)
        self.assertEqual(selected["feishu"]["enabled"], False)
        self.assertEqual(selected["storage"]["backend"], "local")
        self.assertEqual(selected["runner"]["lock_model"], False)

    def test_accounts_file_auto_enables_feishu_without_changing_safe_defaults(self):
        accounts = self.project / "feishu/身份/accounts.yaml"
        accounts.parent.mkdir(parents=True)
        accounts.write_text("accounts: {}\n", encoding="utf-8")

        config = config_loader.load_review_config(self.project)

        self.assertTrue(config["feishu"]["enabled"])
        self.assertEqual(config["storage"]["backend"], "local")
        self.assertFalse(config["runner"]["lock_model"])

    def test_resolve_binary_uses_config_env_path_then_user_local_fallback(self):
        home = self.project / "home"
        user_local = home / ".local/bin/agy"
        user_local.parent.mkdir(parents=True)
        user_local.write_text("#!/bin/sh\n", encoding="utf-8")

        with patch.dict(
            os.environ, {"FIXTURE_AGY": "/env/bin/agy"}, clear=False
        ), patch.object(config_loader.shutil, "which", return_value="/path/agy"):
            self.assertEqual(
                config_loader.resolve_binary(
                    "agy", configured="/configured/agy", env_var="FIXTURE_AGY"
                ),
                Path("/configured/agy"),
            )
            self.assertEqual(
                config_loader.resolve_binary("agy", env_var="FIXTURE_AGY"),
                Path("/env/bin/agy"),
            )

        with patch.dict(os.environ, {}, clear=True), patch.object(
            config_loader.shutil, "which", return_value="/path/agy"
        ):
            self.assertEqual(
                config_loader.resolve_binary("agy", env_var="FIXTURE_AGY"),
                Path("/path/agy"),
            )

        with patch.dict(os.environ, {}, clear=True), patch.object(
            config_loader.shutil, "which", return_value=None
        ), patch.object(config_loader.Path, "home", return_value=home):
            self.assertEqual(
                config_loader.resolve_binary("agy", env_var="FIXTURE_AGY"),
                user_local,
            )

    def test_render_prompt_prefers_override_and_renders_standard_and_extra_variables(self):
        override_dir = self.project / "prompt-overrides"
        override_dir.mkdir()
        (override_dir / "fixture.md").write_text(
            (
                "{{owner_name}}|{{workspace_name}}|{{weekly_report_guide}}|"
                "{{baseline_path}}|{{asr_glossary_block}}|{{html_slide_skill}}|"
                "{{extra_value}}"
            ),
            encoding="utf-8",
        )
        config = {
            "workspace": {"name": "FixtureWorkspace"},
            "owner": {"name": "Fixture Owner"},
            "review": {
                "prompt_overrides_dir": "prompt-overrides",
                "weekly_report_guide": "guides/weekly.md",
                "baseline_path": "data/baseline.md",
                "asr_glossary": ["term-a -> correction-a"],
                "html_slide_skill_path": "skills/slides",
            },
        }

        rendered = config_loader.render_prompt(
            "fixture.md",
            self.project,
            config,
            extra_vars={"extra_value": "extra-fixture"},
        )

        self.assertIn("Fixture Owner", rendered)
        self.assertIn("FixtureWorkspace", rendered)
        self.assertIn("guides/weekly.md", rendered)
        self.assertIn("data/baseline.md", rendered)
        self.assertIn("term-a -> correction-a", rendered)
        self.assertIn("skills/slides", rendered)
        self.assertIn("extra-fixture", rendered)
        self.assertNotIn("{{owner_name}}", rendered)
        self.assertNotIn("{{workspace_name}}", rendered)
        self.assertNotIn("{{extra_value}}", rendered)

    def test_render_prompt_falls_back_to_builtin_template(self):
        config = {
            "workspace": {"name": "FixtureWorkspace"},
            "owner": {"name": "Fixture Owner"},
            "review": {"prompt_overrides_dir": "missing-overrides"},
        }

        rendered = config_loader.render_prompt(
            "meeting-slice.md", self.project, config
        )

        self.assertIsInstance(rendered, str)
        self.assertTrue(rendered.strip())
        self.assertNotIn("{{owner_name}}", rendered)
        self.assertNotIn("{{workspace_name}}", rendered)


if __name__ == "__main__":
    unittest.main()
