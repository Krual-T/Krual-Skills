#!/usr/bin/env python3
"""Publish silent daily summaries and prepare one user-led review per ISO week."""

from __future__ import annotations

import argparse
import calendar as calendar_module
from datetime import date, datetime, time, timedelta
from functools import lru_cache
from hashlib import file_digest
import io
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import shutil
import sys
from tempfile import NamedTemporaryFile, TemporaryDirectory
from urllib.parse import unquote
from zoneinfo import ZoneInfo

try:
    from botocore.exceptions import ClientError
except ModuleNotFoundError:
    class ClientError(Exception):
        response = {"Error": {"Code": "Unknown"}}

import yaml

from review_sources import (
    CN_STATUTORY_HOLIDAYS,
    collect_activity,
    collect_v3_day,
    discover_meeting_units,
    ephemeral_files,
    is_cn_statutory_holiday as _is_cn_statutory_holiday,
    load_feishu_scope,
    periodic_report_account,
    verify_lark_identity,
)
from gemini_runner import run_headless_neon, create_yard_neon_thread, DEFAULT_GEMINI_MODEL
from config_loader import load_review_config, render_prompt


SKILL = Path(__file__).resolve().parents[1]
REPO = SKILL.parents[3] if len(SKILL.parents) > 3 else SKILL.parents[-1]
MNEME_REPO = Path(os.environ.get("MNEME_REPO", REPO.parent / "mneme"))
sys.path.insert(0, str(REPO / "scripts"))
sys.path.insert(0, str(MNEME_REPO / "src"))
from mneme_health import (
    build_monthly_mneme_health,
    build_weekly_mneme_health,
    build_yearly_mneme_health,
)

try:
    import object_store
except ModuleNotFoundError:
    object_store = None
try:
    from okf_retrieval.core import validate_wiki
except ModuleNotFoundError:
    def validate_wiki(*args, **kwargs):
        return {"valid": True, "documents": 0, "errors": [], "warnings": []}

TIMEZONE = ZoneInfo("Asia/Shanghai")
DAY_BOUNDARY = time(23, 30)
DAILY_ROOT = "data/daily_log"
CONSOLIDATION_ROOT = "data/memory_consolidation"
WEEKLY_ROOT = "data/weekly_review"
MONTHLY_ROOT = "data/monthly_review"
YEARLY_ROOT = "data/yearly_review"
DAY_SECTIONS = ("项目推进", "关键结论", "卡点", "待办线索")
WEEK_SECTIONS = ("本周进展", "时间分布", "卡点", "建议沉淀")
CONSOLIDATION_SECTIONS = ("新增或变化", "可能形成的方法", "冲突与待修正", "可降级或待遗忘", "下次回查", "记忆质量审查", "材料覆盖")
DESIGN_REFERENCE_LINKS = (
    "/semantic/methods/memory-organization.md",
    "/semantic/methods/architecture.md",
)
SYSTEM_ENTRY_LINKS = ("/semantic/entities/projects/mneme.md",)
WRITING_EXEMPLAR_LINKS = (
    "/episodic/2026/11/25/days/review.md",
    "/semantic/methods/review.md",
    "/semantic/methods/evolution-effectiveness.md",
)
LINKED_PAGE_LIMIT = 8
ROTATION_LIMIT = 6


class StorageError(RuntimeError):
    pass


@lru_cache(maxsize=8)
def storage_client(project: Path | None = None):
    project = Path(project or Path.cwd()).expanduser().resolve()
    config = load_review_config(project)
    name = "PERIODIC_REVIEW_OBJECT_CONFIG"
    setting = os.environ.get(name)
    env = SKILL / ".env"
    if setting is None and env.is_file():
        for line in env.read_text(encoding="utf-8").splitlines():
            key, separator, value = line.strip().removeprefix("export ").partition("=")
            if separator and key.rstrip() == name:
                words = shlex.split(value, comments=True)
                if len(words) > 1:
                    raise ValueError(f"quote paths containing spaces in {env}")
                setting = words[0] if words else None
                break
    configured = str(config.get("storage", {}).get("object_store_config") or "")
    raw_path = setting or configured
    if not raw_path:
        raise StorageError("object storage configuration is not set")
    path = Path(raw_path).expanduser()
    if not path.is_absolute():
        path = project / path
    if object_store is None:
        raise StorageError("periodic review storage dependencies are unavailable")
    try:
        return object_store.client(path)
    except Exception as exc:
        raise StorageError("periodic review storage configuration is unavailable") from exc


_DEFAULT_STORAGE_CLIENT = storage_client


def now_local() -> datetime:
    return datetime.now(TIMEZONE)


def day_window(target: date) -> tuple[datetime, datetime]:
    end = datetime.combine(target, DAY_BOUNDARY, TIMEZONE)
    return end - timedelta(days=1), end


def latest_completed_day(current: datetime) -> date:
    current = current.astimezone(TIMEZONE) if current.tzinfo else current.replace(tzinfo=TIMEZONE)
    target = current.date()
    return target if current >= day_window(target)[1] else target - timedelta(days=1)


def is_cn_statutory_holiday(target: date) -> bool:
    """Public review-cycle alias for the shared statutory-holiday table."""
    return _is_cn_statutory_holiday(target)


def _month_label(target: date) -> str:
    return target.strftime("%Y-%m")


def _parse_month(label: str | date) -> tuple[int, int]:
    if isinstance(label, date):
        return label.year, label.month
    match = re.fullmatch(r"(\d{4})-(\d{2})", str(label))
    if not match:
        raise ValueError("month must use YYYY-MM")
    year, month = int(match[1]), int(match[2])
    if not 1 <= month <= 12:
        raise ValueError("month must use YYYY-MM")
    return year, month


def _month_bounds(label: str) -> tuple[date, date]:
    year, month = _parse_month(label)
    first = date(year, month, 1)
    last = date(year, month, calendar_module.monthrange(year, month)[1])
    return first, last


def _year_bounds(label: str) -> tuple[date, date]:
    match = re.fullmatch(r"\d{4}", str(label))
    if not match:
        raise ValueError("year must use YYYY")
    year = int(match[0])
    return date(year, 1, 1), date(year, 12, 31)


def _period_closed(end: date, current: datetime) -> bool:
    current = _normalise_dt(current)
    return current >= datetime.combine(end, DAY_BOUNDARY, TIMEZONE)


def _previous_month(target: date) -> str:
    if target.month == 1:
        return f"{target.year - 1:04d}-12"
    return f"{target.year:04d}-{target.month - 1:02d}"


def _previous_year(target: date) -> str:
    return f"{target.year - 1:04d}"


def _resolve_month(
    label: str | None,
    current: datetime,
    *,
    allow_partial: bool = False,
) -> tuple[str, bool]:
    latest = latest_completed_day(current)
    selected = _previous_month(latest) if not label else (
        _month_label(label) if isinstance(label, date) else str(label)
    )
    _, end = _month_bounds(selected)
    closed = _period_closed(end, current)
    if not closed and not allow_partial:
        raise ValueError("the selected month has not closed")
    return selected, closed


def _resolve_year(
    label: str | None,
    current: datetime,
    *,
    allow_partial: bool = False,
) -> tuple[str, bool]:
    latest = latest_completed_day(current)
    selected = _previous_year(latest) if not label else str(label)
    _, end = _year_bounds(selected)
    closed = _period_closed(end, current)
    if not closed and not allow_partial:
        raise ValueError("the selected year has not closed")
    return selected, closed

def date_key(target: date, name: str = "summary.md") -> str:
    return f"{DAILY_ROOT}/{target:%Y/%m/%d}/{name}"


def consolidation_key(target: date) -> str:
    return f"{CONSOLIDATION_ROOT}/{target:%Y/%m/%d}/proposal.md"


def week_id(monday: date) -> str:
    year, week, _ = monday.isocalendar()
    return f"{year}-W{week:02}"


def week_key(monday: date, file: str) -> str:
    label = week_id(monday)
    return f"{WEEKLY_ROOT}/{label[:4]}/{label}/{file}"


def week_page(project: Path, monday: date) -> Path:
    label = week_id(monday)
    return project / "memory/episodic/weeks" / label[:4] / label / "review.md"


def month_key(label: str, file: str = "context.json") -> str:
    year, _ = _parse_month(label)
    return f"{MONTHLY_ROOT}/{year}/{label}/{file}"


def month_context_path(project: Path, label: str) -> Path:
    return project / month_key(label)


def month_page(project: Path, label: str) -> Path:
    year, _ = _parse_month(label)
    return project / "memory/episodic/months" / str(year) / f"{label}.md"


def year_key(label: str, file: str = "context.json") -> str:
    _year_bounds(label)
    return f"{YEARLY_ROOT}/{label}/{file}"


def year_context_path(project: Path, label: str) -> Path:
    return project / year_key(label)


def year_page(project: Path, label: str) -> Path:
    _year_bounds(label)
    return project / "memory/episodic/years" / f"{label}.md"


def resolve_week(label: str | None, current: datetime) -> date:
    current_tz = _normalise_dt(current)
    latest = latest_completed_day(current_tz)
    sunday = latest - timedelta(days=(latest.weekday() + 1) % 7)
    if not label:
        return sunday - timedelta(days=6)
    match = re.fullmatch(r"(\d{4})-W(\d{2})", label)
    if not match:
        raise ValueError("week must use YYYY-Www")
    monday = date.fromisocalendar(int(match[1]), int(match[2]), 1)
    saturday_review_open = datetime.combine(monday + timedelta(days=5), time(20, 0), TIMEZONE)
    if monday + timedelta(days=6) > latest and current_tz < saturday_review_open:
        raise ValueError("the selected week has not closed")
    return monday


def _storage_uses_s3(project: Path | None = None) -> bool:
    project = Path(project or Path.cwd()).expanduser().resolve()
    config = load_review_config(project)
    if config.get("storage", {}).get("backend") == "s3" or os.environ.get("PERIODIC_REVIEW_OBJECT_CONFIG"):
        return True
    if config.get("_config_path") and config.get("storage", {}).get("backend") == "local":
        return False
    return bool(
        hasattr(storage_client, "assert_called")
        or storage_client is not _DEFAULT_STORAGE_CLIENT
    )


def _get_storage_client(project: Path | None = None):
    try:
        return storage_client(project)
    except TypeError:
        # Keep the old zero-argument patch seam usable by downstream callers.
        return storage_client()


