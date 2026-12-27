#!/usr/bin/env python3
"""Deterministic, read-only Mneme health sensors for periodic review bundles."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from hashlib import sha256
import os
import posixpath
from pathlib import Path
import re
from typing import Iterable
from urllib.parse import unquote
from zoneinfo import ZoneInfo

import yaml

from config_loader import load_review_config

TIMEZONE = ZoneInfo(os.environ.get("PERIODIC_REVIEW_TIMEZONE", "Asia/Shanghai"))
OVERSIZED_BODY_CHARS = 8000
DEFAULT_ROTATION_LIMIT = 8
DEFAULT_STALE_TMP_DAYS = 14
DEFAULT_DORMANT_DAYS = 90

_FRONTMATTER_RE = re.compile(
    r"\A---[ \t]*\n(.*?)\n---[ \t]*(?:\n|\Z)(.*)\Z",
    re.DOTALL,
)
_H1_RE = re.compile(r"(?m)^\s*#\s+(.+?)\s*$")
_HEADING_RE = re.compile(r"(?m)^\s*(#{1,3})\s+(.+?)\s*$")
_RECENT_SECTION_RE = re.compile(r"(?m)^##\s+(.+?)\s*$")
_DATED_EPISODIC_RE = re.compile(
    r"^/episodic/(\d{4})/(\d{2})/(\d{2})(?:/|\.md$)"
)
_WEEK_EPISODIC_RE = re.compile(
    r"^/episodic/weeks/(\d{4})/(\d{4})-W(\d{2})(?:/|\.md$)"
)
_MARKDOWN_LINK_RE = re.compile(r"\]\(\s*([^)]+?)\s*\)")
_DATE_ONLY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _configure_timezone(project: Path) -> None:
    """Apply the instance timezone before a sensor scan."""

    global TIMEZONE
    try:
        configured = load_review_config(project).get("review", {}).get("timezone")
        if configured:
            TIMEZONE = ZoneInfo(str(configured))
    except (KeyError, TypeError, ValueError):
        pass


@dataclass
class _Page:
    path: str
    file_path: Path
    frontmatter: dict
    body: str
    title: str
    status: str
    updated_dt: datetime | None
    verified_dt: datetime | None
    stale_dt: datetime | None
    body_chars: int
    description: str
    parse_warning: bool

    @property
    def updated_at(self) -> str | None:
        return _iso(self.updated_dt)

    @property
    def verified_at(self) -> str | None:
        return _iso(self.verified_dt)

    @property
    def stale_after(self) -> str | None:
        return _iso(self.stale_dt)


def _normalise_dt(value: datetime | date) -> datetime:
    if isinstance(value, datetime):
        parsed = value
    else:
        parsed = datetime.combine(value, time.min)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=TIMEZONE)
    return parsed.astimezone(TIMEZONE)


def _parse_dt(value: object) -> datetime | None:
    if isinstance(value, datetime):
        return _normalise_dt(value)
    if isinstance(value, date):
        return _normalise_dt(value)
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    try:
        if _DATE_ONLY_RE.fullmatch(text):
            return _normalise_dt(date.fromisoformat(text))
        return _normalise_dt(datetime.fromisoformat(text.replace("Z", "+00:00")))
    except (TypeError, ValueError, OverflowError):
        return None


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _split_frontmatter(text: str) -> tuple[dict, str, bool]:
    match = _FRONTMATTER_RE.match(text)
    if match is None:
        # A markdown page without a YAML header remains scannable, but is
        # surfaced as a parse warning so the review can decide whether to fix it.
        return {}, text, True
    try:
        loaded = yaml.safe_load(match.group(1))
    except yaml.YAMLError:
        return {}, match.group(2), True
    if not isinstance(loaded, dict):
        return {}, match.group(2), True
    return loaded, match.group(2), False


def _title(frontmatter: dict, body: str, path: str) -> str:
    value = frontmatter.get("title")
    if isinstance(value, str) and value.strip():
        return value.strip()
    match = _H1_RE.search(body)
    if match:
        return match.group(1).strip()
    return Path(path).stem


def _frontmatter_temporal(frontmatter: dict, key: str) -> datetime | None:
    value = frontmatter.get(key)
    if key == "generated":
        value = value.get("at") if isinstance(value, dict) else None
    return _parse_dt(value)


def _verified_temporal(frontmatter: dict) -> datetime | None:
    value = frontmatter.get("verified")
    return _parse_dt(value.get("at")) if isinstance(value, dict) else None


def _fallback_updated(path: str, file_path: Path) -> datetime | None:
    match = _DATED_EPISODIC_RE.match(path)
    if match:
        try:
            return datetime(
                int(match[1]), int(match[2]), int(match[3]), tzinfo=TIMEZONE
            )
        except ValueError:
            pass
    match = _WEEK_EPISODIC_RE.match(path)
    if match:
        try:
            sunday = date.fromisocalendar(int(match[2]), int(match[3]), 7)
        except ValueError:
            pass
        else:
            return datetime.combine(sunday, time(23, 59, 59), TIMEZONE)
    try:
        return datetime.fromtimestamp(file_path.stat().st_mtime, TIMEZONE)
    except (OSError, ValueError, OverflowError):
        return None


def _read_page(memory_root: Path, file_path: Path) -> _Page:
    path = "/" + file_path.relative_to(memory_root).as_posix()
    try:
        text = file_path.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        text = ""
        parse_warning = True
        frontmatter, body = {}, ""
    else:
        frontmatter, body, parse_warning = _split_frontmatter(text)

    updated_dt = _frontmatter_temporal(frontmatter, "generated")
    if updated_dt is None:
        updated_dt = _frontmatter_temporal(frontmatter, "updated_at")
    if updated_dt is None:
        updated_dt = _fallback_updated(path, file_path)

    stale_dt = _parse_dt(frontmatter.get("stale_after"))
    status = frontmatter.get("status")
    status = status.strip() if isinstance(status, str) and status.strip() else "stable"
    description = frontmatter.get("description")
    description = description.strip() if isinstance(description, str) else ""
    return _Page(
        path=path,
        file_path=file_path,
        frontmatter=frontmatter,
        body=body,
        title=_title(frontmatter, body, path),
        status=status,
        updated_dt=updated_dt,
        verified_dt=_verified_temporal(frontmatter),
        stale_dt=stale_dt,
        body_chars=len(body.strip()),
        description=description,
        parse_warning=parse_warning,
    )


def _scan(project: Path) -> tuple[dict[str, _Page], list[str]] | None:
    memory_root = project / "memory"
    if not memory_root.is_dir():
        return None
    pages: dict[str, _Page] = {}
    warnings: list[str] = []
    for file_path in sorted(memory_root.rglob("*.md")):
        page = _read_page(memory_root, file_path)
        pages[page.path] = page
        if page.parse_warning:
            warnings.append(page.path)
    return pages, sorted(warnings)


def _window(start: datetime, end: datetime) -> dict[str, str]:
    return {
        "start": _normalise_dt(start).isoformat(),
        "end": _normalise_dt(end).isoformat(),
    }


def _is_active(page: _Page) -> bool:
    return page.status != "deprecated"


def _parse_link_target(raw: str) -> str:
    target = raw.strip()
    if target.startswith("<") and ">" in target:
        target = target[1 : target.index(">")]
    else:
        target = target.split()[0] if target.split() else ""
    target = unquote(target)
    target = target.split("#", 1)[0].split("?", 1)[0]
    return target.strip()


def _path_candidates(source: str, target: str) -> list[str]:
    target = _parse_link_target(target)
    if not target or "://" in target:
        return []
    if target.startswith("/"):
        relative = posixpath.normpath(target.lstrip("/"))
    else:
        relative = posixpath.normpath(
            posixpath.join(posixpath.dirname(source.lstrip("/")), target)
        )
    if relative in {"", "."} or relative.startswith("../"):
        return []
    candidates = [relative]
    if relative.endswith("/"):
        candidates = [relative + "index.md"]
    elif not relative.endswith(".md"):
        candidates.extend((relative + ".md", relative + "/index.md"))
    return ["/" + candidate.lstrip("/") for candidate in candidates]


def _resolve_path(source: str, target: str, pages: dict[str, _Page]) -> str | None:
    candidates = _path_candidates(source, target)
    for candidate in candidates:
        if candidate in pages:
            return candidate
    return None


def _canonical_path(source: str, target: str) -> str | None:
    candidates = _path_candidates(source, target)
    for candidate in candidates:
        if candidate.endswith(".md"):
            return candidate
    return None


def _frontmatter_links(page: _Page) -> Iterable[str]:
    superseded_by = page.frontmatter.get("superseded_by")
    if isinstance(superseded_by, str):
        yield superseded_by
    elif isinstance(superseded_by, list):
        yield from (item for item in superseded_by if isinstance(item, str))

    sources = page.frontmatter.get("sources")
    if isinstance(sources, dict):
        sources = [sources]
    if not isinstance(sources, list):
        return
    for item in sources:
        if isinstance(item, dict):
            resource = item.get("resource")
            if isinstance(resource, str):
                yield resource


def _page_links(page: _Page, pages: dict[str, _Page]) -> list[str]:
    targets = {
        resolved
        for raw in (
            [match.group(1) for match in _MARKDOWN_LINK_RE.finditer(page.body)]
            + list(_frontmatter_links(page))
        )
        if (resolved := _resolve_path(page.path, raw, pages)) is not None
    }
    return sorted(targets)


def _active_link_graph(
    pages: dict[str, _Page],
) -> tuple[dict[str, list[str]], set[str]]:
    links: dict[str, list[str]] = {}
    incoming: set[str] = set()
    for page in pages.values():
        if not _is_active(page):
            continue
        targets = _page_links(page, pages)
        links[page.path] = targets
        incoming.update(
            target
            for target in targets
            if target != page.path and _is_active(pages[target])
        )
    return links, incoming


def _in_window(page: _Page, start: datetime, end: datetime) -> bool:
    return page.updated_dt is not None and start <= page.updated_dt <= end


def _without_index(page: _Page) -> bool:
    return page.file_path.name != "index.md"


def _expired_stale_pages(pages: dict[str, _Page], end: datetime) -> list[dict]:
    return [
        {
            "path": page.path,
            "title": page.title,
            "stale_after": page.stale_after,
        }
        for page in sorted(pages.values(), key=lambda item: item.path)
        if _is_active(page)
        and page.stale_dt is not None
        and page.stale_dt <= end
    ]


def _open_drafts(pages: dict[str, _Page]) -> list[dict]:
    return [
        {
            "path": page.path,
            "title": page.title,
            "updated_at": page.updated_at,
        }
        for page in sorted(pages.values(), key=lambda item: item.path)
        if page.status == "draft"
    ]


def _weekly_empty(start: datetime, end: datetime) -> dict:
    return {
        "available": False,
        "horizon": "weekly",
        "window": _window(start, end),
        "parse_warnings": [],
        "episodic_touched": [],
        "semantic_touched": [],
        "unconsolidated_episodic": [],
        "recent_sections": [],
        "expired_stale_pages": [],
        "open_drafts": [],
    }


def build_weekly_mneme_health(
    project: Path,
    *,
    start: datetime,
    end: datetime,
) -> dict:
    """Return deterministic weekly Mneme signals without changing any files."""
    _configure_timezone(project)
    start = _normalise_dt(start)
    end = _normalise_dt(end)
    scanned = _scan(project)
    if scanned is None:
        return _weekly_empty(start, end)
    pages, warnings = scanned
    links, _ = _active_link_graph(pages)
    episodic_touched = []
    semantic_touched = []
    for page in pages.values():
        if not _is_active(page) or not _without_index(page) or not _in_window(page, start, end):
            continue
        if page.path.startswith("/episodic/"):
            linked = sorted(
                target
                for target in links.get(page.path, [])
                if target.startswith("/semantic/")
                and _is_active(pages[target])
            )
            episodic_touched.append(
                {
                    "path": page.path,
                    "title": page.title,
                    "status": page.status,
                    "updated_at": page.updated_at,
                    "linked_semantic_paths": linked,
                }
            )
        elif page.path.startswith("/semantic/"):
            semantic_touched.append(
                {
                    "path": page.path,
                    "title": page.title,
                    "status": page.status,
                    "updated_at": page.updated_at,
                }
            )
    episodic_touched.sort(key=lambda item: item["path"])
    semantic_touched.sort(key=lambda item: item["path"])
    semantic_touched_paths = {item["path"] for item in semantic_touched}
    unconsolidated = [
        item["path"]
        for item in episodic_touched
        if not any(
            target != "/semantic/recent.md" and target in semantic_touched_paths
            for target in item["linked_semantic_paths"]
        )
    ]

    recent_sections: list[dict] = []
    recent = pages.get("/semantic/recent.md")
    if recent is not None:
        matches = list(_RECENT_SECTION_RE.finditer(recent.body))
        for index, match in enumerate(matches):
            next_match = next(
                (
                    heading
                    for heading in (
                        re.search(r"(?m)^#\s+.+?$", recent.body[match.end() :]),
                        _RECENT_SECTION_RE.search(recent.body, match.end()),
                    )
                    if heading is not None
                ),
                None,
            )
            boundary = match.end() + next_match.start() if next_match else len(recent.body)
            section_body = recent.body[match.end() : boundary]
            section_links = sorted(
                target
                for target in _page_links_for_text(
                    section_body, recent.path, pages
                )
            )
            updates = [
                pages[target].updated_dt
                for target in section_links
                if target in pages and pages[target].updated_dt is not None
            ]
            latest = max(updates).isoformat() if updates else None
            recent_sections.append(
                {
                    "heading": match.group(1).strip(),
                    "char_count": len(section_body.strip()),
                    "linked_paths": section_links,
                    "latest_linked_update": latest,
                }
            )

    return {
        "available": True,
        "horizon": "weekly",
        "window": _window(start, end),
        "parse_warnings": warnings,
        "episodic_touched": episodic_touched,
        "semantic_touched": semantic_touched,
        "unconsolidated_episodic": sorted(unconsolidated),
        "recent_sections": recent_sections,
        "expired_stale_pages": _expired_stale_pages(pages, end),
        "open_drafts": _open_drafts(pages),
    }


def _page_links_for_text(
    text: str,
    source: str,
    pages: dict[str, _Page],
) -> list[str]:
    return sorted(
        {
            resolved or _canonical_path(source, match.group(1))
            for match in _MARKDOWN_LINK_RE.finditer(text)
            if (
                (resolved := _resolve_path(source, match.group(1), pages))
                is not None
                or _canonical_path(source, match.group(1)) is not None
            )
        }
    )


def _oversized_semantic_pages(pages: dict[str, _Page]) -> list[dict]:
    values = [
        {
            "path": page.path,
            "title": page.title,
            "body_chars": page.body_chars,
            "updated_at": page.updated_at,
        }
        for page in pages.values()
        if page.path.startswith("/semantic/")
        and _is_active(page)
        and page.body_chars > OVERSIZED_BODY_CHARS
    ]
    return sorted(values, key=lambda item: (-item["body_chars"], item["path"]))


def _orphan_semantic_pages(
    pages: dict[str, _Page],
    incoming: set[str],
) -> list[dict]:
    values = [
        {
            "path": page.path,
            "title": page.title,
            "body_chars": page.body_chars,
            "updated_at": page.updated_at,
        }
        for page in pages.values()
        if page.path.startswith("/semantic/")
        and _is_active(page)
        and _without_index(page)
        and page.path != "/semantic/recent.md"
        and page.path not in incoming
    ]
    return sorted(values, key=lambda item: item["path"])


def _headings(body: str) -> list[str]:
    return [match.group(2).strip() for match in _HEADING_RE.finditer(body)][:12]


def _rotation_sample(
    pages: dict[str, _Page],
    *,
    month: str,
    limit: int,
) -> list[dict]:
    candidates = [
        page
        for page in pages.values()
        if page.path.startswith("/semantic/")
        and _is_active(page)
        and _without_index(page)
        and page.path != "/semantic/recent.md"
        and not page.path.startswith("/semantic/entities/life/")
    ]

    def key(page: _Page) -> tuple[int, datetime, str]:
        return (
            0 if page.verified_dt is None else 1,
            page.verified_dt or datetime.min.replace(tzinfo=TIMEZONE),
            sha256(f"{month}:{page.path}".encode("utf-8")).hexdigest(),
        )

    candidates.sort(key=key)
    return [
        {
            "path": page.path,
            "title": page.title,
            "description": page.description[:240],
            "updated_at": page.updated_at,
            "verified_at": page.verified_at,
            "body_chars": page.body_chars,
            "headings": _headings(page.body),
        }
        for page in candidates[: max(0, limit)]
    ]


def _stale_tmp_entries(
    project: Path,
    *,
    end: datetime,
    stale_tmp_days: int,
) -> list[dict]:
    root = project / "tmp"
    if not root.is_dir():
        return []
    threshold = end - timedelta(days=stale_tmp_days)
    values: list[dict] = []
    try:
        children = sorted(root.iterdir(), key=lambda item: item.name)
    except OSError:
        return []
    for child in children:
        if child.name == "plans" or child.name.startswith("."):
            continue
        try:
            stat = child.stat()
        except OSError:
            continue
        updated = datetime.fromtimestamp(stat.st_mtime, TIMEZONE)
        if updated >= threshold:
            continue
        age_days = max(0, int((end - updated).total_seconds() // 86400))
        values.append(
            {
                "rel_path": (Path("tmp") / child.name).as_posix(),
                "age_days": age_days,
                "is_dir": child.is_dir(),
            }
        )
    return values[:50]


def _monthly_empty(start: datetime, end: datetime, month: str) -> dict:
    return {
        "available": False,
        "horizon": "monthly",
        "month": month,
        "window": _window(start, end),
        "parse_warnings": [],
        "oversized_semantic_pages": [],
        "orphan_semantic_pages": [],
        "expired_stale_pages": [],
        "open_drafts": [],
        "rotation_sample": [],
        "stale_tmp_entries": [],
    }


def build_monthly_mneme_health(
    project: Path,
    *,
    month: str,
    start: datetime,
    end: datetime,
    rotation_limit: int = DEFAULT_ROTATION_LIMIT,
    stale_tmp_days: int = DEFAULT_STALE_TMP_DAYS,
) -> dict:
    """Return deterministic monthly Mneme signals without changing any files."""
    _configure_timezone(project)
    start = _normalise_dt(start)
    end = _normalise_dt(end)
    scanned = _scan(project)
    if scanned is None:
        return _monthly_empty(start, end, month)
    pages, warnings = scanned
    _, incoming = _active_link_graph(pages)
    return {
        "available": True,
        "horizon": "monthly",
        "month": month,
        "window": _window(start, end),
        "parse_warnings": warnings,
        "oversized_semantic_pages": _oversized_semantic_pages(pages),
        "orphan_semantic_pages": _orphan_semantic_pages(pages, incoming),
        "expired_stale_pages": _expired_stale_pages(pages, end),
        "open_drafts": _open_drafts(pages),
        "rotation_sample": _rotation_sample(
            pages, month=month, limit=rotation_limit
        ),
        "stale_tmp_entries": _stale_tmp_entries(
            project, end=end, stale_tmp_days=stale_tmp_days
        ),
    }


def _vault_counts(pages: dict[str, _Page]) -> dict[str, int]:
    episodic = [
        page
        for page in pages.values()
        if page.path.startswith("/episodic/") and _without_index(page)
    ]
    semantic = [
        page
        for page in pages.values()
        if page.path.startswith("/semantic/") and _without_index(page)
    ]
    archive = [
        page
        for page in pages.values()
        if page.path.startswith("/archive/") and _without_index(page)
    ]
    return {
        "episodic_active": sum(_is_active(page) for page in episodic),
        "semantic_active": sum(_is_active(page) for page in semantic),
        "semantic_deprecated": sum(not _is_active(page) for page in semantic),
        "archive": len(archive),
    }


def _dormant_projects(
    pages: dict[str, _Page],
    *,
    cutoff: datetime,
) -> list[dict]:
    values = [
        {
            "path": page.path,
            "title": page.title,
            "updated_at": page.updated_at,
            "body_chars": page.body_chars,
        }
        for page in pages.values()
        if page.path.startswith("/semantic/entities/projects/")
        and _is_active(page)
        and _without_index(page)
        and page.updated_dt is not None
        and page.updated_dt < cutoff
    ]
    return sorted(values, key=lambda item: (item["updated_at"] or "", item["path"]))


def _core_identity_and_methods(pages: dict[str, _Page]) -> list[dict]:
    exact = {
        "/semantic/entities/you.md",
        "/semantic/entities/self.md",
        "/semantic/entities/collaboration.md",
    }
    values = [
        {
            "path": page.path,
            "title": page.title,
            "updated_at": page.updated_at,
            "verified_at": page.verified_at,
            "body_chars": page.body_chars,
        }
        for page in pages.values()
        if _is_active(page)
        and _without_index(page)
        and (page.path in exact or page.path.startswith("/semantic/methods/"))
    ]
    return sorted(values, key=lambda item: item["path"])


def _yearly_empty(start: datetime, end: datetime, year: str) -> dict:
    return {
        "available": False,
        "horizon": "yearly",
        "year": year,
        "window": _window(start, end),
        "parse_warnings": [],
        "vault_counts": {
            "episodic_active": 0,
            "semantic_active": 0,
            "semantic_deprecated": 0,
            "archive": 0,
        },
        "dormant_projects": [],
        "core_identity_and_methods": [],
        "oversized_semantic_pages": [],
        "orphan_semantic_pages": [],
        "expired_stale_pages": [],
        "open_drafts": [],
    }


def build_yearly_mneme_health(
    project: Path,
    *,
    year: str,
    start: datetime,
    end: datetime,
    dormant_days: int = DEFAULT_DORMANT_DAYS,
) -> dict:
    """Return deterministic yearly Mneme signals without changing any files."""
    _configure_timezone(project)
    start = _normalise_dt(start)
    end = _normalise_dt(end)
    scanned = _scan(project)
    if scanned is None:
        return _yearly_empty(start, end, year)
    pages, warnings = scanned
    _, incoming = _active_link_graph(pages)
    return {
        "available": True,
        "horizon": "yearly",
        "year": year,
        "window": _window(start, end),
        "parse_warnings": warnings,
        "vault_counts": _vault_counts(pages),
        "dormant_projects": _dormant_projects(
            pages, cutoff=end - timedelta(days=dormant_days)
        ),
        "core_identity_and_methods": _core_identity_and_methods(pages),
        "oversized_semantic_pages": _oversized_semantic_pages(pages),
        "orphan_semantic_pages": _orphan_semantic_pages(pages, incoming),
        "expired_stale_pages": _expired_stale_pages(pages, end),
        "open_drafts": _open_drafts(pages),
    }
