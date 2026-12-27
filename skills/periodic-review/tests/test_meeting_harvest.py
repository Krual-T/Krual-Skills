"""Meeting artifact discovery and v3 harvest state-machine tests."""

from datetime import datetime
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import review_cycle as cycle
import review_sources as sources


TZ = "+08:00"
MAIN_START = "2026-12-25T10:05:00+08:00"
MAIN_END = "2026-12-25T10:35:00+08:00"
DELAYED_MINUTE_START = "2026-12-25T10:06:00+08:00"
PERMISSION_START = "2026-12-25T13:00:00+08:00"
PERMISSION_END = "2026-12-25T13:30:00+08:00"
TRUNCATED_START = "2026-12-25T09:00:00+08:00"
TRUNCATED_END = "2026-12-25T09:30:00+08:00"


def _slice_payload(unit_id):
    return {
        "unit_id": unit_id,
        "title": "fixture meeting",
        "start_time": MAIN_START,
        "end_time": MAIN_END,
        "participants": ["fixture participant"],
        "artifact_uris": {"raw_archive": f"s3://fixture/{unit_id}/raw.tar.zst"},
        "decisions": [
            {
                "topic": "fixture",
                "conclusion": "keep",
                "evidence_quote": "fixture evidence",
            }
        ],
        "owner_commitments": [
            {
                "id": "commitment-fixture",
                "task": "fixture task",
                "counterpart": "fixture participant",
                "due_hint": "later",
                "evidence_quote": "fixture commitment",
            }
        ],
        "people_observations": [
            {
                "person": "fixture participant",
                "dimension": "responsibility_authority",
                "observation": "fixture observation",
                "evidence_quote": "fixture quote",
                "confidence": "fact",
            }
        ],
        "self_performance": {
            "highlights": [{"point": "fixture highlight", "evidence_quote": "fixture quote"}],
            "improvements": [
                {
                    "dimension": "conclusion_first",
                    "observation": "fixture improvement",
                    "evidence_quote": "fixture quote",
                    "actionable_tweak": "state the conclusion first",
                }
            ],
        },
    }