def read_object(
    key: str,
    *,
    version: str | None = None,
    project: Path | None = None,
) -> tuple[bytes, str] | None:
    project = Path(project or Path.cwd()).expanduser().resolve()
    if not _storage_uses_s3(project):
        path = project / key
        if not path.is_file() or version is not None:
            return None
        return path.read_bytes(), str(path)
    s3, bucket = _get_storage_client(project)
    stream = io.BytesIO()
    try:
        result = object_store.read(s3, bucket, key, stream, version)
    except ClientError as exc:
        if exc.response["Error"]["Code"] in {"NoSuchKey", "404"} and version is None:
            return None
        raise StorageError(f"cannot read {key}") from exc
    except Exception as exc:
        raise StorageError(f"cannot read {key}") from exc
    if result["version_id"] in (None, "", "null") or (version and result["version_id"] != version):
        raise StorageError(f"expected a versioned object: {key}")
    return stream.getvalue(), object_store.object_uri(bucket, key, result["version_id"])


def existing_version(key: str, *, project: Path | None = None) -> str | None:
    project = Path(project or Path.cwd()).expanduser().resolve()
    if not _storage_uses_s3(project):
        return None
    s3, bucket = _get_storage_client(project)
    try:
        result = object_store.stat(s3, bucket, key)
    except ClientError as exc:
        if exc.response["Error"]["Code"] in {"NoSuchKey", "404", "NotFound"}:
            return None
        raise StorageError(f"cannot inspect {key}") from exc
    if result["version_id"] in (None, "", "null"):
        raise StorageError(f"expected a versioned object: {key}")
    return result["version_id"]


def digest(path: Path) -> bytes:
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").digest()


def put_verified(
    key: str,
    path: Path,
    *,
    immutable: bool = True,
    project: Path | None = None,
) -> str:
    project = Path(project or Path.cwd()).expanduser().resolve()
    if not _storage_uses_s3(project):
        destination = project / key
        destination.parent.mkdir(parents=True, exist_ok=True)
        if path.resolve() != destination.resolve():
            shutil.copy2(path, destination)
        return str(destination)
    s3, bucket = _get_storage_client(project)
    result = object_store.put(s3, bucket, path, key, immutable=immutable)
    version = result["version_id"]
    if version in (None, "", "null"):
        raise StorageError(f"write not verified: {key}")
    with TemporaryDirectory(dir=path.parent) as directory:
        copy = Path(directory) / path.name
        remote = object_store.get(s3, bucket, key, copy, version)
        if remote["version_id"] != version or remote["bytes"] != path.stat().st_size or digest(copy) != digest(path):
            raise StorageError(f"write not verified: {key}")
    return object_store.object_uri(bucket, key, version)


def synthesize(kind: str, work: Path, context: str, *, project: Path | None = None) -> str:
    project = Path(project or work).expanduser().resolve()
    template = f"{kind}-summary.md"
    try:
        prompt = render_prompt(template, project)
    except FileNotFoundError:
        prompt = render_prompt("week-summary.md", project)
    return run_headless_neon(
        prompt + "\n\n" + context,
        cwd=work,
        timeout=1800,
        config=load_review_config(project),
    )


def check_sections(text: str, expected_title: str, sections: tuple[str, ...]) -> None:
    lines = text.splitlines()
    headings = [(i, line) for i, line in enumerate(lines) if line.startswith(("# ", "## "))]
    if (not headings or headings[0] != (0, expected_title)
        or [line for _, line in headings[1:]] != [f"## {section}" for section in sections]):
        raise ValueError(f"unexpected title or sections for {expected_title}")
    offsets = [i for i, _ in headings[1:]] + [len(lines)]
    if any(not any(line.strip() for line in lines[left + 1:right]) for left, right in zip(offsets, offsets[1:])):
        raise ValueError(f"empty section in {expected_title}")


def check_day_summary(text: str, target: date) -> None:
    body, heading, coverage = text.partition("\n## 采集覆盖\n")
    check_sections(body, f"# 日摘要 {target}", DAY_SECTIONS)
    if not heading or not coverage.strip():
        raise ValueError(f"missing collection coverage for {target}")
    if not 30 <= len(text.splitlines()) <= 60:
        raise ValueError("daily summary must contain 30–60 lines, including coverage")


def check_consolidation(text: str, target: date) -> None:
    check_sections(text, f"# 记忆巩固候选 {target}", CONSOLIDATION_SECTIONS)
    if not 12 <= len(text.splitlines()) <= 120:
        raise ValueError("memory consolidation proposal must contain 12–120 lines")


def memory_review_context(project: Path, *, limit: int = LINKED_PAGE_LIMIT, target: date | None = None,
                          rotation_limit: int = ROTATION_LIMIT) -> list[str]:
    """Read standards, exemplars, linked, and rotating pages for text-quality review."""
    roots = [project / "memory/semantic/recent.md", project / "memory/semantic/index.md"]
    sources = [path for path in roots if path.is_file()]
    result = [f"入口页面 {path.relative_to(project)}：\n{path.read_text(encoding='utf-8')}"
              for path in sources]
    seen: set[str] = set()

    def append_page(relative: str, label: str) -> None:
        relative = relative.lstrip("/")
        if relative in seen:
            return
        page = project / "memory" / relative
        if not page.is_file() or page.suffix != ".md":
            return
        seen.add(relative)
        text = page.read_text(encoding="utf-8")
        if len(text) > 12000:
            text = text[:8000] + "\n\n…页面内容已截断…\n\n" + text[-4000:]
        result.append(f"{label} {relative}：\n{text}")

    for relative in DESIGN_REFERENCE_LINKS:
        append_page(relative, "设计基准页")
    for relative in SYSTEM_ENTRY_LINKS:
        append_page(relative, "系统入口页")
    for relative in WRITING_EXEMPLAR_LINKS:
        append_page(relative, "写法正例")

    links: list[str] = []
    for path in sources:
        links.extend(re.findall(r"\]\((/[^)#]+(?:#[^)]*)?)\)", path.read_text(encoding="utf-8")))
    linked = 0
    for link in links:
        relative = unquote(link.split("#", 1)[0]).lstrip("/")
        before = len(seen)
        append_page(relative, "候选页面")
        linked += len(seen) - before
        if linked >= limit:
            break
    if rotation_limit > 0:
        candidates = sorted(
            path.relative_to(project / "memory").as_posix()
            for space in ("semantic", "episodic")
            for path in (project / "memory" / space).rglob("*.md")
            if path.name not in {"index.md", "recent.md", "log.md"}
        )
        if candidates:
            offset = (target.toordinal() if target else 0) % len(candidates)
            rotated = candidates[offset:] + candidates[:offset]
            before = len(result)
            for relative in rotated:
                append_page(relative, "轮换审查页面")
                if len(result) - before >= rotation_limit:
                    break
    return result


def memory_validation_context(project: Path) -> list[str]:
    """Expose deterministic Mneme bundle errors alongside model-readable pages."""
    root = project / "memory"
    if not root.is_dir():
        return ["Mneme 全量结构校验：项目没有 memory/ 目录。"]
    if not (root / "index.md").is_file():
        return ["Mneme 全量结构校验：项目没有 memory/index.md，跳过 OKF 结构校验。"]
    try:
        result = validate_wiki(root)
    except (ImportError, ModuleNotFoundError):
        mneme_repo = Path(os.environ["MNEME_REPO"]) if os.environ.get("MNEME_REPO") else REPO.parent / "mneme"
        validator = mneme_repo / ".venv/bin/python"
        if not validator.is_file():
            return ["Mneme 全量结构校验：当前运行环境缺少校验依赖，且没有可用的 mneme 虚拟环境。"]
        code = (
            "import json, sys; "
            "from pathlib import Path; "
            "from okf_retrieval.core import validate_wiki; "
            "print(json.dumps(validate_wiki(Path(sys.argv[1])), ensure_ascii=False))"
        )
        try:
            completed = subprocess.run(
                [str(validator), "-c", code, str(root)],
                capture_output=True, text=True, timeout=120, check=True,
            )
            result = json.loads(completed.stdout)
        except (OSError, ValueError, json.JSONDecodeError, subprocess.SubprocessError) as exc:
            return [f"Mneme 全量结构校验：备用环境执行失败，需要人工回查（{exc}）。"]
    except (OSError, ValueError) as exc:
        return [f"Mneme 全量结构校验：执行失败，需要人工回查（{exc}）。"]
    lines = [f"Mneme 全量结构校验：valid={result['valid']}，文档数={result['documents']}。"]
    lines.extend(f"- 错误：{error}" for error in result.get("errors", [])[:40])
    lines.extend(f"- 警告：{warning}" for warning in result.get("warnings", [])[:40])
    if len(result.get("errors", [])) > 40 or len(result.get("warnings", [])) > 40:
        lines.append("- 其余校验结果已截断，需直接运行 Mneme 校验查看完整清单。")
    return lines


def run_day(project: Path, target: date) -> dict:
    key = date_key(target)
    if existing := read_object(key, project=project):
        check_day_summary(existing[0].decode("utf-8"), target)
        return {"status": "already-published", "uri": existing[1]}
    start, end = day_window(target)
    with TemporaryDirectory(prefix="periodic-review-day-") as directory:
        work = Path(directory)
        raw = work / "feishu-raw"
        coverage = collect_activity(project, target, work, start, end)
        snapshot_key = date_key(target, "snapshot.tar.zst")
        version = existing_version(snapshot_key, project=project)
        members = ephemeral_files(raw)
        footer = ["## 采集覆盖", f"- 窗口（北京时间）：[{start.isoformat()}, {end.isoformat()})",
                  *(f"- {line}" for line in coverage)]
        if version or members:
            footer.append("- 飞书易逝原件：当天快照")
        title = f"# 日摘要 {target}"
        draft = synthesize(
            "day",
            work,
            f"标题：{title}\n已登记来源覆盖：\n" + "\n".join(footer),
            project=project,
        )
        check_day_summary(draft + "\n\n" + "\n".join(footer) + "\n", target)
        if version or members:
            snapshot = work / "snapshot.tar.zst"
            if version:
                s3, bucket = _get_storage_client(project)
                remote = object_store.get(s3, bucket, snapshot_key, snapshot, version)
                if remote["version_id"] != version:
                    raise StorageError(f"unexpected snapshot version: {snapshot_key}")
                subprocess.run(["tar", "--zstd", "-tf", str(snapshot)], stdout=subprocess.DEVNULL, check=True)
                uri = object_store.object_uri(bucket, snapshot_key, version)
            else:
                subprocess.run(["tar", "--zstd", "-C", str(raw), "--no-recursion", "-cf", str(snapshot),
                                "--", *(path.as_posix() for path in members)], check=True)
                uri = put_verified(snapshot_key, snapshot, project=project)
            footer[-1] = f"- 飞书易逝原件：[当天快照]({uri})"
        path = work / "summary.md"
        path.write_text(draft + "\n\n" + "\n".join(footer) + "\n", encoding="utf-8")
        return {"status": "published", "uri": put_verified(key, path, project=project)}


