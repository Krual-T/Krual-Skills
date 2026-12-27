"""v3 review-cycle orchestration and retained closure tests."""

from datetime import date, datetime
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from fake_storage import FakeS3
import review_cycle as cycle


class ArchiveProcessFixture:
    """Only substitutes external CLI boundaries used by archive-day."""

    def __init__(self, project):
        self.project = project
        self.calls = []

    def __call__(self, command, **kwargs):
        args = [str(part) for part in command]
        self.calls.append(args)
        rendered = " ".join(args)
        if args and Path(args[0]).name in {"agy", "codex"}:
            raise AssertionError("archive-day must remain zero-token")
        if any(
            Path(part).name
            in {"codex_records.py", "antigravity_records.py", "git_records.py", "pr_records.py"}
            for part in args
        ):
            return subprocess.CompletedProcess(
                args,
                0,
                json.dumps({"records": [], "failures": [], "context_gaps": []}),
                "",
            )
        if "extract_drafts.py" in rendered:
            return subprocess.CompletedProcess(args, 0, "", "")
        if "export_raw.py" in rendered:
            output = self._output_dir(args)
            if output is not None:
                output.mkdir(parents=True, exist_ok=True)
                (output / "_meta.json").write_text(
                    json.dumps({"current_user": {"open_id": "fixture-owner"}}),
                    encoding="utf-8",
                )
                (output / "raw_group_work.json").write_text(
                    json.dumps(
                        {
                            "ok": True,
                            "chat_id": "oc-fixture-work",
                            "name": "fixture work",
                            "messages": [
                                {
                                    "message_id": "msg-work",
                                    "content": "archive work fixture",
                                }
                            ],
                        }
                    ),
                    encoding="utf-8",
                )
            return subprocess.CompletedProcess(args, 0, "", "")
        if "auth" in rendered:
            return subprocess.CompletedProcess(
                args,
                0,
                json.dumps(
                    {
                        "appId": "fixture-app",
                        "identities": {
                            "user": {"status": "ready", "openId": "fixture-owner"}
                        },
                    }
                ),
                "",
            )
        if "mneme_validate" in rendered:
            return subprocess.CompletedProcess(
                args,
                0,
                json.dumps({"valid": True, "documents": 0, "errors": [], "warnings": []}),
                "",
            )
        return subprocess.CompletedProcess(
            args, 0, json.dumps({"ok": True, "data": {"items": []}}), ""
        )

    @staticmethod
    def _output_dir(args):
        for option in ("--output-dir", "--raw-dir"):
            if option in args:
                return Path(args[args.index(option) + 1])
        return None


