"""Antigravity transcript ownership, redaction, and multi-repository tests."""

import importlib.util
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


ROOT = Path(__file__).resolve().parents[1]
ANTIGRAVITY_SCRIPT = ROOT / "sources/antigravity/antigravity_records.py"
CODEX_SCRIPT = ROOT / "sources/codex/codex_records.py"
PROJECTS_JSON = ROOT / "sources/projects.json"


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


antigravity = load_module("antigravity_records_v3", ANTIGRAVITY_SCRIPT)
codex = load_module("codex_records_v3", CODEX_SCRIPT)


START = "2026-12-25T08:00:00+08:00"
END = "2026-12-25T18:00:00+08:00"


class AntigravityAndProjectsTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        self.agy = self.home / "antigravity"
        self.cache = self.agy / "cache"
        self.cache.mkdir(parents=True)
        self.brain = self.agy / "brain"
        self.brain.mkdir()
        self.portable_workspace = self.home / "Projects/PortableWorkspace"
        self.agent_yard = self.home / "Projects/agent-yard"
        self.portable_workspace.mkdir(parents=True)
        self.agent_yard.mkdir(parents=True)

    def _write_metadata_and_transcript(self):
        conv_id = "conv-yard-fixture"
        metadata = {
            "conversations": [
                {
                    "id": conv_id,
                    "conversation_id": conv_id,
                    "title": "fixture yard conversation",
                    "WorkspaceURIs": [
                        str(self.portable_workspace),
                        str(self.agent_yard),
                    ],
                    "Tags": [],
                },
                {
                    "id": "conv-auto-fixture",
                    "conversation_id": "conv-auto-fixture",
                    "title": "auto fixture",
                    "WorkspaceURIs": [str(self.agent_yard)],
                    "Tags": ["periodic-review-auto"],
                },
            ]
        }
        (self.cache / "conversation_metadata.json").write_text(
            json.dumps(metadata, ensure_ascii=False), encoding="utf-8"
        )
        transcript_dir = (
            self.brain / conv_id / ".system_generated/logs"
        )
        transcript_dir.mkdir(parents=True)
        rows = [
            {
                "timestamp": START,
                "role": "user",
                "text": (
                    "<ADDITIONAL_METADATA>{\"cwd\":\"fixture\"}</ADDITIONAL_METADATA>"
                    "<USER_REQUEST>Build the fixture and keep it redacted.</USER_REQUEST>"
                ),
                "message": (
                    "<ADDITIONAL_METADATA>{\"cwd\":\"fixture\"}</ADDITIONAL_METADATA>"
                    "<USER_REQUEST>Build the fixture and keep it redacted.</USER_REQUEST>"
                ),
            },
            {
                "timestamp": "2026-12-25T08:01:00+08:00",
                "role": "assistant",
                "phase": "analysis",
                "text": "internal reasoning must be skipped",
            },
            {
                "timestamp": "2026-12-25T08:02:00+08:00",
                "role": "assistant",
                "phase": "final",
                "text": "Done. Authorization: Bearer TEST_FIXTURE_TOKEN",
                "message": "Done. Authorization: Bearer TEST_FIXTURE_TOKEN",
            },
        ]
        (transcript_dir / "transcript.jsonl").write_text(
            "\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n",
            encoding="utf-8",
        )
        return conv_id

    def test_mult_workspace_transcript_has_one_business_owner_and_is_redacted(self):
        conv_id = self._write_metadata_and_transcript()
        all_sources = [
            {
                "id": "local-portable-workspace",
                "antigravity_root": str(self.agy),
                "session_project_roots": [str(self.portable_workspace)],
            },
            {
                "id": "local-agent-yard",
                "antigravity_root": str(self.agy),
                "session_project_roots": [str(self.agent_yard)],
            },
        ]
        yard = antigravity.read_antigravity_records(
            all_sources[1],
            START,
            END,
            all_sources=all_sources,
        )
        portable_workspace = antigravity.read_antigravity_records(
            all_sources[0],
            START,
            END,
            all_sources=all_sources,
        )

        self.assertEqual(len(yard["records"]), 2)
        self.assertEqual(portable_workspace["records"], [])
        self.assertEqual(
            {record["role"] for record in yard["records"]}, {"user", "assistant"}
        )
        self.assertTrue(all(record["thread_id"] == conv_id for record in yard["records"]))
        rendered = json.dumps(yard, ensure_ascii=False)
        self.assertIn("Build the fixture and keep it redacted.", rendered)
        self.assertIn("[REDACTED]", rendered)
        for forbidden in (
            "<USER_REQUEST>",
            "</USER_REQUEST>",
            "<ADDITIONAL_METADATA>",
            "TEST_FIXTURE_TOKEN",
            "internal reasoning must be skipped",
        ):
            self.assertNotIn(forbidden, rendered)

    def test_cli_emits_the_same_structured_record_contract(self):
        self._write_metadata_and_transcript()
        source = {
            "id": "local-agent-yard",
            "antigravity_root": str(self.agy),
            "session_project_roots": [str(self.agent_yard)],
        }
        result = subprocess.run(
            [
                sys.executable,
                str(ANTIGRAVITY_SCRIPT),
                "--source-json",
                json.dumps(source),
                "--start",
                START,
                "--end",
                END,
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        payload = json.loads(result.stdout)
        self.assertEqual(set(payload), {"records", "failures", "context_gaps"})
        self.assertEqual(len(payload["records"]), 2)
        self.assertTrue(all(row["kind"] == "message" for row in payload["records"]))

    def test_projects_config_and_codex_parent_root_cover_nested_worktree(self):
        root = self.home / "research-platform"
        worktree = root / "worktrees" / "cite-fix"
        config = {
            "sources": [
                {
                    "id": "fixture-research-backend",
                    "session_project_roots": [str(root)],
                }
            ]
        }
        project_config = self.home / "projects.json"
        project_config.write_text(
            json.dumps(config, ensure_ascii=False), encoding="utf-8"
        )
        loaded = json.loads(project_config.read_text(encoding="utf-8"))
        backend = loaded["sources"][0]
        self.assertIn(str(root), backend["session_project_roots"])
        self.assertTrue(
            any(
                str(worktree).startswith(prefix.rstrip("/") + "/")
                for prefix in backend["session_project_roots"]
            )
        )

        sessions = self.home / "sessions"
        sessions.mkdir()
        path = sessions / "fixture-project.jsonl"
        path.write_text(
            "\n".join(
                [
                    json.dumps(
                        {
                            "type": "session_meta",
                            "timestamp": START,
                            "payload": {
                                "id": "fixture-project-fixture",
                                "cwd": str(worktree),
                            },
                        }
                    ),
                    json.dumps(
                        {
                            "type": "response_item",
                            "timestamp": "2026-12-25T08:05:00+08:00",
                            "payload": {
                                "type": "message",
                                "role": "user",
                                "content": [{"type": "input_text", "text": "cite-fix"}],
                            },
                        }
                    ),
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        result = codex.read_records(
            {
                "id": "fixture-research-backend",
                "session_roots": [str(sessions)],
                "session_project_roots": [
                    str(root)
                ],
            },
            START,
            END,
        )
        self.assertEqual([row["text"] for row in result["records"]], ["cite-fix"])
        self.assertEqual(result["failures"], [])


if __name__ == "__main__":
    unittest.main()
