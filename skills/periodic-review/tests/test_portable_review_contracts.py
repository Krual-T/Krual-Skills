"""Portable source, local-storage, and weekly-bundle contract tests."""

from datetime import date, datetime
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from fake_storage import FakeS3
import review_cycle as cycle
import review_sources as sources


class PortableReviewContractTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name)

    def write_config(self, text: str) -> None:
        (self.project / "review.config.yaml").write_text(text, encoding="utf-8")

    def test_source_config_prefers_project_registration(self):
        config = self.project / "review.config.yaml"
        config.write_text(
            "sources:\n  projects_file: sources/projects.json\n",
            encoding="utf-8",
        )
        projects = self.project / "sources/projects.json"
        projects.parent.mkdir(parents=True)
        projects.write_text(
            json.dumps(
                {
                    "rollout_status": "active",
                    "enabled_from": "2026-01-01",
                    "sources": [{"id": "project-local-source", "host": "local"}],
                }
            ),
            encoding="utf-8",
        )

        rows = sources.source_config(date(2026, 12, 27), self.project)

        self.assertEqual(rows, [{"id": "project-local-source", "host": "local"}])

        projects.unlink()
        fallback_root = self.project / "skill-fallback"
        fallback_file = fallback_root / "sources/projects.json"
        fallback_file.parent.mkdir(parents=True)
        fallback_file.write_text(
            json.dumps(
                {
                    "rollout_status": "active",
                    "enabled_from": "2026-01-01",
                    "sources": [{"id": "skill-fallback-source"}],
                }
            ),
            encoding="utf-8",
        )
        with patch.object(sources, "SKILL", fallback_root):
            self.assertEqual(
                sources.source_config(date(2026, 12, 27), self.project),
                [{"id": "skill-fallback-source"}],
            )

    def test_disabled_feishu_collection_skips_external_boundary_without_failure(self):
        self.write_config(
            "feishu:\n  enabled: false\nstorage:\n  backend: local\n"
        )
        work = self.project / "work"
        start = datetime.fromisoformat("2026-12-27T00:00:00+08:00")
        end = datetime.fromisoformat("2026-12-27T23:59:59+08:00")

        with patch.object(
            sources.subprocess,
            "run",
            side_effect=AssertionError("disabled Feishu must not spawn a CLI"),
        ):
            result = sources.collect_v3_day(
                self.project, date(2026, 12, 27), work, start, end
            )

        self.assertEqual(result["coverage_failures"], [])
        self.assertEqual(result["work"]["feishu_chats"], [])
        self.assertEqual(result["personal"]["feishu_chats_summary_meta"]["count"], 0)

    def test_local_publish_copies_artifact_without_touching_object_storage(self):
        self.write_config("storage:\n  backend: local\n")
        source = self.project / "staging/artifact.json"
        source.parent.mkdir(parents=True)
        source.write_text('{"fixture": true}\n', encoding="utf-8")
        storage_client = Mock(side_effect=AssertionError("local mode must not upload"))

        with patch.object(cycle, "storage_client", storage_client):
            published = cycle._publish_local_artifact(
                self.project, "data/artifact.json", source
            )

        local = self.project / "data/artifact.json"
        self.assertEqual(Path(published), local)
        self.assertEqual(local.read_text(encoding="utf-8"), '{"fixture": true}\n')
        storage_client.assert_not_called()

    def test_weekly_bundle_public_and_compatibility_alias_have_same_privacy_gate(self):
        day = {
            "scope": "work",
            "work": {"feishu_chats": [{"text": "work fixture"}]},
        }
        meeting = {"scope": "work", "unit_id": "meeting-fixture"}

        work_bundle = cycle.build_work_weekly_bundle([day], [meeting])
        custom_bundle = cycle.build_work_weekly_bundle(
            [day], [meeting], kind="fixture-week"
        )
        compatibility_bundle = cycle.build_fayu_weekly_bundle([day], [meeting])
        self.assertEqual(work_bundle["kind"], "work-weekly")
        self.assertEqual(custom_bundle["kind"], "fixture-week")
        self.assertEqual(compatibility_bundle["kind"], "fayu-weekly")
        self.assertEqual(work_bundle["day_indices"], compatibility_bundle["day_indices"])
        self.assertEqual(work_bundle["meeting_slices"], compatibility_bundle["meeting_slices"])

        personal = {"scope": "personal", "chat_id": "private-chat-fixture"}
        for builder, args in (
            (cycle.build_work_weekly_bundle, ([day, personal], [meeting])),
            (cycle.build_work_weekly_bundle, ([day], [meeting, personal])),
            (cycle.build_fayu_weekly_bundle, ([day, personal], [meeting])),
            (cycle.build_fayu_weekly_bundle, ([day], [meeting, personal])),
        ):
            with self.subTest(builder=builder.__name__, args=args):
                with self.assertRaises(ValueError) as raised:
                    builder(*args)
                self.assertEqual(str(raised.exception), "personal scope leak blocked")

    def test_explicit_s3_mode_remains_compatible_with_fake_storage_boundary(self):
        self.write_config("storage:\n  backend: s3\n")
        source = self.project / "staging/artifact.json"
        source.parent.mkdir(parents=True)
        source.write_text('{"fixture": true}\n', encoding="utf-8")
        store = FakeS3()

        with patch.object(
            cycle, "storage_client", return_value=(store, "fixture-bucket")
        ):
            published = cycle._publish_local_artifact(
                self.project, "data/artifact.json", source
            )

        self.assertTrue((self.project / "data/artifact.json").is_file())
        self.assertTrue(store.current)
        self.assertTrue(str(published))


if __name__ == "__main__":
    unittest.main()