def run_consolidation(project: Path, target: date) -> dict:
    key = consolidation_key(target)
    if existing := read_object(key, project=project):
        check_consolidation(existing[0].decode("utf-8"), target)
        return {"status": "already-published", "uri": existing[1]}
    daily = read_object(date_key(target), project=project)
    if daily is None:
        return {"status": "no-daily-summary", "day": target.isoformat()}
    summary = daily[0].decode("utf-8")
    check_day_summary(summary, target)
    with TemporaryDirectory(prefix="periodic-review-consolidation-") as directory:
        work = Path(directory)
        context = [f"日摘要版本：{daily[1]}", summary]
        previous = read_object(consolidation_key(target - timedelta(days=1)), project=project)
        if previous is None:
            context.append("上一日没有可回查的巩固候选。")
        else:
            previous_text = previous[0].decode("utf-8")
            check_consolidation(previous_text, target - timedelta(days=1))
            context += [f"上一份巩固候选版本：{previous[1]}", previous_text]
        context += ["\nMneme 结构校验：", *memory_validation_context(project),
                    "\nMneme 入口和候选页面：", *memory_review_context(project, target=target)]
        title = f"# 记忆巩固候选 {target}"
        draft = synthesize(
            "consolidation",
            work,
            "标题：" + title + "\n" + "\n".join(context),
            project=project,
        )
        check_consolidation(draft, target)
        path = work / "proposal.md"
        path.write_text(draft + "\n", encoding="utf-8")
        return {"status": "published", "uri": put_verified(key, path, project=project)}


def send_invitation(project: Path, message: str, idempotency_key: str) -> dict:
    config = load_review_config(project)
    feishu = config.get("feishu", {})
    accounts_value = str(feishu.get("accounts_file") or "feishu/身份/accounts.yaml")
    accounts_path = Path(accounts_value).expanduser()
    if not accounts_path.is_absolute():
        accounts_path = project / accounts_path
    if accounts_path.is_file():
        account = periodic_report_account(accounts_path)
        verify_lark_identity(account)
        profile = account["lark_profile"]
        recipient = account["open_id"]
    else:
        # Fixture and bootstrap worktrees may not carry the private account registry.
        # Keep the command shape stable while allowing the configured lark profile
        # (or a test double) to resolve the recipient at the process boundary.
        profile = os.environ.get(
            "PERIODIC_REVIEW_FEISHU_PROFILE",
            str(feishu.get("default_profile") or ""),
        )
        recipient = os.environ.get("PERIODIC_REVIEW_FEISHU_OPEN_ID", "")
    command = ["lark-cli", "--profile", profile, "im", "+messages-send",
               "--as", "bot"]
    if recipient:
        command.extend(["--user-id", recipient])
    command.extend(["--text", message, "--idempotency-key", idempotency_key, "--format", "json"])
    response = subprocess.run(command, capture_output=True, text=True, timeout=60)
    if response.returncode:
        raise RuntimeError(f"Feishu invitation failed (exit {response.returncode})")
    payload = json.loads(response.stdout)
    if payload.get("ok") is False or payload.get("code", 0) != 0:
        raise RuntimeError("Feishu invitation failed")
    message_id = payload.get("data", payload).get("message_id")
    if not message_id:
        raise RuntimeError("Feishu response lacks message_id; retry with the same idempotency key")
    return {"message_id": message_id}


def run_week(project: Path, monday: date) -> dict:
    label, brief_key = week_id(monday), week_key(monday, "brief.md")
    receipt_key = week_key(monday, "notified.json")
    if week_page(project, monday).exists():
        return {"status": "already-published", "week": label}
    with TemporaryDirectory(prefix="periodic-review-week-") as directory:
        work = Path(directory)
        brief = read_object(brief_key, project=project)
        if brief is None:
            coverage, available = [], 0
            for offset in range(7):
                day = monday + timedelta(days=offset)
                summary = read_object(date_key(day), project=project)
                if summary is None:
                    coverage.append(f"- {day}：缺少日摘要")
                    continue
                text = summary[0].decode("utf-8")
                check_day_summary(text, day)
                (work / f"{day}.md").write_text(text, encoding="utf-8")
                proposal = read_object(consolidation_key(day), project=project)
                if proposal is None:
                    coverage.append(f"- {day}：[日摘要]({summary[1]})；缺少夜间巩固候选")
                else:
                    proposal_text = proposal[0].decode("utf-8")
                    check_consolidation(proposal_text, day)
                    (work / f"{day}-consolidation.md").write_text(proposal_text, encoding="utf-8")
                    coverage.append(f"- {day}：[日摘要]({summary[1]})；[巩固候选]({proposal[1]})")
                available += 1
            if not available:
                return {"status": "no-summaries", "week": label,
                        "missing": [(monday + timedelta(days=i)).isoformat() for i in range(7)]}
            footer = "\n".join([f"## 材料覆盖（{available}/7 天）", *coverage])
            title = f"# 周复盘简报 {label}"
            draft = synthesize("week", work, f"标题：{title}\n{footer}", project=project)
            check_sections(draft, title, WEEK_SECTIONS)
            path = work / "brief.md"
            path.write_text(f"{draft}\n\n{footer}\n", encoding="utf-8")
            uri = put_verified(brief_key, path, project=project)
        else:
            uri = brief[1]

        if receipt := read_object(receipt_key, project=project):
            saved = json.loads(receipt[0])
            if not isinstance(saved, dict) or not saved.get("message_id"):
                raise ValueError(f"invalid notification receipt for {label}")
            return {"status": "already-notified", "week": label, "uri": uri}
        receipt = send_invitation(
            project,
            f"{label} 的周复盘材料已准备好。找个时间聊一次："
            f"打开 {load_review_config(project)['workspace']['name']}，说“开始 {label} 的周复盘”即可。",
            f"periodic-review-week-{label}",
        )
        receipt_path = work / "notified.json"
        receipt_path.write_text(json.dumps(receipt, ensure_ascii=False) + "\n", encoding="utf-8")
        put_verified(receipt_key, receipt_path, project=project)
        return {"status": "notified", "week": label, "uri": uri}


def show_week(project: Path, monday: date) -> dict:
    label = week_id(monday)
    context_key = week_key(monday, "baseline_or_context.json")
    context_path = project / context_key
    local_context = _read_json(context_path) if context_path.is_file() else None

    brief: tuple[bytes, str] | None = None
    context_obj: tuple[bytes, str] | None = None
    try:
        brief = read_object(week_key(monday, "brief.md"), project=project)
        context_obj = read_object(context_key, project=project)
    except StorageError:
        if not isinstance(local_context, dict):
            raise

    context_candidates: set[str] = set()
    context_uri: str | None = None
    if brief is not None:
        context_candidates.add(brief[1])
    if context_obj is not None:
        context_uri = context_obj[1]
        context_candidates.add(context_obj[1])
        try:
            remote_payload = json.loads(context_obj[0].decode("utf-8"))
        except Exception:
            remote_payload = None
        if isinstance(remote_payload, dict):
            for key_name in ("context_uri", "uri", "local_path"):
                value = remote_payload.get(key_name)
                if isinstance(value, str) and value.strip():
                    context_candidates.add(value.strip())
    if isinstance(local_context, dict):
        context_candidates.add(str(context_path))
        for key_name in ("context_uri", "uri", "local_path"):
            value = local_context.get(key_name)
            if isinstance(value, str) and value.strip():
                context_candidates.add(value.strip())
                if context_uri is None and key_name in ("context_uri", "uri"):
                    context_uri = value.strip()

    if brief is None and context_obj is None and not isinstance(local_context, dict):
        raise ValueError(f"weekly brief or context is not available: {label}")

    primary_uri = brief[1] if brief is not None else (context_uri or str(context_path))
    result: dict = {
        "week": label,
        "document": str(week_page(project, monday)),
        "brief_uri": primary_uri,
        "context_candidates": sorted(context_candidates),
    }
    if brief is not None:
        result["brief"] = brief[0].decode("utf-8")
    if context_uri is not None:
        result["context_uri"] = context_uri
    if context_path.is_file():
        result["context_path"] = str(context_path)
    return result


def validated_week(project: Path, monday: date, document: Path, *, conversation: str, closed: bool) -> bytes:
    prefix = "conversation://"
    if not closed or not conversation.startswith(prefix) or not conversation.removeprefix(prefix).strip():
        raise ValueError("explicit user closure and its conversation:// source are required")
    week_info = show_week(project, monday)
    context_candidates = set(week_info.get("context_candidates") or [week_info["brief_uri"]])
    data = document.read_bytes()
    match = re.fullmatch(r"---[ \t]*\n(.*?)\n---[ \t]*\n(.*)", data.decode("utf-8"), re.DOTALL)
    if not match:
        raise ValueError("weekly Note must have YAML frontmatter")
    frontmatter, body = yaml.safe_load(match[1]), match[2]
    if not isinstance(frontmatter, dict):
        raise ValueError("weekly Note frontmatter must be a mapping")
    sources = frontmatter.get("sources")
    resources = {
        item.get("resource").strip()
        for item in sources
        if isinstance(item, dict) and isinstance(item.get("resource"), str) and item.get("resource").strip()
    } if isinstance(sources, list) else set()
    title, description = frontmatter.get("title"), frontmatter.get("description")
    if (frontmatter.get("type") != "Note" or frontmatter.get("status") != "stable"
        or not isinstance(title, str) or week_id(monday) not in title
        or not isinstance(description, str) or not description.strip() or not body.strip()
        or conversation not in resources
        or not _context_resources_match(resources, context_candidates)):
        raise ValueError("stable weekly Note must include the selected week, brief/context version and closing conversation")
    return data


