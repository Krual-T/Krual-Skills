"""Independent acceptance tests for calendar metadata and month/year review closure."""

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
import review_sources as sources


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def day_index(project: Path, target: str, *, personal: bool = False) -> Path:
    value = {
        "schema_version": 2,
        "date": target,
        "work": {
            "feishu_calendar": [
                {
                    "id": "calendar-fixture",
                    "title": "同步会",
                    "start": f"{target}T10:00:00+08:00",
                    "end": f"{target}T11:00:00+08:00",
                    "scope": "work",
                }
            ],
            "feishu_chats": [{"chat_id": "oc-work", "text": "work fixture"}],
        },
        "personal": (
            {"scope": "personal", "chat_id": "oc-private", "text": "private fixture"}
            if personal
            else {}
        ),
        "mneme_validation": {"valid": True, "documents": 1},
    }
    path = project / "data/daily_log" / target.replace("-", "/") / "activity_index.json"
    write_json(path, value)
    return path


def meeting_slice(project: Path, target: str = "2026-12-24") -> Path:
    path = project / "data/meeting_review" / target.replace("-", "/") / "fixture" / "slice.json"
    write_json(
        path,
        {
            "scope": "work",
            "unit_id": "fixture-meeting",
            "title": "同步会",
            "start_time": f"{target}T10:00:00+08:00",
            "end_time": f"{target}T10:30:00+08:00",
            "artifact_uris": {"raw_archive": "s3://fixture/raw.tar.zst"},
            "decisions": [],
            "owner_commitments": [],
            "people_observations": [],
            "self_performance": {"highlights": [], "improvements": []},
        },
    )
    return path


def review_candidate(path: Path, *, title: str, context_uri: str, conversation: str) -> None:
    path.write_text(
        f"""---
type: Note
title: {title}
status: stable
description: fixture candidate
sources:
  - id: context
    resource: {context_uri}
  - id: owner
    resource: {conversation}
---

# {title}

fixture candidate body
""",
        encoding="utf-8",
    )


def files_under(path: Path) -> list[Path]:
    return sorted(item for item in path.rglob("*") if item.is_file()) if path.exists() else []


class HolidayProcessFixture:
    """Only substitutes the external Lark/notification subprocess boundary."""

    def __init__(self):
        self.notifications: list[list[str]] = []
        self.calls: list[list[str]] = []

    def __call__(self, command, **kwargs):
        args = [str(item) for item in command]
        self.calls.append(args)
        if "messages-send" in args:
            self.notifications.append(args)
            return subprocess.CompletedProcess(
                args,
                0,
                json.dumps({"ok": True, "data": {"message_id": "fixture-message"}}),
                "",
            )
        return subprocess.CompletedProcess(args, 0, "{}", "")


class CalendarAndLongHorizonReviewTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name)
        self.store = FakeS3()

    def test_bundle_prep_carries_dynamic_event_metadata_and_blocks_personal_scope(self):
        day_index(self.project, "2026-12-24")
        meeting_slice(self.project)
        now = datetime.fromisoformat("2026-12-25T21:00:00+08:00")
        with patch.object(cycle, "storage_client", return_value=(self.store, "portable-workspace")):
            result = cycle.run_bundle_prep(
                self.project,
                now=now,
                event_title="临时同步会",
                event_start="2026-12-26T10:00:00+08:00",
                event_end="2026-12-26T11:00:00+08:00",
                event_url="https://vc.feishu.cn/join/fixture",
                organizer="Fixture owner",
            )
        self.assertEqual(result["status"], "bundled")
        self.assertEqual(
            result["event"],
            {
                "title": "临时同步会",
                "start": "2026-12-26T10:00:00+08:00",
                "end": "2026-12-26T11:00:00+08:00",
                "url": "https://vc.feishu.cn/join/fixture",
                "organizer": "Fixture owner",
            },
        )
        bundle = json.loads((self.project / "data/meeting_review/prep-2026-12-25/bundle.json").read_text(encoding="utf-8"))
        self.assertEqual(bundle["event"], result["event"])
        self.assertNotIn("private fixture", json.dumps(bundle, ensure_ascii=False))

        leaking = self.project / "leaking"
        day_index(leaking, "2026-12-24", personal=True)
        with patch.object(cycle, "storage_client", return_value=(self.store, "portable-workspace")):
            with self.assertRaises(ValueError) as raised:
                cycle.run_bundle_prep(
                    leaking,
                    now=now,
                    event_title="应该被拦截",
                    event_start="2026-12-26T10:00:00+08:00",
                    event_end="2026-12-26T11:00:00+08:00",
                )
        self.assertEqual(str(raised.exception), "personal scope leak blocked")
        self.assertFalse((leaking / "data/meeting_review/prep-2026-12-25/bundle.json").exists())

    def test_bundle_week_is_zero_token_and_has_no_nested_session_context(self):
        day_index(self.project, "2026-12-24")
        meeting_slice(self.project)
        with patch.object(
            subprocess,
            "run",
            side_effect=AssertionError("bundle-week must not create a nested process/session"),
        ), patch.object(cycle, "storage_client", return_value=(self.store, "portable-workspace")):
            result = cycle.run_bundle_week(
                self.project,
                cutoff=datetime.fromisoformat("2026-12-25T20:30:00+08:00"),
            )
        self.assertEqual(result["status"], "bundled")
        self.assertEqual(result["week"], "2026-W52")
        context = json.loads(
            (self.project / "data/weekly_review/2026/2026-W52/baseline_or_context.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(context["kind"], "weekly-review")
        self.assertIn("day_indices", context)
        self.assertIn("meeting_slices", context)
        self.assertIn("personal_summary_meta", context)
        self.assertNotIn("thread_id", context)
        self.assertNotIn("session_id", context)
        self.assertNotIn("prompt", context)

    def _bundle_month(self, label: str = "2026-12", *, now: str = "2027-01-02T21:00:00+08:00", allow_partial: bool = False):
        day_index(self.project, "2026-12-24")
        meeting_slice(self.project)
        return cycle.run_bundle_month(
            self.project,
            month=label,
            now=datetime.fromisoformat(now),
            allow_partial=allow_partial,
        )

    def _bundle_year(self, label: str = "2026", *, now: str = "2027-01-02T21:00:00+08:00", allow_partial: bool = False):
        day_index(self.project, "2026-12-24")
        meeting_slice(self.project)
        month_review = self.project / "memory/episodic/months/2026/2026-12.md"
        month_review.parent.mkdir(parents=True, exist_ok=True)
        month_review.write_text("# 2026-12 月复盘\n\nfixture month\n", encoding="utf-8")
        week_review = self.project / "memory/episodic/weeks/2026/2026-W52/review.md"
        week_review.parent.mkdir(parents=True, exist_ok=True)
        week_review.write_text("# 2026-W52 周复盘\n\nfixture week\n", encoding="utf-8")
        return cycle.run_bundle_year(
            self.project,
            year=label,
            now=datetime.fromisoformat(now),
            allow_partial=allow_partial,
        )

    def test_month_bundle_closure_gates_and_publish_leave_no_residue_before_confirmation(self):
        with self.assertRaises(ValueError) as raised:
            self._bundle_month(
                "2027-01",
                now="2027-01-15T12:00:00+08:00",
                allow_partial=False,
            )
        self.assertEqual(str(raised.exception), "the selected month has not closed")
        self.assertEqual(files_under(self.project / "data/monthly_review"), [])

        with patch.object(cycle, "storage_client", return_value=(self.store, "portable-workspace")):
            partial = self._bundle_month(
                "2027-01",
                now="2027-01-15T12:00:00+08:00",
                allow_partial=True,
            )
        self.assertEqual(partial["status"], "bundled")
        self.assertEqual(partial["month"], "2027-01")

        with patch.object(cycle, "storage_client", return_value=(self.store, "portable-workspace")):
            bundled = self._bundle_month()
        conversation = "conversation://fixture/month"
        candidate = self.project / "month-candidate.md"
        review_candidate(
            candidate,
            title="2026-12 月复盘",
            context_uri=bundled["uri"],
            conversation=conversation,
        )

        target = self.project / "memory/episodic/months/2026/2026-12.md"
        with patch.object(cycle, "storage_client", return_value=(self.store, "portable-workspace")):
            for closed, source in ((False, conversation), (True, "file://wrong-source")):
                with self.assertRaises(ValueError):
                    cycle.plan_mneme_month(
                        self.project,
                        "2026-12",
                        candidate,
                        conversation=source,
                        closed=closed,
                    )
                self.assertFalse(target.exists())
                self.assertEqual(files_under(target.parent), [])
                with self.assertRaises(ValueError):
                    cycle.publish_month(
                        self.project,
                        "2026-12",
                        candidate,
                        conversation=source,
                        closed=closed,
                    )
                self.assertFalse(target.exists())
                self.assertEqual(files_under(target.parent), [])

            edit = cycle.plan_mneme_month(
                self.project,
                "2026-12",
                candidate,
                conversation=conversation,
                closed=True,
            )
            self.assertEqual(edit["path"], "/episodic/months/2026/2026-12.md")
            self.assertFalse(target.exists(), "planning is create-only")
            self.assertEqual(cycle.publish_month(
                self.project,
                "2026-12",
                candidate,
                conversation=conversation,
                closed=True,
            ), target)
        self.assertEqual(target.read_bytes(), candidate.read_bytes())

    def test_year_bundle_closure_gates_and_publish_aggregate_month_week_and_baseline_inputs(self):
        with self.assertRaises(ValueError) as raised:
            self._bundle_year("2027", now="2027-06-01T12:00:00+08:00", allow_partial=False)
        self.assertEqual(str(raised.exception), "the selected year has not closed")
        self.assertEqual(files_under(self.project / "data/yearly_review"), [])

        with patch.object(cycle, "storage_client", return_value=(self.store, "portable-workspace")):
            partial = self._bundle_year("2027", now="2027-06-01T12:00:00+08:00", allow_partial=True)
        self.assertEqual(partial["status"], "bundled")
        self.assertEqual(partial["year"], "2027")

        with patch.object(cycle, "storage_client", return_value=(self.store, "portable-workspace")):
            bundled = self._bundle_year()
        self.assertEqual(bundled["year"], "2026")
        context = json.loads(
            (self.project / "data/yearly_review/2026/context.json").read_text(encoding="utf-8")
        )
        rendered = json.dumps(context, ensure_ascii=False)
        self.assertIn("2026-12 月复盘", rendered)
        self.assertIn("2026-W52 周复盘", rendered)

        conversation = "conversation://fixture/year"
        candidate = self.project / "year-candidate.md"
        review_candidate(
            candidate,
            title="2026 年度复盘",
            context_uri=bundled["uri"],
            conversation=conversation,
        )
        target = self.project / "memory/episodic/years/2026.md"

        with patch.object(cycle, "storage_client", return_value=(self.store, "portable-workspace")):
            for closed, source in ((False, conversation), (True, "conversation:invalid")):
                with self.assertRaises(ValueError):
                    cycle.plan_mneme_year(
                        self.project,
                        "2026",
                        candidate,
                        conversation=source,
                        closed=closed,
                    )
                self.assertFalse(target.exists())
                self.assertEqual(files_under(target.parent), [])
                with self.assertRaises(ValueError):
                    cycle.publish_year(
                        self.project,
                        "2026",
                        candidate,
                        conversation=source,
                        closed=closed,
                    )
                self.assertFalse(target.exists())
                self.assertEqual(files_under(target.parent), [])

            edit = cycle.plan_mneme_year(
                self.project,
                "2026",
                candidate,
                conversation=conversation,
                closed=True,
            )
            self.assertEqual(edit["path"], "/episodic/years/2026.md")
            self.assertFalse(target.exists())
            self.assertEqual(cycle.publish_year(
                self.project,
                "2026",
                candidate,
                conversation=conversation,
                closed=True,
            ), target)
        self.assertEqual(target.read_bytes(), candidate.read_bytes())

    def test_holiday_recurring_meeting_without_body_is_skipped_without_a_recording_nudge(self):
        self.assertTrue(sources.is_cn_statutory_holiday(date(2027, 1, 1)))
        raw = self.project / "feishu-raw/raw_meeting_artifacts.json"
        write_json(
            raw,
            {
                "artifacts": [{
                    "artifact_kind": "minute",
                    "meeting_id": "holiday-recurring",
                    "recurring_event_id": "series-sync",
                    "start_time": "2027-01-01T10:00:00+08:00",
                    "end_time": "2027-01-01T10:30:00+08:00",
                    "duration_seconds": 1800,
                    "title": "同步会",
                }]
            },
        )
        process = HolidayProcessFixture()
        with patch.object(subprocess, "run", side_effect=process):
            result = cycle.run_harvest_meetings(
                self.project,
                now=datetime.fromisoformat("2027-01-01T18:30:00+08:00"),
                lookback_hours=72,
            )
        self.assertIn(
            {"unit_id": "mtg-20270101-1000-holiday-recurring", "status": "holiday_no_artifacts"},
            result["skipped"],
        )
        self.assertEqual(result["nudged"], [])
        self.assertEqual(process.notifications, [])
        self.assertFalse(
            (self.project / "data/meeting_review/2027/01/01/mtg-20270101-1000-holiday-recurring/missing_notified.json").exists()
        )


if __name__ == "__main__":
    unittest.main()
