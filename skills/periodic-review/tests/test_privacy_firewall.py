"""v3 work/personal firewall tests.

The Lark CLI is the only substituted boundary here.  Scope classification,
staging, and bundle construction all execute their real implementations.
"""

from datetime import datetime
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import review_cycle as cycle
import review_sources as sources


WORK_MARKER = "work-fixture-marker-7e5c"
PERSONAL_MARKER = "personal-fixture-marker-9a1d"
PERSONAL_OPEN_ID = "ou_c15f6ed39a4be144d7fe848a288f435b"
PERSONAL_CHAT_ID = "oc_e87987c66ffb4464369f1495192d254a"


class LarkCollectionFixture:
    """Process-boundary fixture for export_raw and dynamic chat discovery."""

    def __init__(self):
        self.calls = []

    def __call__(self, command, **kwargs):
        args = [str(part) for part in command]
        self.calls.append(args)
        rendered = " ".join(args)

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

        if "extract_drafts.py" in rendered:
            return subprocess.CompletedProcess(args, 0, "", "")

        if "chat-list" in rendered:
            return subprocess.CompletedProcess(
                args,
                0,
                json.dumps(
                    {
                        "data": {
                            "items": [
                                {
                                    "chat_id": "oc_fixture_group_a",
                                    "name": "fixture-group-a",
                                    "chat_type": "group",
                                },
                                {
                                    "chat_id": "oc_fixture-project",
                                    "name": "fixture-group-b",
                                    "chat_type": "group",
                                },
                                {
                                    "chat_id": PERSONAL_CHAT_ID,
                                    "name": "private-contact-fixture",
                                    "chat_type": "p2p",
                                    "open_id": PERSONAL_OPEN_ID,
                                },
                            ],
                            "has_more": False,
                        }
                    },
                    ensure_ascii=False,
                ),
                "",
            )

        output_dir = self._output_dir(args)
        if "export_raw.py" in rendered and output_dir is not None:
            self._write_export(output_dir)
            return subprocess.CompletedProcess(args, 0, "", "")

        if "FIXTURE_GROUP_A" in rendered or "oc_fixture_group_a" in rendered:
            return self._messages(
                args,
                "oc_fixture_group_a",
                "fixture-group-a",
                f"{WORK_MARKER}-fixture_group_a",
            )
        if "fixture-group-b" in rendered or "oc_fixture-project" in rendered:
            return self._messages(args, "oc_fixture-project", "fixture-group-b", f"{WORK_MARKER}-fixture-project")
        if PERSONAL_CHAT_ID in rendered or PERSONAL_OPEN_ID in rendered:
            return self._messages(args, PERSONAL_CHAT_ID, "private-contact-fixture", PERSONAL_MARKER)

        # A no-op successful response keeps unrelated optional Lark readers
        # from turning this focused fixture into a network test.
        return subprocess.CompletedProcess(
            args, 0, json.dumps({"ok": True, "data": {"items": []}}), ""
        )

    @staticmethod
    def _output_dir(args):
        for option in ("--output-dir", "--raw-dir"):
            if option in args:
                return Path(args[args.index(option) + 1])
        return None

    @staticmethod
    def _messages(args, chat_id, name, marker):
        payload = {
            "ok": True,
            "chat_id": chat_id,
            "name": name,
            "messages": [
                {
                    "message_id": f"msg-{chat_id}",
                    "chat_id": chat_id,
                    "create_time": "2026-12-25T08:30:00+08:00",
                    "msg_type": "text",
                    "content": marker,
                }
            ],
        }
        return subprocess.CompletedProcess(
            args, 0, json.dumps(payload, ensure_ascii=False), ""
        )

    @staticmethod
    def _write_export(output_dir):
        output_dir.mkdir(parents=True, exist_ok=True)
        files = {
            "_meta.json": {
                "current_user": {"open_id": "fixture-owner"},
                "included": ["groups", "contacts"],
            },
            "raw_chat_list.json": {
                "ok": True,
                "data": {
                    "items": [
                        {"chat_id": "oc_fixture_group_a", "name": "fixture-group-a"},
                        {"chat_id": "oc_fixture-project", "name": "fixture-group-b"},
                        {
                            "chat_id": PERSONAL_CHAT_ID,
                            "name": "private-contact-fixture",
                            "open_id": PERSONAL_OPEN_ID,
                        },
                    ]
                },
            },
            "raw_group_fixture_group_a.json": {
                "ok": True,
                "chat_id": "oc_fixture_group_a",
                "name": "fixture-group-a",
                "messages": [
                    {
                        "message_id": "msg-oc_fixture_group_a",
                        "chat_id": "oc_fixture_group_a",
                        "content": f"{WORK_MARKER}-fixture_group_a",
                    }
                ],
            },
            "raw_group_fixture-project.json": {
                "ok": True,
                "chat_id": "oc_fixture-project",
                "name": "fixture-group-b",
                "messages": [
                    {
                        "message_id": "msg-oc_fixture-project",
                        "chat_id": "oc_fixture-project",
                        "content": f"{WORK_MARKER}-fixture-project",
                    }
                ],
            },
            "raw_p2p_egg.json": {
                "ok": True,
                "chat_id": PERSONAL_CHAT_ID,
                "name": "private-contact-fixture",
                "open_id": PERSONAL_OPEN_ID,
                "messages": [
                    {
                        "message_id": "msg-personal",
                        "chat_id": PERSONAL_CHAT_ID,
                        "content": PERSONAL_MARKER,
                    }
                ],
            },
        }
        for filename, payload in files.items():
            (output_dir / filename).write_text(
                json.dumps(payload, ensure_ascii=False), encoding="utf-8"
            )


class PrivacyFirewallTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name)
        self.work = self.project / "work"
        self.work.mkdir()
        self.scope_path = self.project / "feishu" / "scope.yaml"
        self.scope_path.parent.mkdir()
        self.scope_path.write_text(
            f"""schema_version: 1
auto_discover_unmuted: true
personal:
  open_ids:
    - {PERSONAL_OPEN_ID}
  chat_ids:
    - {PERSONAL_CHAT_ID}
blacklist:
  chat_ids: []
  name_patterns:
    - "^全员"
    - "通知|公告|考勤|打卡|测试机器人"
""",
            encoding="utf-8",
        )
        self.start = datetime.fromisoformat("2026-12-25T00:00:00+08:00")
        self.end = datetime.fromisoformat("2026-12-26T00:00:00+08:00")

    def test_scope_classifier_and_collect_v3_day_keep_personal_out_of_work(self):
        config = sources.load_feishu_scope(self.scope_path)
        self.assertEqual(
            sources.classify_chat_scope(
                {"chat_id": PERSONAL_CHAT_ID, "open_id": PERSONAL_OPEN_ID},
                config,
            ),
            "personal",
        )
        self.assertEqual(
            sources.classify_chat_scope({"chat_id": "oc_fixture_group_a", "name": "fixture-group-a"}, config),
            "work",
        )
        self.assertEqual(
            sources.classify_chat_scope({"chat_id": "oc-muted", "name": "全员通知"}, config),
            "excluded",
        )

        fixture = LarkCollectionFixture()
        with patch.object(subprocess, "run", side_effect=fixture):
            index = sources.collect_v3_day(
                self.project,
                self.start.date(),
                self.work,
                self.start,
                self.end,
            )

        self.assertEqual(index["schema_version"], 2)
        self.assertEqual(index["date"], "2026-12-25")
        work_json = json.dumps(index["work"], ensure_ascii=False)
        personal_json = json.dumps(index["personal"], ensure_ascii=False)
        self.assertIn(WORK_MARKER, work_json)
        self.assertNotIn(PERSONAL_MARKER, work_json)
        self.assertNotIn(PERSONAL_OPEN_ID, work_json)
        self.assertNotIn(PERSONAL_CHAT_ID, work_json)
        self.assertTrue(
            PERSONAL_CHAT_ID in personal_json
            or "private-contact-fixture" in personal_json,
            personal_json,
        )

        staging = self.work / "snapshot-staging"
        self.assertTrue(staging.exists())
        staged = [path for path in staging.rglob("*") if path.is_file()]
        self.assertTrue(any("work" in path.parts for path in staged), staged)
        self.assertTrue(any("personal" in path.parts for path in staged), staged)

    def test_bundles_are_work_only_and_reject_injected_personal_scope(self):
        work_index = {
            "schema_version": 2,
            "date": "2026-12-25",
            "scope": "work",
            "work": {
                "feishu_chats": [
                    {"chat_id": "oc_fixture_group_a", "name": "fixture-group-a", "text": WORK_MARKER}
                ]
            },
        }
        meeting_slice = {
            "scope": "work",
            "unit_id": "mtg-fixture",
            "title": "fixture-group-b fixture",
            "decisions": [],
        }
        calendar = [{"scope": "work", "title": "同步会 fixture"}]

        prep = cycle.build_meeting_prep_bundle(
            [work_index], [meeting_slice], calendar
        )
        weekly = cycle.build_fayu_weekly_bundle([work_index], [meeting_slice])
        for bundle in (prep, weekly):
            rendered = json.dumps(bundle, ensure_ascii=False)
            self.assertIn(WORK_MARKER, rendered)
            self.assertNotIn(PERSONAL_MARKER, rendered)
            self.assertNotIn(PERSONAL_OPEN_ID, rendered)
            self.assertNotIn(PERSONAL_CHAT_ID, rendered)

        personal = {
            "scope": "personal",
            "chat_id": PERSONAL_CHAT_ID,
            "open_id": PERSONAL_OPEN_ID,
            "text": PERSONAL_MARKER,
        }
        for call in (
            lambda: cycle.build_meeting_prep_bundle(
                [work_index, personal], [meeting_slice], calendar
            ),
            lambda: cycle.build_meeting_prep_bundle(
                [work_index], [meeting_slice, personal], calendar
            ),
            lambda: cycle.build_fayu_weekly_bundle(
                [work_index, personal], [meeting_slice]
            ),
        ):
            with self.assertRaises(ValueError) as raised:
                call()
            self.assertEqual(str(raised.exception), "personal scope leak blocked")


if __name__ == "__main__":
    unittest.main()