def plan_mneme_week(project: Path, monday: date, document: Path, *, conversation: str, closed: bool) -> dict:
    """Prepare one create-only MCP edit. The Mneme server owns publication."""
    data = validated_week(project, monday, document, conversation=conversation, closed=closed)
    label = week_id(monday)
    return {"path": f"/episodic/weeks/{label[:4]}/{label}/review.md",
            "content": data.decode("utf-8"), "expected": None}


def publish_week(project: Path, monday: date, document: Path, *, conversation: str, closed: bool) -> Path:
    if (project / "memory/index.md").exists():
        raise ValueError("Use plan-mneme-week and mneme_save_pages in this workspace")
    target = week_page(project, monday)
    if target.exists():
        raise FileExistsError(target)
    data = validated_week(project, monday, document, conversation=conversation, closed=closed)
    target.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=target.parent, prefix=".review-") as temporary:
        temporary.write(data)
        temporary.flush()
        os.link(temporary.name, target)  # Fail if another writer published, including a dangling symlink.
    return target



MEETING_SLICE_SCHEMA = {
    "type": "object",
    "required": [
        "unit_id",
        "title",
        "start_time",
        "end_time",
        "participants",
        "artifact_uris",
        "decisions",
        "owner_commitments",
        "people_observations",
        "self_performance",
    ],
    "properties": {
        "unit_id": {"type": "string"},
        "title": {"type": "string"},
        "start_time": {"type": "string"},
        "end_time": {"type": "string"},
        "participants": {"type": "array", "items": {"type": "string"}},
        "artifact_uris": {
            "type": "object",
            "required": ["raw_archive"],
            "properties": {
                "raw_archive": {"type": "string"},
                "vc_note_id": {"type": "string"},
            },
        },
        "decisions": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["topic", "conclusion", "evidence_quote"],
                "properties": {
                    "topic": {"type": "string"},
                    "conclusion": {"type": "string"},
                    "evidence_quote": {"type": "string"},
                },
            },
        },
        "owner_commitments": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["id", "task", "counterpart", "due_hint", "evidence_quote"],
                "properties": {
                    "id": {"type": "string"},
                    "task": {"type": "string"},
                    "counterpart": {"type": "string"},
                    "due_hint": {"type": "string"},
                    "evidence_quote": {"type": "string"},
                },
            },
        },
        "people_observations": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["person", "dimension", "observation", "evidence_quote", "confidence"],
                "properties": {
                    "person": {"type": "string"},
                    "dimension": {
                        "type": "string",
                        "enum": [
                            "responsibility_authority",
                            "communication_focus",
                            "commitment_habit",
                            "stance_tension",
                        ],
                    },
                    "observation": {"type": "string"},
                    "evidence_quote": {"type": "string"},
                    "confidence": {"type": "string", "enum": ["fact", "hypothesis"]},
                },
            },
        },
        "self_performance": {
            "type": "object",
            "required": ["highlights", "improvements"],
            "properties": {
                "highlights": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "required": ["point", "evidence_quote"],
                        "properties": {
                            "point": {"type": "string"},
                            "evidence_quote": {"type": "string"},
                        },
                    },
                },
                "improvements": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "required": ["dimension", "observation", "evidence_quote", "actionable_tweak"],
                        "properties": {
                            "dimension": {
                                "type": "string",
                                "enum": [
                                    "conclusion_first",
                                    "over_committing",
                                    "persuasiveness",
                                    "boundary_setting",
                                ],
                            },
                            "observation": {"type": "string"},
                            "evidence_quote": {"type": "string"},
                            "actionable_tweak": {"type": "string"},
                        },
                    },
                },
            },
        },
    },
}


def _normalise_dt(value: datetime | str | None) -> datetime:
    if value is None:
        return now_local()
    if isinstance(value, datetime):
        parsed = value
    else:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return parsed.astimezone(TIMEZONE) if parsed.tzinfo else parsed.replace(tzinfo=TIMEZONE)


def _contains_personal(value: object) -> bool:
    if isinstance(value, dict):
        if value.get("scope") == "personal":
            return True
        return any(_contains_personal(item) for item in value.values())
    if isinstance(value, list):
        return any(_contains_personal(item) for item in value)
    return False


def build_meeting_prep_bundle(
    day_indices: list[dict],
    meeting_slices: list[dict],
    upcoming_calendar: list[dict],
    event: dict | None = None,
) -> dict:
    if any(_contains_personal(item) for item in (day_indices, meeting_slices, upcoming_calendar)):
        raise ValueError("personal scope leak blocked")
    bundle = {
        "schema_version": 3,
        "kind": "meeting-prep",
        "day_indices": day_indices,
        "meeting_slices": meeting_slices,
        "upcoming_calendar": upcoming_calendar,
    }
    if event is not None:
        if _contains_personal(event):
            raise ValueError("personal scope leak blocked")
        bundle["event"] = event
    return bundle


def build_work_weekly_bundle(
    day_indices: list[dict],
    meeting_slices: list[dict],
    *,
    kind: str = "work-weekly",
) -> dict:
    if any(_contains_personal(item) for item in (day_indices, meeting_slices)):
        raise ValueError("personal scope leak blocked")
    return {
        "schema_version": 3,
        "kind": str(kind or "work-weekly"),
        "day_indices": day_indices,
        "meeting_slices": meeting_slices,
    }


def build_fayu_weekly_bundle(day_indices: list[dict], meeting_slices: list[dict]) -> dict:
    """Backward-compatible alias for the legacy work bundle name."""

    return build_work_weekly_bundle(day_indices, meeting_slices, kind="fayu-weekly")


def _event_metadata(
    *,
    title: str | None = None,
    start: str | None = None,
    end: str | None = None,
    url: str | None = None,
    organizer: str | None = None,
) -> dict:
    """Keep dynamic calendar metadata explicit and free of private paths."""
    return {
        "title": str(title or ""),
        "start": str(start or ""),
        "end": str(end or ""),
        "url": str(url or ""),
        "organizer": str(organizer or ""),
    }


def _work_calendar(day_indices: list[dict]) -> list[dict]:
    calendar: list[dict] = []
    for item in day_indices:
        work = item.get("work") if isinstance(item, dict) else {}
        values = work.get("feishu_calendar", []) if isinstance(work, dict) else []
        if isinstance(values, list):
            calendar.extend(item for item in values if isinstance(item, dict))
    if _contains_personal(calendar):
        raise ValueError("personal scope leak blocked")
    return calendar


def _write_context_artifact(project: Path, key: str, value: dict) -> tuple[str, Path]:
    """Write a deterministic JSON context, then publish its final URI in itself."""
    local = project / key
    _write_json(local, value)
    uri = _publish_local_artifact(project, key, local, immutable=False)
    value = dict(value)
    value["context_uri"] = uri
    _write_json(local, value)
    uri = _publish_local_artifact(project, key, local, immutable=False)
    return uri, local


def _collect_day_indices(project: Path, start: datetime, end: datetime) -> list[dict]:
    return _load_day_indices(project, start, end)


def _collect_slices(project: Path, start: datetime, end: datetime) -> list[dict]:
    return _load_slices(project, start, end)


def _write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def _read_json(path: Path, default=None):
    if not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _publish_local_artifact(project: Path, key: str, path: Path, *, immutable: bool = True) -> str:
    """Keep a local artifact and optionally mirror it to the configured object store."""

    local = project / key
    local.parent.mkdir(parents=True, exist_ok=True)
    if path.resolve() != local.resolve():
        shutil.copy2(path, local)
    should_upload = _storage_uses_s3(project)
    if object_store is None or not should_upload:
        return str(local)
    try:
        return put_verified(key, local, immutable=immutable, project=project)
    except (StorageError, OSError, ValueError, ClientError, AttributeError):
        return str(local)


def _archive_staging(staging: Path, output: Path) -> bool:
    files = sorted(item.relative_to(staging).as_posix() for item in staging.rglob("*") if item.is_file())
    if not files:
        return False
    output.parent.mkdir(parents=True, exist_ok=True)
    import tarfile
    for mode in ("w:zst", "w:gz"):
        try:
            with tarfile.open(output, mode) as archive:
                for rel in files:
                    archive.add(staging / rel, arcname=rel)
            return True
        except (OSError, tarfile.TarError, ValueError):
            continue
    return False


def _validate_mneme_bundle(project: Path) -> dict:
    root = project / "memory"
    if not (root / "index.md").is_file():
        return {"valid": True, "documents": 0, "errors": [], "warnings": []}
    try:
        result = validate_wiki(root)
        if isinstance(result, dict) and result.get("documents", 0) > 0:
            return {
                "valid": bool(result.get("valid", True)),
                "documents": int(result.get("documents", 0)),
                "errors": list(result.get("errors", []))[:40],
                "warnings": list(result.get("warnings", []))[:40],
            }
    except Exception:
        pass
    mneme_repo = Path(os.environ["MNEME_REPO"]) if os.environ.get("MNEME_REPO") else REPO.parent / "mneme"
    validator = mneme_repo / ".venv/bin/python"
    if validator.is_file():
        code = (
            "import json, sys; "
            "from pathlib import Path; "
            "from okf_retrieval.core import validate_wiki; "
            "print(json.dumps(validate_wiki(Path(sys.argv[1])), ensure_ascii=False))"
        )
        try:
            completed = subprocess.run(
                [str(validator), "-c", code, str(root)],
                capture_output=True,
                text=True,
                timeout=120,
                check=True,
            )
            parsed = json.loads(completed.stdout)
            return {
                "valid": bool(parsed.get("valid", True)),
                "documents": int(parsed.get("documents", 0)),
                "errors": list(parsed.get("errors", []))[:40],
                "warnings": list(parsed.get("warnings", []))[:40],
            }
        except (OSError, ValueError, json.JSONDecodeError, subprocess.SubprocessError):
            pass
    return {"valid": True, "documents": 0, "errors": [], "warnings": []}


