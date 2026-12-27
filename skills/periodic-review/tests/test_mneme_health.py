"""Independent acceptance tests for deterministic Mneme health sensors."""

from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from fake_storage import FakeS3
import mneme_health as health
import review_cycle as cycle


WEEK_START = datetime.fromisoformat("2026-12-21T00:00:00+08:00")
WEEK_END = datetime.fromisoformat("2026-12-27T23:59:59+08:00")
YEAR_END = datetime.fromisoformat("2026-12-31T23:59:59+08:00")


def memory_path(project: Path, relative: str) -> Path:
    return project / "memory" / relative.lstrip("/")


def write_page(
    project: Path,
    relative: str,
    *,
    body: str = "# Fixture\n",
    title: str | None = None,
    status: str = "stable",
    **frontmatter,
) -> Path:
    path = memory_path(project, relative)
    path.parent.mkdir(parents=True, exist_ok=True)
    metadata = {"title": title or Path(relative).stem, "status": status}
    metadata.update(frontmatter)

    import yaml

    header = yaml.safe_dump(metadata, allow_unicode=True, sort_keys=False)
    path.write_text(f"---\n{header}---\n{body}", encoding="utf-8")
    return path


def write_raw_page(project: Path, relative: str, content: str) -> Path:
    path = memory_path(project, relative)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def snapshot_tree(root: Path) -> dict[str, tuple[bytes, int]]:
    if not root.exists():
        return {}
    return {
        str(path.relative_to(root)): (path.read_bytes(), path.stat().st_mtime_ns)
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def set_mtime(path: Path, value: datetime) -> None:
    timestamp = value.timestamp()
    os.utime(path, (timestamp, timestamp))


def expected_hash_rotation(paths: list[str], month: str, limit: int) -> list[str]:
    return [
        path
        for path in sorted(
            paths,
            key=lambda item: hashlib.sha256(f"{month}:{item}".encode("utf-8")).hexdigest(),
        )[:limit]
    ]


class MnemeHealthTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name)

    def test_weekly_incremental_health_identifies_unconsolidated_episodic_and_sections(self):
        recent = write_page(
            self.project,
            "/semantic/recent.md",
            title="近期记录",
            generated={"at": "2026-12-20T18:00:00+08:00"},
            body=(
                "# 近期记录\n\n"
                "## 本周\n"
                "[经历 A](/semantic/entities/projects/a.md#overview)\n"
                "[经历 B](/semantic/entities/projects/b.md)\n"
                "## 空段\n"
            ),
        )
        page_a = write_page(
            self.project,
            "/semantic/entities/projects/a.md",
            title="项目 A",
            generated={"at": "2026-12-01T09:00:00+08:00"},
        )
        page_b = write_page(
            self.project,
            "/semantic/entities/projects/b.md",
            title="项目 B",
            generated={"at": "2026-12-23T09:00:00+08:00"},
        )
        episodic_a = write_page(
            self.project,
            "/episodic/2026/12/22/cache-bug.md",
            title="缓存故障",
            generated={"at": "2026-12-22T18:00:00+08:00"},
            body=(
                "# 缓存故障\n\n"
                "[近期](/semantic/recent.md)\n"
                "[项目 A](/semantic/entities/projects/a.md#details)\n"
            ),
        )
        episodic_b = write_page(
            self.project,
            "/episodic/2026/12/23/cache-fix.md",
            title="缓存修复",
            generated={"at": "2026-12-23T18:00:00+08:00"},
            body=(
                "# 缓存修复\n\n"
                "[近期](/semantic/recent.md)\n"
                "[项目 B](/semantic/entities/projects/b.md)\n"
            ),
        )
        stale = write_page(
            self.project,
            "/semantic/stale.md",
            title="过期页",
            generated={"at": "2026-12-01T09:00:00+08:00"},
            stale_after="2026-12-20",
        )
        write_page(
            self.project,
            "/semantic/retired-stale.md",
            title="已废弃过期页",
            status="deprecated",
            generated={"at": "2026-12-01T09:00:00+08:00"},
            stale_after="2026-12-20",
        )
        draft = write_page(
            self.project,
            "/semantic/draft.md",
            title="待处理草稿",
            status="draft",
            generated={"at": "2026-12-24T09:00:00+08:00"},
        )

        result = health.build_weekly_mneme_health(
            self.project,
            start=WEEK_START,
            end=WEEK_END,
        )

        self.assertTrue(result["available"])
        self.assertEqual(result["horizon"], "weekly")
        self.assertEqual(
            result["window"],
            {"start": WEEK_START.isoformat(), "end": WEEK_END.isoformat()},
        )
        self.assertEqual(result["parse_warnings"], [])
        self.assertEqual(
            [item["path"] for item in result["episodic_touched"]],
            ["/episodic/2026/12/22/cache-bug.md", "/episodic/2026/12/23/cache-fix.md"],
        )
        self.assertEqual(
            result["episodic_touched"][0]["linked_semantic_paths"],
            ["/semantic/entities/projects/a.md", "/semantic/recent.md"],
        )
        self.assertEqual(
            result["episodic_touched"][1]["linked_semantic_paths"],
            ["/semantic/entities/projects/b.md", "/semantic/recent.md"],
        )
        self.assertEqual(
            [item["path"] for item in result["semantic_touched"]],
            ["/semantic/draft.md", "/semantic/entities/projects/b.md"],
        )
        self.assertEqual(
            result["unconsolidated_episodic"],
            ["/episodic/2026/12/22/cache-bug.md"],
        )

        sections = result["recent_sections"]
        self.assertEqual([item["heading"] for item in sections], ["本周", "空段"])
        self.assertGreater(sections[0]["char_count"], 0)
        self.assertEqual(
            sections[0]["linked_paths"],
            ["/semantic/entities/projects/a.md", "/semantic/entities/projects/b.md"],
        )
        self.assertEqual(
            sections[0]["latest_linked_update"],
            "2026-12-23T09:00:00+08:00",
        )
        self.assertEqual(sections[1]["linked_paths"], [])
        self.assertIsNone(sections[1]["latest_linked_update"])
        self.assertEqual(
            result["expired_stale_pages"],
            [
                {
                    "path": "/semantic/stale.md",
                    "title": "过期页",
                    "stale_after": "2026-12-20T00:00:00+08:00",
                }
            ],
        )
        self.assertEqual(
            result["open_drafts"],
            [
                {
                    "path": "/semantic/draft.md",
                    "title": "待处理草稿",
                    "updated_at": "2026-12-24T09:00:00+08:00",
                }
            ],
        )
        self.assertNotIn("/semantic/recent.md", result["unconsolidated_episodic"])
        self.assertTrue(all(path.is_file() for path in (recent, page_a, page_b, episodic_a, episodic_b, stale, draft)))

    def test_monthly_link_graph_normalizes_relative_encoded_and_frontmatter_links(self):
        write_page(
            self.project,
            "/semantic/recent.md",
            title="近期记录",
            body="# 近期记录\n\n[入口](/semantic/entry.md#top)\n",
        )
        write_page(
            self.project,
            "/semantic/entry.md",
            title="入口",
            sources=[
                {"resource": "/semantic/entities/projects/target-via-no-extension#details"}
            ],
            body=(
                "# 入口\n\n"
                "[钩子](/semantic/concepts/hooks/)\n"
                "[带空格页](/semantic/entities/projects/foo%20bar.md#section)\n"
                "[来源页](/semantic/entities/projects/source.md)\n"
                "[别名页](/semantic/entities/projects/alias.md)\n"
            ),
        )
        write_page(
            self.project,
            "/semantic/concepts/hooks/index.md",
            title="钩子索引",
            body="[项目对比](项目%20对比.md#intro)\n",
        )
        write_page(
            self.project,
            "/semantic/concepts/hooks/项目 对比.md",
            title="项目对比",
        )
        write_page(
            self.project,
            "/semantic/entities/projects/foo bar.md",
            title="带空格项目",
        )
        write_page(
            self.project,
            "/semantic/entities/projects/source.md",
            title="来源页",
            sources=[
                {"resource": "/semantic/entities/projects/target-via-source.md#anchor"}
            ],
        )
        write_page(
            self.project,
            "/semantic/entities/projects/target-via-source.md",
            title="来源目标",
        )
        write_page(
            self.project,
            "/semantic/entities/projects/target-via-no-extension.md",
            title="省略后缀目标",
        )
        write_page(
            self.project,
            "/semantic/entities/projects/alias.md",
            title="别名页",
            superseded_by="/semantic/entities/projects/target-via-superseded",
        )
        write_page(
            self.project,
            "/semantic/entities/projects/target-via-superseded.md",
            title="替代目标",
        )
        orphan = write_page(
            self.project,
            "/semantic/entities/projects/real-orphan.md",
            title="真正孤岛",
        )
        deprecated = write_page(
            self.project,
            "/semantic/entities/devices/old-host.md",
            title="旧主机",
            status="deprecated",
            superseded_by="/semantic/entities/devices/thinkpad.md",
        )
        write_page(
            self.project,
            "/semantic/entities/devices/thinkpad.md",
            title="新主机",
        )

        result = health.build_monthly_mneme_health(
            self.project,
            month="2026-12",
            start=datetime.fromisoformat("2026-12-01T00:00:00+08:00"),
            end=YEAR_END,
            rotation_limit=0,
        )

        self.assertEqual(
            [item["path"] for item in result["orphan_semantic_pages"]],
            [
                "/semantic/entities/devices/thinkpad.md",
                "/semantic/entities/projects/real-orphan.md",
            ],
        )
        orphan_paths = {item["path"] for item in result["orphan_semantic_pages"]}
        self.assertEqual(
            orphan_paths,
            {
                "/semantic/entities/projects/real-orphan.md",
                "/semantic/entities/devices/thinkpad.md",
            },
        )
        self.assertNotIn(
            "/semantic/entities/devices/old-host.md",
            orphan_paths,
        )
        self.assertNotIn("/semantic/entities/projects/foo%20bar.md", orphan_paths)
        self.assertNotIn("/semantic/concepts/hooks/项目%20对比.md", orphan_paths)
        self.assertNotIn(
            "/semantic/entities/projects/target-via-source.md",
            orphan_paths,
        )
        self.assertNotIn(
            "/semantic/entities/projects/target-via-no-extension.md",
            orphan_paths,
        )
        self.assertNotIn(
            "/semantic/entities/projects/target-via-superseded.md",
            orphan_paths,
        )
        self.assertFalse(any(item["path"].endswith("/index.md") for item in result["orphan_semantic_pages"]))
        self.assertFalse(any(item["path"] == "/semantic/recent.md" for item in result["orphan_semantic_pages"]))
        self.assertTrue(deprecated.is_file())

    def test_monthly_oversized_rotation_privacy_and_stale_tmp_are_deterministic(self):
        candidate_paths = []
        for index in range(1, 11):
            relative = f"/semantic/entities/projects/candidate-{index:02d}.md"
            candidate_paths.append(relative)
            write_page(
                self.project,
                relative,
                title=f"候选页 {index:02d}",
                generated={"at": "2026-12-01T08:00:00+08:00"},
                body=f"# 候选页 {index:02d}\n\n内容 {index}\n",
            )
        large_a = "/semantic/entities/projects/large-9001.md"
        large_b = "/semantic/entities/projects/large-8001.md"
        write_page(
            self.project,
            large_a,
            title="超长页 9001",
            generated={"at": "2026-12-01T08:00:00+08:00"},
            body="x" * 9001,
        )
        write_page(
            self.project,
            large_b,
            title="超长页 8001",
            generated={"at": "2026-12-01T08:00:00+08:00"},
            body="y" * 8001,
        )
        described = "/semantic/entities/projects/described.md"
        long_description = "描述" * 150
        write_page(
            self.project,
            described,
            title="有描述的轮换页",
            description=long_description,
            generated={"at": "2026-12-01T08:00:00+08:00"},
            body="# 一级标题\n\n## 二级标题\n\n### 三级标题\n\n#### 四级标题\n",
        )
        private = write_page(
            self.project,
            "/semantic/entities/life/private.md",
            title="私人生活页",
            scope="personal",
            generated={"at": "2026-12-01T08:00:00+08:00"},
            body="PRIVATE CHAT SECRET\n",
        )
        write_page(
            self.project,
            "/semantic/recent.md",
            title="近期记录",
            generated={"at": "2026-12-01T08:00:00+08:00"},
            body="# 近期记录\n",
        )

        old_file = self.project / "tmp/old-demo.html"
        old_file.parent.mkdir(parents=True, exist_ok=True)
        old_file.write_text("old", encoding="utf-8")
        set_mtime(old_file, datetime.fromisoformat("2026-11-01T12:00:00+08:00"))
        old_dir = self.project / "tmp/old-dir"
        old_dir.mkdir()
        (old_dir / "artifact.bin").write_bytes(b"old")
        set_mtime(old_dir, datetime.fromisoformat("2026-11-01T12:00:00+08:00"))
        set_mtime(old_dir / "artifact.bin", datetime.fromisoformat("2026-11-01T12:00:00+08:00"))
        plans = self.project / "tmp/plans"
        plans.mkdir(parents=True)
        plans_file = plans / "old-plan.md"
        plans_file.write_text("old plan", encoding="utf-8")
        set_mtime(plans, datetime.fromisoformat("2026-11-01T12:00:00+08:00"))
        set_mtime(plans_file, datetime.fromisoformat("2026-11-01T12:00:00+08:00"))
        hidden = self.project / "tmp/.hidden-old"
        hidden.write_text("hidden", encoding="utf-8")
        set_mtime(hidden, datetime.fromisoformat("2026-11-01T12:00:00+08:00"))
        fresh = self.project / "tmp/fresh-demo.html"
        fresh.write_text("fresh", encoding="utf-8")
        set_mtime(fresh, datetime.fromisoformat("2026-12-30T12:00:00+08:00"))

        eligible_paths = candidate_paths + [large_a, large_b, described]
        before = {
            "memory": snapshot_tree(self.project / "memory"),
            "tmp": snapshot_tree(self.project / "tmp"),
        }
        first = health.build_monthly_mneme_health(
            self.project,
            month="2026-12",
            start=datetime.fromisoformat("2026-12-01T00:00:00+08:00"),
            end=YEAR_END,
            rotation_limit=4,
        )
        same_month = health.build_monthly_mneme_health(
            self.project,
            month="2026-12",
            start=datetime.fromisoformat("2026-12-01T00:00:00+08:00"),
            end=YEAR_END,
            rotation_limit=4,
        )
        next_month = health.build_monthly_mneme_health(
            self.project,
            month="2027-01",
            start=datetime.fromisoformat("2026-12-01T00:00:00+08:00"),
            end=YEAR_END,
            rotation_limit=4,
        )
        after = {
            "memory": snapshot_tree(self.project / "memory"),
            "tmp": snapshot_tree(self.project / "tmp"),
        }

        expected_december = expected_hash_rotation(eligible_paths, "2026-12", 4)
        expected_january = expected_hash_rotation(eligible_paths, "2027-01", 4)
        self.assertEqual(
            [item["path"] for item in first["rotation_sample"]],
            expected_december,
        )
        self.assertEqual(
            [item["path"] for item in same_month["rotation_sample"]],
            expected_december,
        )
        self.assertEqual(
            [item["path"] for item in next_month["rotation_sample"]],
            expected_january,
        )
        self.assertNotEqual(expected_december, expected_january)
        self.assertNotIn("/semantic/entities/life/private.md", expected_december)
        self.assertNotIn(
            "/semantic/entities/life/private.md",
            {item["path"] for item in first["rotation_sample"]},
        )
        self.assertEqual(
            [item["path"] for item in first["oversized_semantic_pages"]],
            [large_a, large_b],
        )
        self.assertEqual(
            [item["body_chars"] for item in first["oversized_semantic_pages"]],
            [9001, 8001],
        )

        full_rotation = health.build_monthly_mneme_health(
            self.project,
            month="2026-12",
            start=datetime.fromisoformat("2026-12-01T00:00:00+08:00"),
            end=YEAR_END,
            rotation_limit=50,
        )["rotation_sample"]
        described_item = next(item for item in full_rotation if item["path"] == described)
        self.assertEqual(described_item["description"], long_description[:240])
        self.assertEqual(
            described_item["headings"],
            ["一级标题", "二级标题", "三级标题"],
        )
        self.assertTrue(all(len(item["description"]) <= 240 for item in full_rotation))
        self.assertEqual(
            {entry["rel_path"] for entry in first["stale_tmp_entries"]},
            {"tmp/old-demo.html", "tmp/old-dir"},
        )
        self.assertTrue(all(entry["age_days"] >= 50 for entry in first["stale_tmp_entries"]))
        self.assertTrue(
            all(not entry["rel_path"].startswith("tmp/plans/") for entry in first["stale_tmp_entries"])
        )
        self.assertNotIn("tmp/.hidden-old", {entry["rel_path"] for entry in first["stale_tmp_entries"]})
        self.assertTrue(all(entry["rel_path"] != "tmp/fresh-demo.html" for entry in first["stale_tmp_entries"]))
        self.assertFalse(cycle._contains_personal(first))
        self.assertNotIn("PRIVATE CHAT SECRET", json.dumps(first, ensure_ascii=False))
        self.assertEqual(before, after)
        self.assertTrue(private.is_file())

    def test_yearly_health_counts_dormant_projects_and_core_identity_methods(self):
        for relative, title in (
            ("/semantic/entities/you.md", "workspace-owner"),
            ("/semantic/entities/self.md", "Jarvis"),
            ("/semantic/entities/collaboration.md", "协作"),
        ):
            write_page(
                self.project,
                relative,
                title=title,
                generated={"at": "2026-12-20T08:00:00+08:00"},
                verified={"at": "2026-12-21T08:00:00+08:00"},
                body=f"# {title}\n\n核心页\n",
            )
        method = write_page(
            self.project,
            "/semantic/methods/review.md",
            title="复盘方法",
            generated={"at": "2026-12-20T08:00:00+08:00"},
            body="# 复盘方法\n\n正文\n",
        )
        write_page(self.project, "/semantic/methods/index.md", title="方法索引")
        dormant = write_page(
            self.project,
            "/semantic/entities/projects/dormant.md",
            title="休眠项目",
            generated={"at": "2026-01-01T08:00:00+08:00"},
            body="# 休眠项目\n\n旧项目\n",
        )
        write_page(
            self.project,
            "/semantic/entities/projects/fresh.md",
            title="活跃项目",
            generated={"at": "2026-12-20T08:00:00+08:00"},
        )
        write_page(
            self.project,
            "/semantic/entities/projects/retired.md",
            title="废弃项目",
            status="deprecated",
            generated={"at": "2026-01-01T08:00:00+08:00"},
        )
        write_page(self.project, "/semantic/entities/projects/index.md", title="项目索引")
        write_page(
            self.project,
            "/semantic/methods/old.md",
            title="旧方法",
            status="deprecated",
            generated={"at": "2026-01-01T08:00:00+08:00"},
        )
        write_page(
            self.project,
            "/episodic/2026/12/24/event.md",
            title="经历",
            generated={"at": "2026-12-24T18:00:00+08:00"},
        )
        write_page(self.project, "/episodic/index.md", title="经历索引")
        write_page(self.project, "/archive/2025/frozen.md", title="归档")
        write_page(self.project, "/archive/index.md", title="归档索引")

        result = health.build_yearly_mneme_health(
            self.project,
            year="2026",
            start=datetime.fromisoformat("2026-01-01T00:00:00+08:00"),
            end=YEAR_END,
            dormant_days=90,
        )

        self.assertTrue(result["available"])
        self.assertEqual(result["horizon"], "yearly")
        self.assertEqual(result["year"], "2026")
        self.assertEqual(
            result["window"],
            {
                "start": "2026-01-01T00:00:00+08:00",
                "end": "2026-12-31T23:59:59+08:00",
            },
        )
        self.assertEqual(
            result["vault_counts"],
            {
                "episodic_active": 1,
                "semantic_active": 6,
                "semantic_deprecated": 2,
                "archive": 1,
            },
        )
        self.assertEqual(
            result["dormant_projects"],
            [
                {
                    "path": "/semantic/entities/projects/dormant.md",
                    "title": "休眠项目",
                    "updated_at": "2026-01-01T08:00:00+08:00",
                    "body_chars": len("# 休眠项目\n\n旧项目".strip()),
                }
            ],
        )
        self.assertEqual(
            [item["path"] for item in result["core_identity_and_methods"]],
            [
                "/semantic/entities/collaboration.md",
                "/semantic/entities/self.md",
                "/semantic/entities/you.md",
                "/semantic/methods/review.md",
            ],
        )
        you = next(
            item
            for item in result["core_identity_and_methods"]
            if item["path"] == "/semantic/entities/you.md"
        )
        self.assertEqual(you["verified_at"], "2026-12-21T08:00:00+08:00")
        self.assertEqual(you["body_chars"], len("# workspace-owner\n\n核心页".strip()))
        self.assertNotIn("/semantic/methods/old.md", [item["path"] for item in result["core_identity_and_methods"]])
        self.assertTrue(method.is_file())
        self.assertEqual(result["parse_warnings"], [])

    def test_bundle_contexts_mount_health_use_end_of_day_and_keep_memory_tmp_read_only(self):
        private = write_page(
            self.project,
            "/semantic/entities/life/private.md",
            title="私人页",
            scope="personal",
            generated={"at": "2026-12-20T08:00:00+08:00"},
            body="PRIVATE CHAT SECRET\n",
        )
        write_page(
            self.project,
            "/semantic/recent.md",
            title="近期记录",
            generated={"at": "2026-12-20T08:00:00+08:00"},
            body="# 近期记录\n",
        )
        tmp_file = self.project / "tmp/keep.txt"
        tmp_file.parent.mkdir(parents=True, exist_ok=True)
        tmp_file.write_text("keep", encoding="utf-8")
        before = {
            "memory": snapshot_tree(self.project / "memory"),
            "tmp": snapshot_tree(self.project / "tmp"),
        }
        store = FakeS3()
        with patch.object(cycle, "storage_client", return_value=(store, "portable-workspace")):
            week = cycle.run_bundle_week(
                self.project,
                cutoff=datetime.fromisoformat("2026-12-25T20:30:00+08:00"),
            )
            month = cycle.run_bundle_month(
                self.project,
                month="2026-12",
                now=datetime.fromisoformat("2027-01-02T21:00:00+08:00"),
            )
            year = cycle.run_bundle_year(
                self.project,
                year="2026",
                now=datetime.fromisoformat("2027-01-02T21:00:00+08:00"),
            )
        after = {
            "memory": snapshot_tree(self.project / "memory"),
            "tmp": snapshot_tree(self.project / "tmp"),
        }

        contexts = [
            json.loads(Path(result["local_path"]).read_text(encoding="utf-8"))
            for result in (week, month, year)
        ]
        self.assertEqual(
            [context["kind"] for context in contexts],
            ["weekly-review", "monthly-review", "yearly-review"],
        )
        self.assertEqual(
            contexts[0]["mneme_health"]["window"]["end"],
            "2026-12-25T20:30:00+08:00",
        )
        self.assertEqual(
            contexts[1]["mneme_health"]["window"]["end"],
            "2026-12-31T23:59:59+08:00",
        )
        self.assertEqual(
            contexts[2]["mneme_health"]["window"]["end"],
            "2026-12-31T23:59:59+08:00",
        )
        for context in contexts:
            self.assertIn("mneme_health", context)
            self.assertTrue(context["mneme_health"]["available"])
            self.assertFalse(cycle._contains_personal(context["mneme_health"]))
            self.assertNotIn("PRIVATE CHAT SECRET", json.dumps(context["mneme_health"], ensure_ascii=False))
        self.assertEqual(before, after)
        self.assertTrue(private.is_file())

    def test_empty_vault_and_malformed_frontmatter_degrade_without_writes(self):
        empty = self.project / "empty"
        start = datetime.fromisoformat("2026-12-01T00:00:00+08:00")
        end = YEAR_END
        weekly = health.build_weekly_mneme_health(empty, start=start, end=end)
        monthly = health.build_monthly_mneme_health(
            empty,
            month="2026-12",
            start=start,
            end=end,
        )
        yearly = health.build_yearly_mneme_health(
            empty,
            year="2026",
            start=datetime.fromisoformat("2026-01-01T00:00:00+08:00"),
            end=end,
        )
        self.assertFalse(weekly["available"])
        self.assertFalse(monthly["available"])
        self.assertFalse(yearly["available"])
        self.assertEqual(weekly["parse_warnings"], [])
        self.assertEqual(monthly["parse_warnings"], [])
        self.assertEqual(yearly["parse_warnings"], [])
        self.assertEqual(weekly["episodic_touched"], [])
        self.assertEqual(weekly["semantic_touched"], [])
        self.assertEqual(weekly["unconsolidated_episodic"], [])
        self.assertEqual(weekly["recent_sections"], [])
        self.assertEqual(weekly["expired_stale_pages"], [])
        self.assertEqual(weekly["open_drafts"], [])
        self.assertEqual(monthly["oversized_semantic_pages"], [])
        self.assertEqual(monthly["orphan_semantic_pages"], [])
        self.assertEqual(monthly["rotation_sample"], [])
        self.assertEqual(monthly["stale_tmp_entries"], [])
        self.assertEqual(yearly["dormant_projects"], [])
        self.assertEqual(yearly["core_identity_and_methods"], [])
        self.assertEqual(
            yearly["vault_counts"],
            {
                "episodic_active": 0,
                "semantic_active": 0,
                "semantic_deprecated": 0,
                "archive": 0,
            },
        )

        missing = write_raw_page(
            self.project,
            "/semantic/missing-frontmatter.md",
            "# Missing frontmatter\n\n正文\n",
        )
        broken = write_raw_page(
            self.project,
            "/semantic/broken-frontmatter.md",
            "---\n"
            "title: [unterminated\n"
            "status: stable\n"
            "---\n"
            "# Broken fallback\n\n正文\n",
        )
        before = snapshot_tree(self.project / "memory")
        result = health.build_monthly_mneme_health(
            self.project,
            month="2026-12",
            start=start,
            end=end,
            rotation_limit=10,
        )
        after = snapshot_tree(self.project / "memory")
        warning_paths = result["parse_warnings"]
        self.assertEqual(
            warning_paths,
            [
                "/semantic/broken-frontmatter.md",
                "/semantic/missing-frontmatter.md",
            ],
        )
        rotation = {item["path"]: item for item in result["rotation_sample"]}
        self.assertEqual(rotation["/semantic/missing-frontmatter.md"]["title"], "Missing frontmatter")
        self.assertEqual(rotation["/semantic/broken-frontmatter.md"]["title"], "Broken fallback")
        self.assertEqual(before, after)
        self.assertTrue(missing.is_file())
        self.assertTrue(broken.is_file())


if __name__ == "__main__":
    unittest.main()
