"""Gemini runner contract tests for portable model and binary selection."""

import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import urllib.request


SCRIPT = (
    Path(__file__).resolve().parents[1] / "scripts" / "gemini_runner.py"
)
SPEC = importlib.util.spec_from_file_location("gemini_runner_v3", SCRIPT)
runner = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(runner)


class FakeHTTPResponse:
    def __init__(self, payload):
        self.payload = json.dumps(payload).encode("utf-8")

    def read(self):
        return self.payload

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False


class GeminiRunnerTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name)

    def test_headless_runner_uses_only_neon_high_and_passes_schema(self):
        calls = []

        def fake_run(command, **kwargs):
            calls.append((list(command), kwargs))
            return subprocess.CompletedProcess(
                command,
                0,
                '{"status":"ok"}',
                "",
            )

        schema = {"type": "object", "required": ["status"]}
        with patch.object(runner.subprocess, "run", side_effect=fake_run):
            output = runner.run_headless_neon(
                "return fixture JSON",
                schema=schema,
                cwd=self.project,
                timeout=17,
            )

        self.assertEqual(output, '{"status":"ok"}')
        self.assertEqual(len(calls), 1)
        command, kwargs = calls[0]
        self.assertIn("--model", command)
        self.assertEqual(command[command.index("--model") + 1], "gemini-4-neon-high")
        self.assertIn("--mode", command)
        self.assertEqual(command[command.index("--mode") + 1], "plan")
        self.assertIn("--dangerously-skip-permissions", command)
        self.assertIn("--json-schema", command)
        self.assertEqual(
            json.loads(command[command.index("--json-schema") + 1]), schema
        )
        self.assertNotIn("codex", " ".join(command).lower())
        self.assertEqual(Path(kwargs["cwd"]), self.project)
        self.assertEqual(kwargs["timeout"], 17)

    def test_selected_model_precedence_is_override_env_config_then_default(self):
        config = {
            "runner": {
                "model": "configured-model",
                "lock_model": False,
            }
        }
        with patch.dict(
            os.environ,
            {"PERIODIC_REVIEW_GEMINI_MODEL": "environment-model"},
            clear=False,
        ):
            self.assertEqual(
                runner._selected_model("override-model", config=config),
                "override-model",
            )
            self.assertEqual(
                runner._selected_model(config=config), "environment-model"
            )

        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(
                runner._selected_model(config=config), "configured-model"
            )
            self.assertEqual(
                runner._selected_model(
                    config={"runner": {"lock_model": False}}
                ),
                runner.DEFAULT_GEMINI_MODEL,
            )

    def test_lock_model_false_allows_custom_model_and_true_rejects_mismatch(self):
        self.assertEqual(
            runner._selected_model(
                "fixture-model",
                config={"runner": {"model": "configured-model", "lock_model": False}},
            ),
            "fixture-model",
        )
        self.assertEqual(
            runner._selected_model(
                runner.DEFAULT_GEMINI_MODEL,
                config={"runner": {"lock_model": True}},
            ),
            runner.DEFAULT_GEMINI_MODEL,
        )
        with self.assertRaises(ValueError):
            runner._selected_model(
                "fixture-model",
                config={
                    "runner": {
                        "model": runner.DEFAULT_GEMINI_MODEL,
                        "lock_model": True,
                    }
                },
            )

    def test_runner_source_has_no_machine_specific_home_literal(self):
        source = Path(runner.__file__).read_text(encoding="utf-8")
        machine_home = "/".join(("", "home", "S" + "haokun.Tang"))
        self.assertNotIn(machine_home, source)

    def test_runner_resolve_binary_exposes_same_four_level_discovery(self):
        home = self.project / "home"
        fallback = home / ".local/bin/agy"
        fallback.parent.mkdir(parents=True)
        fallback.write_text("#!/bin/sh\n", encoding="utf-8")

        with patch.dict(os.environ, {"FIXTURE_AGY": "/env/agy"}, clear=False), patch.object(
            shutil, "which", return_value="/path/agy"
        ):
            self.assertEqual(
                runner.resolve_binary("agy", "/configured/agy", "FIXTURE_AGY"),
                Path("/configured/agy"),
            )
            self.assertEqual(
                runner.resolve_binary("agy", "", "FIXTURE_AGY"),
                Path("/env/agy"),
            )

        with patch.dict(os.environ, {}, clear=True), patch.object(
            shutil, "which", return_value="/path/agy"
        ):
            self.assertEqual(
                runner.resolve_binary("agy", "", "FIXTURE_AGY"),
                Path("/path/agy"),
            )

        with patch.dict(os.environ, {}, clear=True), patch.object(
            shutil, "which", return_value=None
        ), patch.object(Path, "home", return_value=home):
            self.assertEqual(
                runner.resolve_binary("agy", "", "FIXTURE_AGY"),
                fallback,
            )

    def test_yard_mcp_json_rpc_has_antigravity_and_neon_hard_locks(self):
        requests = []

        def fake_urlopen(request, timeout=None):
            body = json.loads(request.data.decode("utf-8"))
            requests.append(body)
            if body["method"] == "tools/call":
                result = {
                    "thread_id": "thread-fixture",
                    "title": body["params"]["arguments"]["title"],
                    "opening_reply": "fixture opening",
                }
                return FakeHTTPResponse(
                    {
                        "jsonrpc": "2.0",
                        "id": body["id"],
                        "result": {
                            "structuredContent": result,
                            "content": [
                                {
                                    "type": "text",
                                    "text": json.dumps(result, ensure_ascii=False),
                                }
                            ],
                        },
                    }
                )
            return FakeHTTPResponse(
                {
                    "jsonrpc": "2.0",
                    "id": body["id"],
                    "result": {
                        "protocolVersion": "2024-11-05",
                        "capabilities": {},
                        "serverInfo": {"name": "fixture-yard", "version": "1"},
                    },
                }
            )

        with patch.object(urllib.request, "urlopen", side_effect=fake_urlopen):
            result = runner.create_yard_neon_thread(
                title="🖊️ fixture title",
                prompt="fixture prompt",
                cwd=self.project,
                timeout_ms=321,
                wait=True,
            )

        self.assertEqual(
            result,
            {
                "thread_id": "thread-fixture",
                "title": "🖊️ fixture title",
                "opening_reply": "fixture opening",
            },
        )
        call = next(request for request in requests if request["method"] == "tools/call")
        arguments = call["params"]["arguments"]
        self.assertEqual(call["params"]["name"], "yard_create_thread")
        self.assertEqual(arguments["harness"], "antigravity")
        self.assertEqual(arguments["model"], "gemini-4-neon-high")
        self.assertEqual(arguments["cwd"], str(self.project))
        self.assertEqual(arguments["prompt"], "fixture prompt")
        self.assertTrue(arguments["wait"])
        self.assertEqual(arguments["timeoutMs"], 321)


if __name__ == "__main__":
    unittest.main()