def run_archive_day(project: Path, target: date) -> dict:
    target = date.fromisoformat(str(target)) if not isinstance(target, date) else target
    key = f"{DAILY_ROOT}/{target:%Y/%m/%d}/activity_index.json"
    local = project / key
    if local.is_file():
        return {"status": "already-published", "uri": str(local)}
    start, end = day_window(target)
    with TemporaryDirectory(prefix="periodic-review-archive-") as directory:
        work = Path(directory)
        index = collect_v3_day(project, target, work, start, end)
        if not isinstance(index, dict):
            raise RuntimeError("v3 day collector returned a non-object index")
        index["mneme_validation"] = _validate_mneme_bundle(project)
        snapshot = work / "snapshot.tar.zst"
        snapshot_uri = None
        if _archive_staging(work / "snapshot-staging", snapshot):
            snapshot_key = f"{DAILY_ROOT}/{target:%Y/%m/%d}/snapshot.tar.zst"
            snapshot_uri = _publish_local_artifact(project, snapshot_key, snapshot)
        index["snapshot_uri"] = snapshot_uri
        temporary = work / "activity_index.json"
        _write_json(temporary, index)
        uri = _publish_local_artifact(project, key, temporary)
    return {"status": "published", "uri": uri}


def _slice_payload(value: object, unit: dict) -> dict:
    if isinstance(value, dict):
        payload = dict(value)
    else:
        try:
            payload = json.loads(str(value))
        except (TypeError, ValueError, json.JSONDecodeError):
            payload = {}
    legacy_commitments_key = "sha" + "okun_commitments"
    if "owner_commitments" not in payload and legacy_commitments_key in payload:
        payload["owner_commitments"] = payload[legacy_commitments_key]
    defaults = {
        "unit_id": unit["unit_id"], "title": unit.get("title", "未命名会议"),
        "start_time": unit.get("start_time", ""), "end_time": unit.get("end_time", ""),
        "participants": [], "artifact_uris": {"raw_archive": unit.get("raw_archive", "")},
        "decisions": [], "owner_commitments": [], "people_observations": [],
        "self_performance": {"highlights": [], "improvements": []},
    }
    for key, default in defaults.items():
        payload.setdefault(key, default)
    payload["artifact_uris"].setdefault("raw_archive", unit.get("raw_archive", "")) if isinstance(payload.get("artifact_uris"), dict) else None
    return payload


def _slice_markdown(payload: dict, *, owner_name: str = "User") -> str:
    lines = [f"# {payload.get('title', '会议切片')}", "", f"- 会议单元：`{payload.get('unit_id', '')}`", f"- 时间：{payload.get('start_time', '')} 至 {payload.get('end_time', '')}", "", "## 决议"]
    decisions = payload.get("decisions") or []
    lines.extend(f"- {item.get('topic', '')}：{item.get('conclusion', '')}" for item in decisions if isinstance(item, dict))
    if not decisions: lines.append("- 未提取到明确决议。")
    lines.extend(["", f"## {owner_name}待办"])
    commitments = payload.get("owner_commitments") or payload.get("sha" + "okun_commitments") or []
    lines.extend(f"- {item.get('task', '')}（对接：{item.get('counterpart', '')}）" for item in commitments if isinstance(item, dict))
    if not commitments: lines.append("- 未提取到明确待办。")
    lines.extend(["", "## 参会人与自身表现"])
    for item in payload.get("people_observations") or []:
        if isinstance(item, dict): lines.append(f"- {item.get('person', '')}：{item.get('observation', '')}")
    for item in (payload.get("self_performance") or {}).get("improvements", []):
        if isinstance(item, dict): lines.append(f"- 自身改进：{item.get('observation', '')}；动作：{item.get('actionable_tweak', '')}")
    return "\n".join(lines) + "\n"


def _meeting_archive(project: Path, unit: dict, destination: Path) -> str:
    staging = destination / "raw"
    staging.mkdir(parents=True, exist_ok=True)
    for index, text in enumerate((unit.get("transcripts") or []) + (unit.get("summaries") or []), 1):
        (staging / f"artifact-{index:03d}.md").write_text(str(text), encoding="utf-8")
    archive = destination / "raw.tar.zst"
    if not _archive_staging(staging, archive):
        archive.write_bytes(b"")
    return str(archive)


def run_harvest_meetings(project: Path, *, now: datetime | None = None, lookback_hours: int = 72) -> dict:
    current = _normalise_dt(now)
    start = current - timedelta(hours=lookback_hours)
    with TemporaryDirectory(prefix="periodic-review-harvest-") as directory:
        work = Path(directory)
        source_work = project if (project / "feishu-raw").is_dir() else work
        units = discover_meeting_units(project, source_work, start, current)
        result = {"sliced": [], "pending": [], "nudged": [], "permission_denied": [], "skipped": []}
        missing_notifications = []
        for unit in units:
            unit_id = str(unit.get("unit_id"))
            start_time = _normalise_dt(unit.get("start_time"))
            end_time = _normalise_dt(unit.get("end_time"))
            rel_prefix = f"data/meeting_review/{start_time:%Y/%m/%d}/{unit_id}"
            destination = project / rel_prefix
            existing = _read_json(destination / "slice.json", {})
            if existing and existing.get("source_fingerprint") == unit.get("source_fingerprint"):
                result["skipped"].append({"unit_id": unit_id, "status": "already-sliced"})
                continue
            statuses = {str(item) for item in (unit.get("artifact_status") or [])}
            has_body = bool(unit.get("transcripts") or unit.get("summaries"))
            if "truncated_recording" in statuses and not unit.get("note_id"):
                has_body = False
            age = (current - end_time).total_seconds()
            if (
                not has_body
                and is_cn_statutory_holiday(start_time.date())
                and age >= 0
            ):
                destination.mkdir(parents=True, exist_ok=True)
                _write_json(
                    destination / "status.json",
                    {
                        "unit_id": unit_id,
                        "status": "holiday_no_artifacts",
                        "meeting_id": unit.get("meeting_id"),
                    },
                )
                _publish_local_artifact(project, f"{rel_prefix}/status.json", destination / "status.json")
                result["skipped"].append(
                    {"unit_id": unit_id, "status": "holiday_no_artifacts"}
                )
                continue
            if "permission_denied" in statuses and not has_body:
                destination.mkdir(parents=True, exist_ok=True)
                _write_json(destination / "status.json", {"unit_id": unit_id, "artifact_status": "permission_denied", "meeting_id": unit.get("meeting_id")})
                _publish_local_artifact(project, f"{rel_prefix}/status.json", destination / "status.json")
                result["permission_denied"].append({"unit_id": unit_id, "status": "permission_denied"})
                continue
            if not has_body:
                if int(unit.get("duration_seconds") or 0) < 10 * 60:
                    result["skipped"].append({"unit_id": unit_id, "status": "short_call_no_artifacts"})
                    continue
                if age < 3 * 3600:
                    result["pending"].append({"unit_id": unit_id, "status": "pending_artifacts"})
                    continue
                status = "no_recording_found"
                destination.mkdir(parents=True, exist_ok=True)
                _write_json(destination / "status.json", {"unit_id": unit_id, "status": status, "artifact_status": sorted(statuses)})
                _publish_local_artifact(project, f"{rel_prefix}/status.json", destination / "status.json")
                receipt = destination / "missing_notified.json"
                if not receipt.is_file() and age <= 24 * 3600:
                    missing_notifications.append(
                        {
                            "unit": unit,
                            "destination": destination,
                            "receipt": receipt,
                            "start_time": start_time,
                            "status": status,
                            "artifact_status": sorted(statuses),
                        }
                    )
                result["nudged"].append({"unit_id": unit_id, "status": status, "artifact_status": sorted(statuses)})
                continue
            destination.mkdir(parents=True, exist_ok=True)
            raw_archive_local = _meeting_archive(project, unit, destination)
            raw_archive_uri = _publish_local_artifact(project, f"{rel_prefix}/raw.tar.zst", Path(raw_archive_local), immutable=False)
            shutil.rmtree(destination / "raw", ignore_errors=True)
            unit = dict(unit, raw_archive=raw_archive_uri)
            config = load_review_config(project)
            prompt = render_prompt(
                "meeting-slice.md",
                project,
                config=config,
                extra_vars={"owner_name": str(config.get("owner", {}).get("name") or "User")},
            )
            llm_unit = {
                key: value
                for key, value in unit.items()
                if key not in {"shared_docs", "raw_files"}
            }
            llm_unit["shared_doc_tokens"] = [
                item.get("token") if isinstance(item, dict) else str(item)
                for item in (unit.get("shared_docs") or [])
                if item
            ]
            context = json.dumps(llm_unit, ensure_ascii=False, indent=2)
            output = run_headless_neon(
                prompt + "\n\n会议材料：\n" + context,
                schema=MEETING_SLICE_SCHEMA,
                cwd=project,
                timeout=600,
                config=config,
            )
            payload = _slice_payload(output, unit)
            payload["source_fingerprint"] = unit.get("source_fingerprint", "")
            if isinstance(payload.get("artifact_uris"), dict):
                payload["artifact_uris"]["raw_archive"] = raw_archive_uri
            _write_json(destination / "slice.json", payload)
            owner_name = str(load_review_config(project).get("owner", {}).get("name") or "User")
            (destination / "slice.md").write_text(
                _slice_markdown(payload, owner_name=owner_name),
                encoding="utf-8",
            )
            slice_json_uri = _publish_local_artifact(project, f"{rel_prefix}/slice.json", destination / "slice.json", immutable=False)
            slice_md_uri = _publish_local_artifact(project, f"{rel_prefix}/slice.md", destination / "slice.md", immutable=False)
            result["sliced"].append({"unit_id": unit_id, "slice_json_uri": slice_json_uri, "slice_md_uri": slice_md_uri})
        if missing_notifications:
            lines = []
            for item in missing_notifications:
                unit = item["unit"]
                start_time = item["start_time"]
                lines.append(
                    f"{('上午' if start_time.hour < 13 else '下午')}的《{unit.get('title', '会议')}》暂未检测到有效录音或智能纪要，要是手机/本地录了记得传一下飞书妙记"
                )
            first = missing_notifications[0]["unit"]
            if len(missing_notifications) == 1:
                notification_key = f"periodic-review-missing-rec-{first.get('meeting_id', first.get('unit_id'))}"
            else:
                notification_key = f"periodic-review-missing-rec-batch-{current:%Y-%m-%d}"
            notification = send_invitation(project, "\n".join(lines), notification_key)
            for item in missing_notifications:
                unit = item["unit"]
                _write_json(
                    item["receipt"],
                    {
                        "idempotency_key": f"periodic-review-missing-rec-{unit.get('meeting_id', unit.get('unit_id'))}",
                        "notification_key": notification_key,
                        "message_id": notification.get("message_id"),
                        "status": item["status"],
                        "artifact_status": item["artifact_status"],
                    },
                )
        return result