class MeetingLarkFixture:
    """A process-boundary fixture for the three Lark meeting channels."""

    def __init__(self):
        self.note_ready = True
        self.include_delayed_minute = False
        self.include_permission_meeting = False
        self.include_truncated_meeting = False
        self.calls = []
        self.llm_calls = []
        self.notifications = []
        self.apply_permission_calls = []

    def __call__(self, command, **kwargs):
        args = [str(part) for part in command]
        self.calls.append(args)
        rendered = " ".join(args)

        if "export_raw.py" in rendered:
            output = self._output_dir(args)
            if output is not None:
                self._write_raw(output)
            return subprocess.CompletedProcess(args, 0, "", "")

        if "extract_drafts.py" in rendered:
            return subprocess.CompletedProcess(args, 0, "", "")

        if "agy" in rendered or "gemini_runner.py" in rendered:
            self.llm_calls.append(args)
            payload = _slice_payload("mtg-main")
            return subprocess.CompletedProcess(
                args, 0, json.dumps(payload, ensure_ascii=False), ""
            )

        if "+apply-permission" in rendered:
            self.apply_permission_calls.append(args)
            return subprocess.CompletedProcess(args, 0, "", "")

        if self._is_notification(args):
            self.notifications.append(args)
            return subprocess.CompletedProcess(
                args, 0, json.dumps({"ok": True, "message_id": "fixture-notice"}), ""
            )

        if "vc" in args and "+search" in args:
            return self._json(args, {"data": {"items": self._vc_rows(), "has_more": False}})
        if "vc" in args and "+detail" in args:
            meeting_id = self._value_after(
                args, ("--meeting-ids", "--meeting-id", "--id", "--meeting")
            )
            return self._json(args, {"data": self._vc_detail(meeting_id)})
        if "note" in args and "+detail" in args:
            note_id = self._value_after(args, ("--note-id", "--id", "--note"))
            return self._json(args, {"data": self._note_detail(note_id)})
        if "note" in args and "+transcript" in args:
            return self._json(args, {"data": {"transcript": "fixture note transcript"}})
        # Real lark-cli may omit --format json for docs +fetch; keep JSON output here.
        if "docs" in args and "+fetch" in args:
            return self._json(args, {"data": {"content": "fixture note document"}})
        if "minutes" in args and "+search" in args:
            return self._json(
                args, {"data": {"items": self._minute_rows(), "has_more": False}}
            )
        if "minutes" in args and "+detail" in args:
            token = self._value_after(
                args, ("--minute-tokens", "--minute-token", "--token")
            )
            if token == "minute-permission":
                return subprocess.CompletedProcess(args, 1, "", "No read permission")
            return self._json(args, {"data": self._minute_detail(token)})

        if "auth" in rendered:
            return self._json(
                args,
                {
                    "appId": "fixture-app",
                    "identities": {
                        "user": {"status": "ready", "openId": "fixture-owner"}
                    },
                },
            )
        if "chat-list" in rendered:
            return self._json(args, {"data": {"items": [], "has_more": False}})

        # Optional non-meeting readers are allowed to return an empty page.
        return self._json(args, {"ok": True, "data": {"items": []}})

    @staticmethod
    def _json(args, payload, code=0, stderr=""):
        return subprocess.CompletedProcess(
            args, code, json.dumps(payload, ensure_ascii=False), stderr
        )

    @staticmethod
    def _value_after(args, options):
        for option in options:
            if option in args and args.index(option) + 1 < len(args):
                return args[args.index(option) + 1]
        return None

    @staticmethod
    def _output_dir(args):
        for option in ("--output-dir", "--raw-dir"):
            if option in args:
                return Path(args[args.index(option) + 1])
        return None

    @staticmethod
    def _is_notification(args):
        rendered = " ".join(args)
        return any(token in rendered for token in ("send-message", "bot", "notify"))

    def _vc_rows(self):
        rows = [
            {
                "meeting_id": "mtg-main",
                "title": "main fixture meeting",
                "start_time": MAIN_START,
                "end_time": MAIN_END,
                "duration_seconds": 1800,
                "note_id": "note-main" if self.note_ready else None,
                "note_display_type": "normal",
            }
        ]
        if self.include_permission_meeting:
            rows.append(
                {
                    "meeting_id": "mtg-permission",
                    "title": "permission fixture meeting",
                    "start_time": PERMISSION_START,
                    "end_time": PERMISSION_END,
                    "duration_seconds": 1800,
                    "note_id": None,
                }
            )
        if self.include_truncated_meeting:
            rows.append(
                {
                    "meeting_id": "mtg-truncated",
                    "title": "truncated fixture meeting",
                    "start_time": TRUNCATED_START,
                    "end_time": TRUNCATED_END,
                    "duration_seconds": 1800,
                    "note_id": None,
                }
            )
        return rows

    def _vc_detail(self, meeting_id):
        for row in self._vc_rows():
            if row["meeting_id"] == meeting_id:
                return row
        return {}

    def _note_detail(self, note_id):
        if note_id != "note-main" or not self.note_ready:
            return {}
        return {
            "note_id": "note-main",
            "note_display_type": "normal",
            "note_doc_token": "doc-note-main",
            "verbatim_doc_token": "doc-transcript-main",
        }

    def _minute_rows(self):
        rows = []
        if self.include_delayed_minute:
            rows.append(
                {
                    "minute_token": "minute-main",
                    "title": "main fixture recording",
                    "start_time": DELAYED_MINUTE_START,
                    "duration_seconds": 1740,
                    "meeting_id": "mtg-main",
                }
            )
        if self.include_permission_meeting:
            rows.append(
                {
                    "minute_token": "minute-permission",
                    "title": "permission fixture recording",
                    "start_time": PERMISSION_START,
                    "duration_seconds": 1800,
                    "meeting_id": "mtg-permission",
                }
            )
        if self.include_truncated_meeting:
            rows.append(
                {
                    "minute_token": "minute-truncated",
                    "title": "short accidental recording",
                    "start_time": TRUNCATED_START,
                    "duration_seconds": 33,
                    "meeting_id": "mtg-truncated",
                }
            )
        return rows

    @staticmethod
    def _minute_detail(token):
        if token == "minute-truncated":
            return {
                "minute_token": token,
                "duration_seconds": 33,
                "transcript": "short fixture recording",
            }
        return {
            "minute_token": token,
            "duration_seconds": 1740,
            "transcript": "fixture minute transcript",
        }

    def _write_raw(self, output):
        output.mkdir(parents=True, exist_ok=True)
        payloads = {
            "raw_vc.json": {"ok": True, "meetings": self._vc_rows()},
            "raw_meetings.json": {"ok": True, "meetings": self._vc_rows()},
            "raw_minutes.json": {"ok": True, "minutes": self._minute_rows()},
            "raw_meeting_artifacts.json": {
                "ok": True,
                "vc": self._vc_rows(),
                "minutes": self._minute_rows(),
            },
        }
        for filename, payload in payloads.items():
            (output / filename).write_text(
                json.dumps(payload, ensure_ascii=False), encoding="utf-8"
            )


class MeetingHarvestTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name)
        self.work = self.project / "work"
        self.work.mkdir()
        (self.project / "review.config.yaml").write_text(
            "owner:\n  name: Fixture Owner\nfeishu:\n  enabled: true\n",
            encoding="utf-8",
        )

    def test_vc_and_delayed_minute_are_one_unit_and_fingerprint_is_idempotent(self):
        fixture = MeetingLarkFixture()
        fixture.include_delayed_minute = True
        start = datetime.fromisoformat("2026-12-22T12:00:00+08:00")
        end = datetime.fromisoformat("2026-12-25T18:30:00+08:00")

        with patch.object(subprocess, "run", side_effect=fixture):
            units = sources.discover_meeting_units(
                self.project, self.work, start, end
            )
        main_units = [unit for unit in units if unit.get("meeting_id") == "mtg-main"]
        self.assertEqual(len(main_units), 1)
        self.assertEqual(main_units[0]["note_id"], "note-main")
        self.assertIn("minute-main", main_units[0]["minute_tokens"])
        self.assertLessEqual(
            abs(
                datetime.fromisoformat(MAIN_START)
                - datetime.fromisoformat(DELAYED_MINUTE_START)
            ).total_seconds(),
            20 * 60,
        )

        fixture.include_delayed_minute = False
        with patch.object(subprocess, "run", side_effect=fixture):
            first = cycle.run_harvest_meetings(
                self.project,
                now=datetime.fromisoformat("2026-12-25T12:00:00+08:00"),
                lookback_hours=72,
            )
        self.assertIn("mtg-main", json.dumps(first, ensure_ascii=False))
        self.assertEqual(len(fixture.llm_calls), 1)

        fixture.include_delayed_minute = True
        with patch.object(subprocess, "run", side_effect=fixture):
            upgraded = cycle.run_harvest_meetings(
                self.project,
                now=datetime.fromisoformat("2026-12-25T14:00:00+08:00"),
                lookback_hours=72,
            )
        self.assertIn("mtg-main", json.dumps(upgraded, ensure_ascii=False))
        self.assertEqual(len(fixture.llm_calls), 2)

        with patch.object(subprocess, "run", side_effect=fixture):
            repeated = cycle.run_harvest_meetings(
                self.project,
                now=datetime.fromisoformat("2026-12-25T14:00:00+08:00"),
                lookback_hours=72,
            )
        self.assertEqual(len(fixture.llm_calls), 2)
        self.assertIn("already-sliced", json.dumps(repeated, ensure_ascii=False))

        slice_files = list(self.project.glob("data/meeting_review/**/slice.json"))
        self.assertEqual(len(slice_files), 1, slice_files)
        self.assertIn("mtg-main", slice_files[0].read_text(encoding="utf-8"))

    def test_missing_artifacts_wait_without_llm_then_slice_when_ready(self):
        fixture = MeetingLarkFixture()
        fixture.note_ready = False
        with patch.object(subprocess, "run", side_effect=fixture):
            pending = cycle.run_harvest_meetings(
                self.project,
                now=datetime.fromisoformat("2026-12-25T12:00:00+08:00"),
                lookback_hours=72,
            )
        self.assertIn("pending_artifacts", json.dumps(pending, ensure_ascii=False))
        self.assertEqual(fixture.llm_calls, [])
        self.assertEqual(list(self.project.glob("data/meeting_review/**/slice.json")), [])

        fixture.note_ready = True
        with patch.object(subprocess, "run", side_effect=fixture):
            ready = cycle.run_harvest_meetings(
                self.project,
                now=datetime.fromisoformat("2026-12-25T18:30:00+08:00"),
                lookback_hours=72,
            )
        self.assertIn("mtg-main", json.dumps(ready, ensure_ascii=False))
        self.assertEqual(len(fixture.llm_calls), 1)
        self.assertEqual(len(list(self.project.glob("data/meeting_review/**/slice.json"))), 1)

    def test_meeting_slice_todo_heading_uses_configured_owner_name(self):
        fixture = MeetingLarkFixture()

        with patch.object(subprocess, "run", side_effect=fixture):
            cycle.run_harvest_meetings(
                self.project,
                now=datetime.fromisoformat("2026-12-25T12:00:00+08:00"),
                lookback_hours=72,
            )

        rendered = "\n".join(
            path.read_text(encoding="utf-8", errors="ignore")
            for path in self.project.glob("data/meeting_review/**/*")
            if path.is_file()
        )
        self.assertIn("## Fixture Owner待办", rendered)

    def test_permission_truncated_and_missing_recording_paths_are_explicit_and_idempotent(self):
        fixture = MeetingLarkFixture()
        fixture.note_ready = False
        fixture.include_permission_meeting = True
        fixture.include_truncated_meeting = True
        people = self.project / "memory/semantic/entities/people/fixture.md"
        people.parent.mkdir(parents=True)
        people.write_text("# fixture person\n", encoding="utf-8")
        before = (people.stat().st_mtime_ns, people.read_bytes())

        with patch.object(subprocess, "run", side_effect=fixture):
            result = cycle.run_harvest_meetings(
                self.project,
                now=datetime.fromisoformat("2026-12-25T18:30:00+08:00"),
                lookback_hours=72,
            )
        rendered = json.dumps(result, ensure_ascii=False)
        self.assertIn("permission_denied", rendered)
        self.assertIn("truncated_recording", rendered)
        self.assertIn("no_recording_found", rendered)
        self.assertEqual(fixture.apply_permission_calls, [])
        self.assertEqual(len(fixture.notifications), 1)
        self.assertEqual((people.stat().st_mtime_ns, people.read_bytes()), before)

        with patch.object(subprocess, "run", side_effect=fixture):
            repeated = cycle.run_harvest_meetings(
                self.project,
                now=datetime.fromisoformat("2026-12-25T18:30:00+08:00"),
                lookback_hours=72,
            )
        self.assertEqual(len(fixture.notifications), 1)
        self.assertNotIn("notified", json.dumps(repeated, ensure_ascii=False))


if __name__ == "__main__":
    unittest.main()