class ReviewCycleV3Tests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name)
        self.store = FakeS3()
        scope = self.project / "feishu/scope.yaml"
        scope.parent.mkdir(parents=True)
        scope.write_text(
            """schema_version: 1
auto_discover_unmuted: true
personal:
  open_ids: []
  chat_ids: []
blacklist:
  chat_ids: []
  name_patterns: []
""",
            encoding="utf-8",
        )
        accounts = self.project / "feishu/身份/accounts.yaml"
        accounts.parent.mkdir(parents=True, exist_ok=True)
        accounts.write_text(
            """defaults: {periodic_report: owner}
accounts:
  owner: {lark_profile: fixture, app_id: app, open_id: fixture-owner}
""",
            encoding="utf-8",
        )

    def test_archive_day_is_deterministic_zero_token_and_idempotent(self):
        fixture = ArchiveProcessFixture(self.project)
        target = date(2026, 12, 25)
        with patch.object(subprocess, "run", side_effect=fixture), patch.object(
            cycle, "storage_client", return_value=(self.store, "portable-workspace")
        ):
            first = cycle.run_archive_day(self.project, target)
        self.assertEqual(first["status"], "published")
        self.assertTrue(first["uri"].split("?", 1)[0].endswith("activity_index.json"))
        index_path = self.project / "data/daily_log/2026/12/25/activity_index.json"
        self.assertTrue(index_path.is_file())
        index = json.loads(index_path.read_text(encoding="utf-8"))
        self.assertEqual(index["schema_version"], 2)
        self.assertEqual(index["date"], "2026-12-25")
        self.assertIn("work", index)
        self.assertIn("personal", index)
        self.assertIn("mneme_validation", index)
        self.assertEqual(
            [call for call in fixture.calls if "agy" in " ".join(call)], []
        )

        before = index_path.read_bytes()
        with patch.object(subprocess, "run", side_effect=fixture), patch.object(
            cycle, "storage_client", return_value=(self.store, "portable-workspace")
        ):
            second = cycle.run_archive_day(self.project, target)
        self.assertEqual(second["status"], "already-published")
        self.assertEqual(index_path.read_bytes(), before)

    def test_week_closure_helpers_still_require_confirmation_before_memory_write(self):
        monday = date(2026, 12, 21)
        conversation = "conversation://fixture/week"
        brief_key = cycle.week_key(monday, "brief.md")
        brief_version = "fixture-week-brief"
        self.store.seed(
            brief_key,
            "# 周复盘简报 2026-W52\n\nfixture brief\n".encode("utf-8"),
            version=brief_version,
        )
        context_key = cycle.week_key(monday, "baseline_or_context.json")
        context_version = "fixture-week-context"
        self.store.seed(
            context_key,
            json.dumps({"week": "2026-W52", "thread_id": "fixture-week"}).encode(),
            version=context_version,
        )
        brief_uri = f"s3://portable-workspace/{brief_key}?versionId={brief_version}"
        context_uri = f"s3://portable-workspace/{context_key}?versionId={context_version}"
        candidate = self.project / "candidate.md"
        candidate.write_text(
            f"""---
type: Note
title: 2026-W52 周复盘
status: stable
description: fixture weekly review candidate
sources:
  - id: weekly-brief
    resource: {brief_uri}
  - id: weekly-context
    resource: {context_uri}
  - id: owner
    resource: conversation://fixture/week
---

# 2026-W52 周复盘

fixture candidate
""",
            encoding="utf-8",
        )
        with patch.object(
            cycle, "storage_client", return_value=(self.store, "portable-workspace")
        ):
            with self.assertRaises(ValueError):
                cycle.plan_mneme_week(
                    self.project,
                    monday,
                    candidate,
                    conversation=conversation,
                    closed=False,
                )
            edit = cycle.plan_mneme_week(
                self.project,
                monday,
                candidate,
                conversation=conversation,
                closed=True,
            )
            self.assertEqual(edit["path"], "/episodic/weeks/2026/2026-W52/review.md")
            target = self.project / "memory/episodic/weeks/2026/2026-W52/review.md"
            self.assertFalse(target.exists())
            self.assertEqual(
                cycle.publish_week(
                    self.project,
                    monday,
                    candidate,
                    conversation=conversation,
                    closed=True,
                ),
                target,
            )
        self.assertEqual(target.read_bytes(), candidate.read_bytes())

    def test_v3_week_resolution_and_plan_mneme_week_with_context_bundle_only(self):
        monday = date(2026, 12, 21)
        friday = datetime.fromisoformat("2026-12-25T18:00:00+08:00")
        saturday_night = datetime.fromisoformat("2026-12-26T20:30:00+08:00")
        sunday_early = datetime.fromisoformat("2026-12-27T00:30:00+08:00")

        with self.assertRaises(ValueError):
            cycle.resolve_week("2026-W52", friday)
        self.assertEqual(cycle.resolve_week("2026-W52", saturday_night), monday)
        self.assertEqual(cycle.resolve_week("2026-W52", sunday_early), monday)

        context_key = cycle.week_key(monday, "baseline_or_context.json")
        context_version = "fixture-v3-context-v1"
        context_uri = f"s3://portable-workspace/{context_key}?versionId={context_version}"
        local_context = self.project / context_key
        local_context.parent.mkdir(parents=True, exist_ok=True)
        local_context.write_text(
            json.dumps({"week": "2026-W52", "context_uri": context_uri}),
            encoding="utf-8",
        )
        self.store.seed(
            context_key,
            json.dumps({"week": "2026-W52", "context_uri": context_uri}).encode("utf-8"),
            version="fixture-v3-context-v2",
        )

        conversation = "conversation://fixture/v3-week"
        candidate = self.project / "candidate_v3.md"
        candidate.write_text(
            f"""---
type: Note
title: 2026-W52 周期复盘
status: stable
description: v3 weekly review candidate without legacy brief.md
sources:
  - resource: {context_uri}
    title: v3 weekly context
  - resource: {conversation}
    title: closing conversation
---

# 2026-W52 周期复盘

v3 fixture content
""",
            encoding="utf-8",
        )

        with patch.object(
            cycle, "storage_client", return_value=(self.store, "portable-workspace")
        ):
            info = cycle.show_week(self.project, monday)
            self.assertEqual(info["week"], "2026-W52")
            self.assertIn("context_uri", info)
            edit = cycle.plan_mneme_week(
                self.project,
                monday,
                candidate,
                conversation=conversation,
                closed=True,
            )
            self.assertEqual(edit["path"], "/episodic/weeks/2026/2026-W52/review.md")


if __name__ == "__main__":
    unittest.main()