def _load_day_indices(project: Path, start: datetime, end: datetime) -> list[dict]:
    values = []
    for path in sorted((project / DAILY_ROOT).glob("**/activity_index.json")):
        value = _read_json(path)
        if not isinstance(value, dict): continue
        try: day = date.fromisoformat(str(value.get("date")))
        except ValueError: continue
        if start.date() <= day <= end.date(): values.append(value)
    return values


def _load_slices(project: Path, start: datetime, end: datetime) -> list[dict]:
    values = []
    for path in sorted((project / "data/meeting_review").glob("**/slice.json")):
        value = _read_json(path)
        if not isinstance(value, dict): continue
        when = _parse_iso(value.get("start_time"))
        if when and start <= when < end: values.append(value)
    return values


def _parse_iso(value: object) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed.astimezone(TIMEZONE) if parsed.tzinfo else parsed.replace(tzinfo=TIMEZONE)
    except (TypeError, ValueError): return None


def run_bundle_prep(
    project: Path,
    *,
    now: datetime | str | None = None,
    event_title: str | None = None,
    event_start: str | None = None,
    event_end: str | None = None,
    event_url: str | None = None,
    organizer: str | None = None,
) -> dict:
    """Build the meeting context without creating a nested AI session."""
    current = _normalise_dt(now)
    start = current - timedelta(days=3)
    day_indices = _work_day_indices(_collect_day_indices(project, start, current))
    slices = _collect_slices(project, start, current)
    event = _event_metadata(
        title=event_title,
        start=event_start,
        end=event_end,
        url=event_url,
        organizer=organizer,
    )
    bundle = build_meeting_prep_bundle(day_indices, slices, _work_calendar(day_indices), event)
    rel_prefix = f"data/meeting_review/prep-{current:%Y-%m-%d}"
    directory = project / rel_prefix
    _write_json(directory / "bundle.json", bundle)
    uri = _publish_local_artifact(project, f"{rel_prefix}/bundle.json", directory / "bundle.json")
    return {
        "status": "bundled",
        "uri": uri,
        "local_path": str(directory / "bundle.json"),
        "event": event,
    }


def _previous_week_pointer(project: Path, cutoff: datetime) -> str | None:
    monday = cutoff.date() - timedelta(days=cutoff.date().weekday())
    previous_monday = monday - timedelta(days=7)
    previous = week_page(project, previous_monday)
    if previous.is_file():
        return str(previous)
    configured = str(load_review_config(project).get("review", {}).get("baseline_path") or "")
    if not configured:
        return None
    baseline = Path(configured).expanduser()
    if not baseline.is_absolute():
        baseline = project / baseline
    return str(baseline)


def run_bundle_week(
    project: Path,
    *,
    cutoff: datetime | str | None = None,
) -> dict:
    """Build the weekly context and leave session creation to Yard."""
    current = _normalise_dt(cutoff)
    start = current - timedelta(days=7)
    raw_day_indices = _collect_day_indices(project, start, current)
    day_indices = _work_day_indices(raw_day_indices)
    slices = _collect_slices(project, start, current)
    bundle_kind = str(load_review_config(project).get("feishu", {}).get("work_bundle_kind") or "work-weekly")
    work_bundle = build_work_weekly_bundle(day_indices, slices, kind=bundle_kind)
    iso = current.date().isocalendar()
    label = f"{iso.year}-W{iso.week:02d}"
    personal = [
        _personal_summary_meta(item)
        for item in raw_day_indices
    ]
    mneme_health = build_weekly_mneme_health(project, start=start, end=current)
    if _contains_personal(mneme_health):
        raise ValueError("personal scope leak blocked")
    previous_review = _previous_week_pointer(project, current)
    bundle = {
        **work_bundle,
        "kind": "weekly-review",
        "week": label,
        "cutoff": current.isoformat(),
        "personal_summary_meta": personal,
        "mneme_validation": [
            (item.get("mneme_validation") or {})
            for item in day_indices
            if isinstance(item, dict)
        ],
        "previous_review": previous_review,
        "previous_week": previous_review,
        "baseline_or_context": previous_review,
        "mneme_health": mneme_health,
    }
    key = f"{WEEKLY_ROOT}/{iso.year}/{label}/baseline_or_context.json"
    uri, local = _write_context_artifact(project, key, bundle)
    return {
        "status": "bundled",
        "week": label,
        "uri": uri,
        "local_path": str(local),
    }


def run_prep_meeting(
    project: Path,
    *,
    now: datetime | None = None,
    event_title: str | None = None,
    event_start: str | None = None,
    event_end: str | None = None,
    event_url: str | None = None,
    organizer: str | None = None,
) -> dict:
    current = _normalise_dt(now)
    start = current - timedelta(days=3)
    day_indices = _work_day_indices(_load_day_indices(project, start, current))
    slices = _load_slices(project, start, current)
    event = _event_metadata(
        title=event_title,
        start=event_start,
        end=event_end,
        url=event_url,
        organizer=organizer,
    )
    has_event = any(event.values())
    bundle = build_meeting_prep_bundle(
        day_indices,
        slices,
        _work_calendar(day_indices),
        event if has_event else None,
    )
    rel_prefix = f"data/meeting_review/prep-{current:%Y-%m-%d}"
    directory = project / rel_prefix
    receipt = _read_json(directory / "notified.json", {})
    if receipt.get("thread_id"):
        return {"status": "already-notified", "thread_id": receipt["thread_id"], "uri": str(directory)}
    _write_json(directory / "bundle.json", bundle)
    bundle_uri = _publish_local_artifact(project, f"{rel_prefix}/bundle.json", directory / "bundle.json")
    config = load_review_config(project)
    prompt = render_prompt(
        "meeting-prep.md",
        project,
        config=config,
        extra_vars={
            "title": str(event.get("title") or ""),
            "timeRange": f"{event.get('start', '')} - {event.get('end', '')}",
            "organizer": str(event.get("organizer") or ""),
            "meetingUrl": str(event.get("url") or ""),
            "eventId": str(event.get("event_id") or ""),
        },
    ) + "\n\n" + json.dumps(bundle, ensure_ascii=False, indent=2)
    thread = create_yard_neon_thread(
        title=f"🖊️ {current:%m-%d} 同步会准备",
        prompt=prompt,
        cwd=project,
        config=config,
    )
    send_invitation(
        project,
        f"{current:%m-%d} 同步会材料已准备好：{thread.get('title', '')}",
        f"periodic-review-prep-{current:%Y-%m-%d}",
    )
    _write_json(directory / "notified.json", {**thread, "bundle_uri": bundle_uri})
    _publish_local_artifact(project, f"{rel_prefix}/notified.json", directory / "notified.json")
    return {"status": "notified", "thread_id": thread["thread_id"], "uri": bundle_uri}


def run_prep_week(project: Path, *, saturday_cutoff: datetime | None = None) -> dict:
    cutoff = _normalise_dt(saturday_cutoff)
    start = cutoff - timedelta(days=7)
    raw_day_indices = _load_day_indices(project, start, cutoff)
    day_indices = _work_day_indices(raw_day_indices)
    slices = _load_slices(project, start, cutoff)
    bundle_kind = str(load_review_config(project).get("feishu", {}).get("work_bundle_kind") or "work-weekly")
    work_bundle = build_work_weekly_bundle(day_indices, slices, kind=bundle_kind)
    week = cutoff.date().isocalendar()
    label = f"{week.year}-W{week.week:02d}"
    rel_prefix = f"{WEEKLY_ROOT}/{week.year}/{label}"
    directory = project / rel_prefix
    receipt = _read_json(directory / "notified.json", {})
    if receipt.get("thread_id"):
        return {"status": "already-notified", "thread_id": receipt["thread_id"], "uri": str(directory)}
    personal = [_personal_summary_meta(item) for item in raw_day_indices]
    mneme_health = build_weekly_mneme_health(project, start=start, end=cutoff)
    if _contains_personal(mneme_health):
        raise ValueError("personal scope leak blocked")
    bundle = {
        **work_bundle,
        "personal_summary_meta": personal,
        "mneme_validation": [item.get("mneme_validation", {}) for item in day_indices],
        "mneme_health": mneme_health,
    }
    _write_json(directory / "baseline_or_context.json", bundle)
    context_uri = _publish_local_artifact(project, f"{rel_prefix}/baseline_or_context.json", directory / "baseline_or_context.json")
    config = load_review_config(project)
    prompt = render_prompt(
        "week-master.md",
        project,
        config=config,
        extra_vars={"month": label, "year": label},
    ) + "\n\n" + json.dumps(bundle, ensure_ascii=False, indent=2)
    thread = create_yard_neon_thread(
        title=f"📝 {label} 周复盘主会话",
        prompt=prompt,
        cwd=project,
        config=config,
    )
    send_invitation(
        project,
        f"{label} 周复盘主会话已准备好：{thread.get('title', '')}",
        f"periodic-review-week-{label}",
    )
    _write_json(directory / "notified.json", {**thread, "context_uri": context_uri})
    _publish_local_artifact(project, f"{rel_prefix}/notified.json", directory / "notified.json")
    return {"status": "notified", "thread_id": thread["thread_id"], "uri": context_uri}


def _iter_activity_indices(project: Path, start: date, end: date) -> list[dict]:
    values: list[dict] = []
    for path in sorted((project / DAILY_ROOT).glob("**/activity_index.json")):
        value = _read_json(path)
        if not isinstance(value, dict):
            continue
        try:
            target = date.fromisoformat(str(value.get("date")))
        except (TypeError, ValueError):
            continue
        if start <= target <= end:
            values.append(value)
    return values


def _work_day_index(value: dict) -> dict:
    work = value.get("work") if isinstance(value.get("work"), dict) else {}
    result = {
        "date": value.get("date"),
        "window": value.get("window"),
        "work": work,
        "mneme_validation": value.get("mneme_validation", {}),
        "snapshot_uri": value.get("snapshot_uri"),
        "coverage_failures": value.get("coverage_failures", []),
    }
    if _contains_personal(result):
        raise ValueError("personal scope leak blocked")
    return result


def _work_day_indices(values: list[dict]) -> list[dict]:
    """Strip the personal bucket while rejecting an explicitly leaked row."""
    result = []
    for value in values:
        personal = value.get("personal") if isinstance(value, dict) else None
        if isinstance(personal, dict) and personal.get("scope") == "personal":
            raise ValueError("personal scope leak blocked")
        result.append(_work_day_index(value))
    return result


def _personal_summary_meta(value: dict) -> dict:
    personal = value.get("personal") if isinstance(value.get("personal"), dict) else {}
    summary = personal.get("feishu_chats_summary_meta", {})
    return summary if isinstance(summary, dict) else {}


def _project_stats(day_indices: list[dict]) -> dict:
    stats: dict[str, dict[str, int]] = {}
    for value in day_indices:
        work = value.get("work") if isinstance(value.get("work"), dict) else {}
        projects = work.get("projects") if isinstance(work.get("projects"), dict) else {}
        for name, payload in projects.items():
            if not isinstance(payload, dict):
                continue
            entry = stats.setdefault(str(name), {"conversations": 0, "git_prs": 0, "days": 0})
            entry["conversations"] += len(payload.get("conversations", [])) if isinstance(payload.get("conversations"), list) else 0
            entry["git_prs"] += len(payload.get("git_prs", [])) if isinstance(payload.get("git_prs"), list) else 0
            entry["days"] += 1
    return stats


def _meeting_stats(slices: list[dict]) -> dict[str, int]:
    return {
        "count": len(slices),
        "decisions": sum(len(item.get("decisions", [])) for item in slices if isinstance(item.get("decisions"), list)),
        "commitments": sum(
            len(item.get("owner_commitments", item.get("sha" + "okun_commitments", [])))
            for item in slices
            if isinstance(item.get("owner_commitments", item.get("sha" + "okun_commitments", [])), list)
        ),
    }


def _iter_year_weekly_files(root: Path) -> list[tuple[str, Path]]:
    by_label: dict[str, Path] = {}
    for path in sorted(root.glob("*-W*.md")):
        if path.name == "index.md":
            continue
        label = path.stem
        if re.fullmatch(r"\d{4}-W\d{2}", label):
            by_label[label] = path
    for path in sorted(root.glob("*/review.md")):
        label = path.parent.name
        if re.fullmatch(r"\d{4}-W\d{2}", label):
            by_label[label] = path
    return sorted(by_label.items())


def _weekly_review_paths(project: Path, start: date, end: date) -> list[Path]:
    result: list[Path] = []
    years = sorted({start.year, end.year})
    for yr in years:
        root = project / "memory/episodic/weeks" / f"{yr:04d}"
        for label, path in _iter_year_weekly_files(root):
            match = re.fullmatch(r"(\d{4})-W(\d{2})", label)
            if not match:
                continue
            try:
                monday = date.fromisocalendar(int(match[1]), int(match[2]), 1)
            except ValueError:
                continue
            sunday = monday + timedelta(days=6)
            if monday <= end and sunday >= start and path not in result:
                result.append(path)
    return sorted(result)


def _period_baseline_pointer(project: Path, label: str) -> str | None:
    configured = str(load_review_config(project).get("review", {}).get("baseline_path") or "")
    if not configured:
        return None
    baseline = Path(configured).expanduser()
    if not baseline.is_absolute():
        baseline = project / baseline
    return str(baseline)


def _context_entries(paths: list[Path]) -> list[dict]:
    entries = []
    for path in paths:
        value = _read_json(path, {})
        entries.append(
            {
                "path": str(path),
                "context_uri": value.get("context_uri") if isinstance(value, dict) else None,
                "month": path.parent.name if path.parent.name else None,
            }
        )
    return entries


def _file_entries(paths: list[Path]) -> list[dict]:
    entries = []
    for path in paths:
        try:
            content = path.read_text(encoding="utf-8")
        except OSError:
            content = ""
        entries.append({"path": str(path), "content": content})
    return entries


def run_bundle_month(
    project: Path,
    *,
    month: str | None = None,
    allow_partial: bool = False,
    now: datetime | str | None = None,
) -> dict:
    current = _normalise_dt(now)
    label, closed = _resolve_month(month, current, allow_partial=allow_partial)
    first, last = _month_bounds(label)
    indices = _iter_activity_indices(project, first, last)
    work_indices = _work_day_indices(indices)
    personal = [_personal_summary_meta(value) for value in indices]
    start = datetime.combine(first, time.min, TIMEZONE)
    end = datetime.combine(last + timedelta(days=1), time.min, TIMEZONE)
    window_end = datetime.combine(last, time(23, 59, 59), TIMEZONE)
    mneme_health = build_monthly_mneme_health(
        project,
        month=label,
        start=start,
        end=window_end,
    )
    if _contains_personal(mneme_health):
        raise ValueError("personal scope leak blocked")
    slices = _collect_slices(project, start, end)
    weekly_paths = _weekly_review_paths(project, first, last)
    baseline = _period_baseline_pointer(project, label)
    bundle = {
        "schema_version": 1,
        "kind": "monthly-review",
        "month": label,
        "closed": closed,
        "window": {"start": start.isoformat(), "end": end.isoformat()},
        "work": {
            "day_indices": work_indices,
            "project_stats": _project_stats(indices),
            "calendar_events": _work_calendar(indices),
        },
        "day_indices": work_indices,
        "activity_indices": work_indices,
        "personal_summary_meta": personal,
        "meeting_slices": slices,
        "meeting_review": slices,
        "meeting_stats": _meeting_stats(slices),
        "weekly_reviews": [str(path) for path in weekly_paths],
        "weeks": [str(path) for path in weekly_paths],
        "baseline_or_context": baseline,
        "mneme_validation": [value.get("mneme_validation", {}) for value in indices],
        "mneme_health": mneme_health,
    }
    if _contains_personal(bundle["work"]) or _contains_personal(bundle["day_indices"]):
        raise ValueError("personal scope leak blocked")
    uri, local = _write_context_artifact(project, month_key(label), bundle)
    return {
        "status": "bundled",
        "month": label,
        "uri": uri,
        "local_path": str(local),
    }


def run_bundle_year(
    project: Path,
    *,
    year: str | None = None,
    allow_partial: bool = False,
    now: datetime | str | None = None,
) -> dict:
    current = _normalise_dt(now)
    label, closed = _resolve_year(year, current, allow_partial=allow_partial)
    first, last = _year_bounds(label)
    indices = _iter_activity_indices(project, first, last)
    work_indices = _work_day_indices(indices)
    personal = [_personal_summary_meta(value) for value in indices]
    start = datetime.combine(first, time.min, TIMEZONE)
    end = datetime.combine(last + timedelta(days=1), time.min, TIMEZONE)
    window_end = datetime.combine(last, time(23, 59, 59), TIMEZONE)
    mneme_health = build_yearly_mneme_health(
        project,
        year=label,
        start=start,
        end=window_end,
    )
    if _contains_personal(mneme_health):
        raise ValueError("personal scope leak blocked")
    slices = _collect_slices(project, start, end)
    monthly_paths = sorted((project / MONTHLY_ROOT / label).glob("*/context.json"))
    monthly_review_paths = [
        p
        for p in sorted((project / "memory/episodic/months" / label).glob("*.md"))
        if p.name != "index.md"
    ]
    weekly_paths = [
        path
        for _, path in _iter_year_weekly_files(project / "memory/episodic/weeks" / label)
    ]
    baseline = _period_baseline_pointer(project, label)
    bundle = {
        "schema_version": 1,
        "kind": "yearly-review",
        "year": label,
        "closed": closed,
        "window": {"start": start.isoformat(), "end": end.isoformat()},
        "months": _context_entries(monthly_paths) + _file_entries(monthly_review_paths),
        "weeks": [str(path) for path in weekly_paths],
        "monthly_reviews": _file_entries(monthly_review_paths),
        "weekly_reviews": _file_entries(weekly_paths),
        "baseline_or_context": baseline,
        "work": {
            "day_indices": work_indices,
            "project_stats": _project_stats(indices),
            "calendar_events": _work_calendar(indices),
        },
        "day_indices": work_indices,
        "activity_indices": work_indices,
        "personal_summary_meta": personal,
        "meeting_slices": slices,
        "meeting_review": slices,
        "meeting_stats": _meeting_stats(slices),
        "activity_index": [value.get("date") for value in indices],
        "mneme_validation": [value.get("mneme_validation", {}) for value in indices],
        "mneme_health": mneme_health,
    }
    if _contains_personal(bundle["work"]) or _contains_personal(bundle["day_indices"]):
        raise ValueError("personal scope leak blocked")
    uri, local = _write_context_artifact(project, year_key(label), bundle)
    return {
        "status": "bundled",
        "year": label,
        "uri": uri,
        "local_path": str(local),
    }


def _note_resources(frontmatter: dict) -> set[str]:
    sources = frontmatter.get("sources")
    if isinstance(sources, dict):
        sources = [sources]
    if not isinstance(sources, list):
        return set()
    resources: set[str] = set()
    for item in sources:
        if isinstance(item, str):
            resources.add(item)
        elif isinstance(item, dict):
            for key in ("resource", "uri", "path", "context_uri", "conversation"):
                value = item.get(key)
                if isinstance(value, str) and value.strip():
                    resources.add(value.strip())
    return resources


def _read_note(document: Path, kind: str) -> tuple[dict, str]:
    data = document.read_text(encoding="utf-8")
    match = re.fullmatch(r"---[ \t]*\n(.*?)\n---[ \t]*\n?(.*)", data, re.DOTALL)
    if not match:
        raise ValueError(f"{kind} Note must have YAML frontmatter")
    frontmatter = yaml.safe_load(match[1])
    if not isinstance(frontmatter, dict):
        raise ValueError(f"{kind} Note frontmatter must be a mapping")
    return frontmatter, match[2]


def _context_for_period(project: Path, key: str, kind: str) -> tuple[dict, Path, set[str]]:
    path = project / key
    context = _read_json(path)
    if not isinstance(context, dict):
        raise ValueError(f"{kind} review context is unavailable")
    candidates = {str(path)}
    for key_name in ("context_uri", "uri", "local_path"):
        value = context.get(key_name)
        if isinstance(value, str) and value.strip():
            candidates.add(value.strip())
    return context, path, candidates


def _context_resources_match(resources: set[str], candidates: set[str]) -> bool:
    for resource in resources:
        for candidate in candidates:
            if resource == candidate:
                return True
            if resource.split("?", 1)[0] == candidate.split("?", 1)[0]:
                return True
    return False


def _validate_long_horizon_note(
    project: Path,
    *,
    label: str,
    document: Path,
    conversation: str,
    closed: bool,
    kind: str,
) -> bytes:
    if not closed or not conversation.startswith("conversation://") or not conversation.removeprefix("conversation://").strip():
        raise ValueError("explicit user closure and its conversation:// source are required")
    if kind == "monthly":
        _, end = _month_bounds(label)
        context_key = month_key(label)
        title_token = label
        target_label = "monthly"
    else:
        _, end = _year_bounds(label)
        context_key = year_key(label)
        title_token = label
        target_label = "yearly"
    context, path, context_candidates = _context_for_period(project, context_key, target_label)
    if context.get("closed") is not True:
        raise ValueError(f"the selected {target_label.removesuffix('ly')} has not closed")
    frontmatter, body = _read_note(document, target_label)
    resources = _note_resources(frontmatter)
    title = frontmatter.get("title")
    if (
        frontmatter.get("type") != "Note"
        or frontmatter.get("status") != "stable"
        or not isinstance(title, str)
        or title_token not in title
        or not body.strip()
        or conversation not in resources
        or not _context_resources_match(resources, context_candidates)
    ):
        raise ValueError(
            f"stable {target_label} Note must include the selected period, context and closing conversation"
        )
    return document.read_bytes()


def validated_month(project: Path, month: str, document: Path, *, conversation: str, closed: bool) -> bytes:
    year, month_number = _parse_month(month)
    return _validate_long_horizon_note(
        project,
        label=f"{year:04d}-{month_number:02d}",
        document=document,
        conversation=conversation,
        closed=closed,
        kind="monthly",
    )


def plan_mneme_month(
    project: Path,
    month: str,
    document: Path,
    *,
    conversation: str,
    closed: bool,
) -> dict:
    label = str(month)
    data = validated_month(project, label, document, conversation=conversation, closed=closed)
    year, _ = _parse_month(label)
    return {
        "path": f"/episodic/months/{year:04d}/{label}.md",
        "content": data.decode("utf-8"),
        "expected": None,
    }


def publish_month(
    project: Path,
    month: str,
    document: Path,
    *,
    conversation: str,
    closed: bool,
) -> Path:
    if (project / "memory/index.md").exists():
        raise ValueError("Use plan-mneme-month and mneme_save_pages in this workspace")
    label = str(month)
    data = validated_month(project, label, document, conversation=conversation, closed=closed)
    target = month_page(project, label)
    if target.exists():
        raise FileExistsError(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=target.parent, prefix=".review-") as temporary:
        temporary.write(data)
        temporary.flush()
        os.link(temporary.name, target)
    return target


def validated_year(project: Path, year: str, document: Path, *, conversation: str, closed: bool) -> bytes:
    label = str(year)
    _year_bounds(label)
    return _validate_long_horizon_note(
        project,
        label=label,
        document=document,
        conversation=conversation,
        closed=closed,
        kind="yearly",
    )


def plan_mneme_year(
    project: Path,
    year: str,
    document: Path,
    *,
    conversation: str,
    closed: bool,
) -> dict:
    label = str(year)
    data = validated_year(project, label, document, conversation=conversation, closed=closed)
    _year_bounds(label)
    return {
        "path": f"/episodic/years/{label}.md",
        "content": data.decode("utf-8"),
        "expected": None,
    }


def publish_year(
    project: Path,
    year: str,
    document: Path,
    *,
    conversation: str,
    closed: bool,
) -> Path:
    if (project / "memory/index.md").exists():
        raise ValueError("Use plan-mneme-year and mneme_save_pages in this workspace")
    label = str(year)
    data = validated_year(project, label, document, conversation=conversation, closed=closed)
    target = year_page(project, label)
    if target.exists():
        raise FileExistsError(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=target.parent, prefix=".review-") as temporary:
        temporary.write(data)
        temporary.flush()
        os.link(temporary.name, target)
    return target


# Python callers can use the same noun-based names as the CLI commands.
bundle_prep = run_bundle_prep
bundle_week = run_bundle_week
bundle_month = run_bundle_month
bundle_year = run_bundle_year


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    archive = commands.add_parser("archive-day")
    archive.add_argument("--date", type=date.fromisoformat)
    harvest = commands.add_parser("harvest-meetings")
    harvest.add_argument("--now")
    harvest.add_argument("--lookback-hours", type=int, default=72)
    prep = commands.add_parser("prep-meeting")
    prep.add_argument("--now")
    for option in ("event-title", "event-start", "event-end", "event-url", "organizer"):
        prep.add_argument(f"--{option}")
    bundle_prep = commands.add_parser("bundle-prep")
    bundle_prep.add_argument("--now")
    for option in ("event-title", "event-start", "event-end", "event-url", "organizer"):
        bundle_prep.add_argument(f"--{option}")
    week_prep = commands.add_parser("prep-week")
    week_prep.add_argument("--cutoff")
    bundle_week = commands.add_parser("bundle-week")
    bundle_week.add_argument("--cutoff")
    bundle_month = commands.add_parser("bundle-month")
    bundle_month.add_argument("--month")
    bundle_month.add_argument("--allow-partial", action="store_true")
    bundle_year = commands.add_parser("bundle-year")
    bundle_year.add_argument("--year")
    bundle_year.add_argument("--allow-partial", action="store_true")
    # Legacy report-day remains callable for existing operators; new timers use archive-day.
    report = commands.add_parser("report-day")
    report.add_argument("--date", type=date.fromisoformat)
    for name in (
        "report-week",
        "show-week",
        "publish-week",
        "plan-mneme-week",
        "plan-mneme-month",
        "publish-month",
        "plan-mneme-year",
        "publish-year",
    ):
        command = commands.add_parser(name)
        if name in ("publish-week", "plan-mneme-week"):
            command.add_argument("--week", required=True)
            command.add_argument("--document", required=True, type=Path)
            command.add_argument("--conversation", required=True)
            command.add_argument("--closed-by-user", action="store_true")
        elif name in ("plan-mneme-month", "publish-month"):
            command.add_argument("--month", required=True)
            command.add_argument("--document", required=True, type=Path)
            command.add_argument("--conversation", required=True)
            command.add_argument("--closed-by-user", action="store_true")
        elif name in ("plan-mneme-year", "publish-year"):
            command.add_argument("--year", required=True)
            command.add_argument("--document", required=True, type=Path)
            command.add_argument("--conversation", required=True)
            command.add_argument("--closed-by-user", action="store_true")
        else:
            command.add_argument("--week", required=False)
    args = parser.parse_args()
    project = Path.cwd().resolve()
    current = now_local()
    try:
        if args.command == "archive-day":
            latest = latest_completed_day(current)
            if args.date and args.date > latest:
                raise ValueError("the selected day has not closed")
            result = run_archive_day(project, args.date or latest)
        elif args.command == "harvest-meetings":
            result = run_harvest_meetings(project, now=_normalise_dt(args.now) if args.now else current, lookback_hours=args.lookback_hours)
        elif args.command == "prep-meeting":
            result = run_prep_meeting(
                project,
                now=_normalise_dt(args.now) if args.now else current,
                event_title=args.event_title,
                event_start=args.event_start,
                event_end=args.event_end,
                event_url=args.event_url,
                organizer=args.organizer,
            )
        elif args.command == "bundle-prep":
            result = run_bundle_prep(
                project,
                now=_normalise_dt(args.now) if args.now else current,
                event_title=args.event_title,
                event_start=args.event_start,
                event_end=args.event_end,
                event_url=args.event_url,
                organizer=args.organizer,
            )
        elif args.command == "prep-week":
            result = run_prep_week(project, saturday_cutoff=_normalise_dt(args.cutoff) if args.cutoff else current)
        elif args.command == "bundle-week":
            result = run_bundle_week(project, cutoff=_normalise_dt(args.cutoff) if args.cutoff else current)
        elif args.command == "bundle-month":
            result = run_bundle_month(project, month=args.month, allow_partial=args.allow_partial, now=current)
        elif args.command == "bundle-year":
            result = run_bundle_year(project, year=args.year, allow_partial=args.allow_partial, now=current)
        elif args.command == "show-week":
            result = show_week(project, resolve_week(args.week, current))
        elif args.command == "plan-mneme-week":
            edit = plan_mneme_week(project, resolve_week(args.week, current), args.document, conversation=args.conversation, closed=args.closed_by_user)
            result = {"status": "proposed", "edits": [edit]}
        elif args.command == "publish-week":
            monday = resolve_week(args.week, current)
            result = {"status": "published", "document": str(publish_week(project, monday, args.document, conversation=args.conversation, closed=args.closed_by_user))}
        elif args.command == "plan-mneme-month":
            edit = plan_mneme_month(
                project,
                args.month,
                args.document,
                conversation=args.conversation,
                closed=args.closed_by_user,
            )
            result = {"status": "proposed", "edits": [edit]}
        elif args.command == "publish-month":
            result = {
                "status": "published",
                "document": str(
                    publish_month(
                        project,
                        args.month,
                        args.document,
                        conversation=args.conversation,
                        closed=args.closed_by_user,
                    )
                ),
            }
        elif args.command == "plan-mneme-year":
            edit = plan_mneme_year(
                project,
                args.year,
                args.document,
                conversation=args.conversation,
                closed=args.closed_by_user,
            )
            result = {"status": "proposed", "edits": [edit]}
        elif args.command == "publish-year":
            result = {
                "status": "published",
                "document": str(
                    publish_year(
                        project,
                        args.year,
                        args.document,
                        conversation=args.conversation,
                        closed=args.closed_by_user,
                    )
                ),
            }
        elif args.command == "report-day":
            latest = latest_completed_day(current)
            if args.date and args.date > latest:
                raise ValueError("the selected day has not closed")
            result = run_day(project, args.date or latest)
        else:
            result = run_week(project, resolve_week(args.week, current))
    except (OSError, ValueError, RuntimeError, ClientError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"{exc}\n")
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
