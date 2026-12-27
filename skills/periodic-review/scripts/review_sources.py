"""Read registered work and personal sources for the periodic review pipeline."""
from __future__ import annotations

from datetime import date, datetime, timedelta
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
from typing import Iterable, Literal
from urllib.parse import quote, urlsplit
from zoneinfo import ZoneInfo

import yaml

from config_loader import load_review_config

SKILL = Path(__file__).resolve().parents[1]
FEISHU = SKILL / "sources/feishu"
ANTIGRAVITY = SKILL / "sources/antigravity"
REVIEW_TIMEZONE = ZoneInfo("Asia/Shanghai")


def _date_range(start: date, end: date) -> frozenset[str]:
    """Return every rest date in an inclusive local-date range."""
    return frozenset(
        (start + timedelta(days=offset)).isoformat()
        for offset in range((end - start).days + 1)
    )


# The set intentionally contains rest dates, including weekend days inside a
# holiday block, and excludes the separate make-up workdays.  Keeping the
# table explicit makes the recurring-meeting firewall deterministic and easy
# to audit when the State Council publishes a new annual schedule.
CN_STATUTORY_HOLIDAYS = frozenset().union(
    _date_range(date(2026, 1, 1), date(2026, 1, 3)),   # 元旦
    _date_range(date(2026, 2, 15), date(2026, 2, 23)), # 春节
    _date_range(date(2026, 4, 4), date(2026, 4, 6)),   # 清明
    _date_range(date(2026, 5, 1), date(2026, 5, 5)),   # 劳动节
    _date_range(date(2026, 6, 19), date(2026, 6, 21)), # 端午
    _date_range(date(2026, 9, 25), date(2026, 9, 27)), # 中秋
    _date_range(date(2026, 10, 1), date(2026, 10, 8)), # 国庆
    _date_range(date(2027, 1, 1), date(2027, 1, 3)),   # 元旦
    _date_range(date(2027, 2, 5), date(2027, 2, 13)),  # 春节
    _date_range(date(2027, 4, 3), date(2027, 4, 5)),   # 清明
    _date_range(date(2027, 5, 1), date(2027, 5, 5)),   # 劳动节
    _date_range(date(2027, 6, 9), date(2027, 6, 9)),   # 端午
    _date_range(date(2027, 9, 15), date(2027, 9, 15)), # 中秋
    _date_range(date(2027, 10, 1), date(2027, 10, 7)), # 国庆
)


def is_cn_statutory_holiday(target: date) -> bool:
    """Whether ``target`` is a configured 2026–2027 Chinese rest date."""
    if not isinstance(target, date):
        raise TypeError("target must be a date")
    return target.isoformat() in CN_STATUTORY_HOLIDAYS


def periodic_report_account(accounts_path: Path) -> dict:
    settings = yaml.safe_load(accounts_path.read_text(encoding="utf-8"))
    if not isinstance(settings, dict):
        raise ValueError("the Feishu account registry must be a mapping")
    defaults, accounts = settings.get("defaults"), settings.get("accounts")
    if not isinstance(defaults, dict) or not isinstance(accounts, dict):
        raise ValueError("the Feishu account registry needs defaults and accounts")
    account = accounts.get(defaults.get("periodic_report"))
    fields = ("lark_profile", "app_id", "open_id")
    if not isinstance(account, dict) or not all(isinstance(account.get(field), str) and account[field].strip() for field in fields):
        raise ValueError("defaults.periodic_report must select a fully defined account")
    if sum(isinstance(item, dict) and item.get("lark_profile") == account["lark_profile"] for item in accounts.values()) != 1:
        raise ValueError("the periodic report profile must be unique")
    return account


def verify_lark_identity(account: dict) -> None:
    result = subprocess.run(["lark-cli", "--profile", account["lark_profile"], "auth", "status", "--json", "--verify"], text=True, capture_output=True, timeout=60)
    if result.returncode:
        raise RuntimeError(f"Feishu identity check failed (exit {result.returncode})")
    status = json.loads(result.stdout)
    user = (status.get("identities") or {}).get("user") or {}
    refreshable = (user.get("status") == "needs_refresh" and status.get("verified") is True and user.get("verified") is True and user.get("available") is True)
    if ((status.get("appId"), user.get("openId")) != (account["app_id"], account["open_id"])
            or (user.get("status") != "ready" and not refreshable)):
        raise RuntimeError("Feishu identity does not match the registered periodic report account")


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def load_feishu_scope(scope_path: Path) -> dict:
    """Load the work/personal routing policy without executing any YAML content."""
    if not scope_path.is_file():
        return {"schema_version": 1, "auto_discover_unmuted": False, "personal": {"open_ids": [], "chat_ids": []}, "blacklist": {"chat_ids": [], "name_patterns": []}}
    value = yaml.safe_load(scope_path.read_text(encoding="utf-8")) or {}
    if not isinstance(value, dict):
        raise ValueError("Feishu scope configuration must be a mapping")
    value.setdefault("personal", {})
    value.setdefault("blacklist", {})
    value["personal"].setdefault("open_ids", value["personal"].get("personal_open_ids", []))
    value["personal"].setdefault("chat_ids", value["personal"].get("personal_chat_ids", []))
    value["blacklist"].setdefault("chat_ids", [])
    value["blacklist"].setdefault("name_patterns", [])
    return value


def _chat_value(chat: dict, *keys: str) -> str:
    for key in keys:
        value = chat.get(key)
        if value not in (None, ""):
            return str(value)
    return ""


def classify_chat_scope(chat: dict, scope_cfg: dict) -> Literal["work", "personal", "excluded"]:
    """Classify a chat before any material is placed in a downstream bundle."""
    if not isinstance(chat, dict):
        return "excluded"
    blacklist = scope_cfg.get("blacklist", {}) if isinstance(scope_cfg, dict) else {}
    blacklist_chat_ids = set(str(item) for item in blacklist.get("chat_ids", [])) | set(str(item) for item in (scope_cfg.get("blacklist_chat_ids", []) if isinstance(scope_cfg, dict) else []))
    blacklist_patterns = list(blacklist.get("name_patterns", [])) + list(scope_cfg.get("blacklist_name_patterns", []) if isinstance(scope_cfg, dict) else [])
    chat_id = _chat_value(chat, "chat_id", "id", "chatId")
    name = _chat_value(chat, "name", "chat_name", "title", "display_name")
    if chat_id and chat_id in blacklist_chat_ids:
        return "excluded"
    for pattern in blacklist_patterns:
        try:
            if re.search(str(pattern), name):
                return "excluded"
        except re.error:
            continue
    personal = scope_cfg.get("personal", {}) if isinstance(scope_cfg, dict) else {}
    personal_chat_ids = set(str(item) for item in personal.get("chat_ids", [])) | set(str(item) for item in (scope_cfg.get("personal_chat_ids", []) if isinstance(scope_cfg, dict) else []))
    personal_open_ids = set(str(item) for item in personal.get("open_ids", [])) | set(str(item) for item in (scope_cfg.get("personal_open_ids", []) if isinstance(scope_cfg, dict) else []))
    open_id = _chat_value(chat, "open_id", "p2p_target_id", "user_id", "owner_id", "peer_id")
    if chat_id in personal_chat_ids or open_id in personal_open_ids:
        return "personal"
    return "work"


def collect_feishu(config: Path, work: Path, start: datetime, end: datetime) -> list[str]:
    raw, drafts = work / "feishu-raw", work / "feishu"
    account = periodic_report_account(config / "身份/accounts.yaml")
    verify_lark_identity(account)
    command = [sys.executable, str(FEISHU / "export_raw.py"), "--profile", account["lark_profile"], "--timezone", "Asia/Shanghai"]
    for kind in ("groups", "contacts", "docs", "tasks", "calendar", "meetings", "minutes", "meeting_artifacts"):
        command.extend(("--include", kind))
    scope_path = config / "scope.yaml"
    if scope_path.is_file():
        command.extend(("--scope-config", str(scope_path)))
    command.extend(("--start", start.isoformat(), "--end", end.isoformat(), "--output-dir", str(raw), "--config-dir", str(config)))
    result = subprocess.run(command, text=True, capture_output=True, timeout=900)
    if result.returncode not in (0, 1) or not (raw / "_meta.json").is_file():
        raise RuntimeError(f"Feishu export failed (exit {result.returncode})")
    meta = read_json(raw / "_meta.json")
    if meta.get("current_user", {}).get("open_id") != account["open_id"]:
        raise RuntimeError("Feishu export identity does not match the registered account")
    failures = sorted(meta.get("failed_outputs", []))
    if result.returncode:
        derived = {"raw_doc_contents.json", "raw_doc_comments.json", "raw_doc_versions.json"}
        records = (read_json(path) for path in raw.glob("raw*.json") if path.name not in derived)
        if not failures or not any((r.get("ok") is True and not r.get("_error")) or r.get("tasks") or r.get("messages") for r in records):
            raise RuntimeError("Feishu export produced no usable responses")
    try:
        subprocess.run([sys.executable, str(FEISHU / "extract_drafts.py"), "--raw-dir", str(raw), "--output-dir", str(drafts), "--scope-config", str(scope_path)] if scope_path.is_file() else [sys.executable, str(FEISHU / "extract_drafts.py"), "--raw-dir", str(raw), "--output-dir", str(drafts)], text=True, capture_output=True, timeout=180, check=True)
    except (OSError, subprocess.SubprocessError):
        shutil.rmtree(drafts, ignore_errors=True)
        failures.append("飞书摘要输入生成失败")
    return failures


def _config_path(project: Path, value: str) -> Path:
    path = Path(value).expanduser()
    return path if path.is_absolute() else project / path


def _feishu_profile(project: Path) -> str:
    config = load_review_config(project)
    accounts_path = _config_path(
        project,
        str(config.get("feishu", {}).get("accounts_file") or "feishu/身份/accounts.yaml"),
    )
    if accounts_path.is_file():
        try:
            return str(periodic_report_account(accounts_path)["lark_profile"])
        except (OSError, ValueError, yaml.YAMLError, KeyError):
            pass
    return os.environ.get(
        "PERIODIC_REVIEW_FEISHU_PROFILE",
        str(config.get("feishu", {}).get("default_profile") or ""),
    )


def _ensure_feishu_raw(
    project: Path,
    work: Path,
    start: datetime,
    end: datetime,
    *,
    meeting_only: bool = False,
) -> Path:
    """Materialize the selected Feishu raw boundary when the caller has no cache yet."""
    raw = work / "feishu-raw"
    patterns = (
        ("raw_vc.json", "raw_minutes.json", "raw_meeting_artifacts.json")
        if meeting_only
        else ("raw_group_*.json", "raw_p2p_*.json", "raw_calendar.json")
    )
    has_cache = any(
        any(raw.glob(pattern)) if "*" in pattern else (raw / pattern).is_file()
        for pattern in patterns
    )
    if has_cache:
        return raw
    raw.mkdir(parents=True, exist_ok=True)
    command = [
        sys.executable,
        str(FEISHU / "export_raw.py"),
        "--profile",
        _feishu_profile(project),
        "--timezone",
        "Asia/Shanghai",
    ]
    includes = (
        ("meetings", "minutes", "meeting_artifacts")
        if meeting_only
        else ("groups", "contacts", "docs", "tasks", "calendar", "meetings", "minutes", "meeting_artifacts")
    )
    for kind in includes:
        command.extend(("--include", kind))
    scope_path = project / "feishu/scope.yaml"
    if scope_path.is_file():
        command.extend(("--scope-config", str(scope_path)))
    config_dir = project / "feishu"
    if config_dir.is_dir():
        command.extend(("--config-dir", str(config_dir)))
    command.extend(
        (
            "--start",
            start.isoformat(),
            "--end",
            end.isoformat(),
            "--output-dir",
            str(raw),
        )
    )
    try:
        subprocess.run(command, text=True, capture_output=True, timeout=900)
    except (OSError, subprocess.SubprocessError):
        pass
    return raw


def ephemeral_files(raw: Path) -> list[Path]:
    """Select actual message streams, comments and meeting artifacts."""
    if not (raw / "_meta.json").is_file():
        return []
    messages = [p for pattern in ("raw_group_*.json", "raw_p2p_*.json") for p in raw.glob(pattern) if read_json(p).get("messages")]
    selected = messages.copy()
    if messages:
        selected.extend(p for p in (raw / "images").rglob("*") if p.is_file() and not p.is_symlink())

    def has_entries(response: dict) -> bool:
        data = response.get("data")
        return response.get("ok") is not False and not response.get("_error") and isinstance(data, dict) and any(isinstance(v, list) and v for v in data.values())

    comments = raw / "raw_doc_comments.json"
    if comments.is_file() and any(has_entries(row.get("comments", {})) for row in read_json(comments).get("results", [])):
        selected.append(comments)
    for name in ("raw_minutes.json", "raw_meeting_artifacts.json"):
        path = raw / name
        if path.is_file() and (has_entries(read_json(path)) or read_json(path).get("artifacts")):
            selected.append(path)
    return sorted(p.relative_to(raw) for p in selected)


def source_config(target: date, project: Path | None = None) -> list[dict]:
    """Read the instance source registry, falling back to the bundled example."""

    candidates: list[Path] = []
    if project is not None:
        review_config = load_review_config(project)
        configured = str(review_config.get("sources", {}).get("projects_file") or "")
        if configured:
            candidates.append(_config_path(project, configured))
    candidates.extend(
        [
            SKILL / "sources/projects.json",
            SKILL / "sources/projects.example.json",
        ]
    )
    source_path = next((path for path in candidates if path.is_file()), None)
    if source_path is None:
        return []
    config = read_json(source_path)
    if not isinstance(config, dict):
        return []
    enabled_from = str(config.get("enabled_from", "1970-01-01"))
    try:
        active = config.get("rollout_status", "active") == "active" and target >= date.fromisoformat(enabled_from)
    except ValueError:
        active = False
    values = config.get("sources", [])
    return [item for item in values if isinstance(item, dict)] if active and isinstance(values, list) else []


def _enabled(value, default=True) -> bool:
    if isinstance(value, dict):
        return value.get("enabled", default) is True
    if value is None:
        return default
    return bool(value)


def _source_roots(source: dict) -> list[str]:
    roots = source.get("session_project_roots")
    if roots is None and source.get("project_root"):
        roots = [source["project_root"]]
    return [str(item) for item in roots or []]


def read_component(source: dict, start: datetime, end: datetime, reader_name: str, *, excluded: tuple[str, ...] = (), local: bool = False) -> dict:
    reader = SKILL / "sources" / reader_name
    args = ["--source-json", json.dumps(source, ensure_ascii=False), "--start", start.isoformat(), "--end", end.isoformat()]
    for thread in excluded:
        args.extend(["--exclude-thread", thread])
    if source.get("host") == "local" or local:
        command, stdin = [sys.executable, str(reader), *args], None
    else:
        command = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", source["host"], shlex.join(["python3", "-", *args])]
        stdin = reader.read_text(encoding="utf-8")
    try:
        result = subprocess.run(command, input=stdin, text=True, capture_output=True, timeout=120)
        if result.returncode not in (0, 1):
            raise RuntimeError(f"reader exit {result.returncode}")
        value = json.loads(result.stdout or "{}")
        if not isinstance(value, dict) or not isinstance(value.get("records"), list):
            raise ValueError("invalid reader output")
        failures = value.get("failures") or (["reader exit 1"] if result.returncode else [])
        return {"records": value["records"], "failures": failures, "context_gaps": value.get("context_gaps", [])}
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired, json.JSONDecodeError) as exc:
        return {"records": [], "context_gaps": [], "failures": [type(exc).__name__]}


def source_pointer(source: dict, record: dict) -> tuple[str, str] | None:
    kind = record.get("kind")
    if kind == "git_pull_request":
        url = (record.get("git") or {}).get("url") or ""
        try:
            parsed = urlsplit(url)
        except ValueError:
            return None
        if parsed.scheme in ("http", "https") and parsed.hostname and not parsed.username:
            return "PR", quote(parsed._replace(query="", fragment="").geturl(), safe=":/=%@+,-._~")
    elif kind == "git_commit":
        oid = (record.get("git") or {}).get("commit") or ""
        if re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", oid):
            repo_root = _source_roots(source)[0] if _source_roots(source) else ""
            repo = quote(repo_root, safe="/")
            location = f"git+ssh://{source['host']}" if source.get("host") != "local" else "git+file://"
            return f"Git {oid[:8]}", f"{location}{repo}#{oid}"
    elif kind == "message" and (record.get("role") == "user" or (record.get("role") == "assistant" and record.get("phase") == "final")):
        thread = record.get("thread_id") or ""
        if re.fullmatch(r"[\w-]+", thread):
            scheme = "antigravity" if record.get("source") == "antigravity" else "codex"
            return "Antigravity" if scheme == "antigravity" else "Codex", f"conversation://{scheme}/{thread}"
    return None


def _collect_project_activity(
    target: date,
    start: datetime,
    end: datetime,
    work: Path,
    *,
    project: Path | None = None,
) -> tuple[list[str], dict[str, dict]]:
    excluded_path = SKILL / "sources/codex/excluded-threads.json"
    if project is not None:
        config = load_review_config(project)
        configured = _config_path(
            project,
            str(config.get("sources", {}).get("excluded_threads_file") or "sources/codex/excluded-threads.json"),
        )
        if configured.is_file():
            excluded_path = configured
    excluded = set(read_json(excluded_path).get("thread_ids", [])) if excluded_path.is_file() else set()
    if thread := os.environ.get("CODEX_THREAD_ID"):
        excluded.add(thread)
    coverage, projects = [], {}
    for source in source_config(target, project):
        parts = []
        if _enabled(source.get("codex"), True):
            parts.append(("codex", read_component(source, start, end, "codex/codex_records.py", excluded=tuple(sorted(excluded)))))
        if _enabled(source.get("antigravity"), False):
            antigravity_source = dict(source, all_sources=source_config(target, project))
            parts.append(("antigravity", read_component(antigravity_source, start, end, "antigravity/antigravity_records.py", excluded=tuple(sorted(excluded)))))
        git_specs = []
        git_value = source.get("git")
        if isinstance(git_value, dict) and git_value.get("enabled") is True:
            git_specs.append(git_value)
        git_specs.extend(item for item in source.get("git_sources", []) if isinstance(item, dict))
        for git_spec in git_specs:
            git_source = dict(source, git=git_spec)
            prs = git_spec.get("collection_mode") == "pull_requests"
            parts.append(("git", read_component(git_source, start, end, "git/pr_records.py" if prs else "git/git_records.py", local=prs)))
        pointers = {"Codex": {}, "PR/Git": {}}
        conversations, git_prs = [], []
        with (work / f"{source['id']}.jsonl").open("w", encoding="utf-8") as stream:
            for kind_name, part in parts:
                for record in part["records"]:
                    if record.get("background"):
                        continue
                    if kind_name == "antigravity":
                        record = dict(record, source="antigravity")
                    pointer = source_pointer(source, record)
                    if not pointer:
                        continue
                    kind, uri = pointer
                    group = "Codex" if kind in {"Codex", "Antigravity"} else "PR/Git"
                    pointers[group][uri] = kind
                    text = str(record.get("text", ""))[:4500]
                    row = {name: record.get(name) for name in ("timestamp", "kind", "role", "parent_thread_id", "thread_id")}
                    row.update(pointer=uri, text=text, source_kind=kind_name)
                    stream.write(json.dumps(row, ensure_ascii=False) + "\n")
                    if group == "Codex":
                        conversations.append(row)
                    else:
                        git_prs.append(row)
        projects[source["id"]] = {"conversations": conversations, "git_prs": git_prs}
        failures = sum(len(part[1]["failures"]) for part in parts)
        gaps = sum(len(part[1]["context_gaps"]) for part in parts)
        coverage.append(f"{source['id']}：Codex {len(conversations)} 条，PR/Git {len(git_prs)} 条" + (f"；采集错误 {failures} 项" if failures else "") + (f"；上下文缺口 {gaps} 项" if gaps else ""))
    if not projects:
        coverage.append("Codex 与 PR/Git：此日期没有启用的项目来源配置")
    return coverage, projects


def collect_activity(project: Path, target: date, work: Path, start: datetime, end: datetime) -> list[str]:
    coverage = []
    config = load_review_config(project)
    feishu = config.get("feishu", {})
    accounts_path = _config_path(
        project,
        str(feishu.get("accounts_file") or "feishu/身份/accounts.yaml"),
    )
    if feishu.get("enabled") is False:
        coverage.append("飞书：未启用，已跳过")
    elif not accounts_path.is_file():
        coverage.append("飞书：未配置账号，已跳过")
    else:
        try:
            feishu_root = accounts_path.parent.parent if accounts_path.parent.name == "身份" else accounts_path.parent
            failures = collect_feishu(feishu_root, work, start, end)
            coverage.append("飞书：" + ("部分来源未取得（" + "、".join(failures) + "）" if failures else "已读取"))
        except (RuntimeError, KeyError, ValueError, OSError, yaml.YAMLError, subprocess.SubprocessError) as exc:
            for path in (work / "feishu-raw", work / "feishu"):
                if path.exists():
                    shutil.rmtree(path)
            coverage.append(f"飞书：采集失败（{type(exc).__name__}），勿视为没有活动")
    source_coverage, _ = _collect_project_activity(target, start, end, work, project=project)
    return coverage + source_coverage


def _raw_root(work: Path) -> Path:
    return work / "feishu-raw" if (work / "feishu-raw").is_dir() else work


def _message_count(path: Path) -> int:
    try:
        value = read_json(path)
    except (OSError, ValueError):
        return 0
    messages = value.get("messages") if isinstance(value, dict) else None
    return len(messages) if isinstance(messages, list) else 0


def collect_v3_day(project: Path, target: date, work: Path, start: datetime, end: datetime) -> dict:
    """Collect one deterministic day index and place ephemeral material in work/personal buckets."""
    work.mkdir(parents=True, exist_ok=True)
    config = load_review_config(project)
    feishu_enabled = bool(config.get("feishu", {}).get("enabled"))
    coverage = collect_activity(project, target, work, start, end) if feishu_enabled else ["飞书：未启用，已跳过"]
    scope_path = _config_path(
        project,
        str(config.get("feishu", {}).get("scope_file") or "feishu/scope.yaml"),
    )
    scope_cfg = load_feishu_scope(scope_path)
    if feishu_enabled or (work / "feishu-raw").is_dir() or (project / "feishu-raw").is_dir():
        _ensure_feishu_raw(project, work, start, end)
    raw = _raw_root(work)
    staging = work / "snapshot-staging"
    work_stage, personal_stage = staging / "work", staging / "personal"
    work_stage.mkdir(parents=True, exist_ok=True)
    personal_stage.mkdir(parents=True, exist_ok=True)
    chat_rows, personal_count = [], 0
    for path in sorted(raw.glob("raw_group_*.json")) + sorted(raw.glob("raw_p2p_*.json")):
        try:
            payload = read_json(path)
        except (OSError, ValueError):
            continue
        metadata = payload.get("chat") if isinstance(payload, dict) and isinstance(payload.get("chat"), dict) else {}
        metadata = {**metadata, "name": metadata.get("name") or re.sub(r"^raw_(?:group|p2p)_|\.json$", "", path.name), "chat_id": metadata.get("chat_id") or payload.get("chat_id")}
        scope = payload.get("scope") if isinstance(payload, dict) and payload.get("scope") in {"work", "personal", "excluded"} else classify_chat_scope(metadata, scope_cfg)
        if scope == "excluded":
            continue
        destination = personal_stage if scope == "personal" else work_stage
        shutil.copy2(path, destination / path.name)
        count = _message_count(path)
        if scope == "personal":
            personal_count += count
        row = {
            "name": metadata.get("name", ""),
            "chat_id": metadata.get("chat_id", ""),
            "scope": scope,
            "messages": count,
            "uri": str((destination / path.name).relative_to(work)),
        }
        if scope == "work":
            messages = payload.get("messages", []) if isinstance(payload, dict) else []
            row["message_previews"] = [
                str(item.get("content", item.get("text", "")))
                for item in messages
                if isinstance(item, dict) and item.get("content", item.get("text", ""))
            ]
        chat_rows.append(row)
    docs = []
    try:
        docs = read_json(raw / "raw_doc_contents.json").get("results", [])
    except (OSError, ValueError):
        pass
    calendar = []
    try:
        calendar = read_json(raw / "raw_calendar.json")
    except (OSError, ValueError):
        calendar = {}
    meetings = discover_meeting_units(project, work, start, end)
    projects = {}
    for source_file in sorted(work.glob("*.jsonl")):
        rows = []
        try:
            rows = [json.loads(line) for line in source_file.read_text(encoding="utf-8").splitlines() if line.strip()]
        except (OSError, ValueError, json.JSONDecodeError):
            rows = []
        projects[source_file.stem] = {"conversations": [row for row in rows if row.get("source_kind") in {"codex", "antigravity"}], "git_prs": [row for row in rows if row.get("source_kind") == "git"]}
    index = {
        "schema_version": 2,
        "date": target.isoformat(),
        "window": {"start": start.isoformat(), "end": end.isoformat()},
        "work": {"feishu_chats": [row for row in chat_rows if row["scope"] == "work"], "feishu_docs": docs, "feishu_calendar": calendar, "meetings_detected": meetings, "projects": projects},
        "personal": {
            "feishu_chats_summary_meta": {
                "count": personal_count,
                "chats": [
                    {
                        "chat_id": row.get("chat_id", ""),
                        "name": row.get("name", ""),
                        "scope": "personal",
                    }
                    for row in chat_rows
                    if row["scope"] == "personal"
                ],
            }
        },
        "mneme_validation": {"valid": True, "documents": 0, "errors": [], "warnings": []},
        "snapshot_uri": None,
        "coverage_failures": [line for line in coverage if "失败" in line or "错误" in line or "未取得" in line],
    }
    return index


def _items(value: object, keys: Iterable[str] = ("meetings", "minutes", "vc", "items", "records", "results", "artifacts")) -> list[dict]:
    if isinstance(value, list):
        return [item for item in value if isinstance(item, dict)]
    if not isinstance(value, dict):
        return []
    for key in keys:
        candidate = value.get(key)
        if isinstance(candidate, list):
            return [item for item in candidate if isinstance(item, dict)]
    data = value.get("data")
    if data is not value:
        return _items(data, keys)
    return []


def _parse_time(value: object) -> datetime | None:
    if value in (None, ""):
        return None
    try:
        if isinstance(value, (int, float)) or str(value).isdigit():
            number = float(value)
            if number > 10**14:
                number /= 1_000_000
            elif number > 10**11:
                number /= 1000
            return datetime.fromtimestamp(number, tz=REVIEW_TIMEZONE)
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed.astimezone() if parsed.tzinfo else parsed.replace(tzinfo=REVIEW_TIMEZONE)
    except (TypeError, ValueError, OverflowError):
        return None


def _first(row: dict, keys: Iterable[str], default=""):
    for key in keys:
        value = row.get(key)
        if value not in (None, "", [], {}):
            return value
    return default


def _body(row: dict, keys: Iterable[str]) -> str:
    value = _first(row, keys, "")
    if isinstance(value, dict):
        return str(_first(value, ("text", "content", "markdown", "body"), ""))
    return str(value or "")


def _display_title(value: object) -> str:
    if isinstance(value, str):
        return next((line.strip() for line in value.splitlines() if line.strip()), "")
    if isinstance(value, list):
        for item in value:
            title = _display_title(item)
            if title:
                return title
        return ""
    if isinstance(value, dict):
        for key in ("title", "name", "text", "display_name", "content"):
            title = _display_title(value.get(key))
            if title:
                return title
    return ""


def _enrich_minute_metadata(row: dict) -> dict:
    enriched = dict(row)
    metadata = enriched.get("meta_data") or enriched.get("metadata") or {}
    description = str(metadata.get("description", "") if isinstance(metadata, dict) else "")
    if not enriched.get("title"):
        title = _display_title(enriched.get("display_info"))
        if title:
            enriched["title"] = title
    if not enriched.get("start_time") and description:
        match = re.search(
            r"开始时间\s*[:：]\s*(\d{4}[.-]\d{1,2}[.-]\d{1,2}\s+\d{1,2}:\d{2}(?::\d{2})?)",
            description,
        )
        if match:
            enriched["start_time"] = match.group(1).replace(".", "-")
    if enriched.get("duration_seconds") in (None, "") and description:
        total = 0.0
        for pattern, multiplier in (
            (r"(\d+(?:\.\d+)?)\s*小时", 3600),
            (r"(\d+(?:\.\d+)?)\s*分(?:钟)?", 60),
            (r"(\d+(?:\.\d+)?)\s*秒", 1),
        ):
            found = re.search(pattern, description)
            if found:
                total += float(found.group(1)) * multiplier
        if total:
            enriched["duration_seconds"] = int(total)
    return enriched


def _meeting_candidate(row: dict, kind: str) -> dict | None:
    if row.get("artifact_kind") in {"vc", "minute"}:
        kind = str(row["artifact_kind"])
    if kind == "minute":
        row = _enrich_minute_metadata(row)
    start = _parse_time(_first(row, ("start_time", "startTime", "start_at", "start", "begin_time", "create_time")))
    end = _parse_time(_first(row, ("end_time", "endTime", "end_at", "end")))
    duration = _first(row, ("duration_seconds", "duration", "duration_sec"), 0)
    try:
        duration = int(float(duration or 0))
    except (TypeError, ValueError):
        duration = 0
    if start and not end and duration:
        end = start + timedelta(seconds=duration)
    if not start:
        return None
    if not end:
        end = start + timedelta(seconds=max(duration, 0))
    meeting_id = str(_first(row, ("meeting_id", "meetingId", "id", "vc_id"), ""))
    if not meeting_id and kind != "minute":
        meeting_id = str(_first(row, ("token",), ""))
    minute_token = str(_first(row, ("minute_token", "minuteToken", "token", "minute_id"), "")) if kind == "minute" else ""
    note_id = str(_first(row, ("note_id", "noteId", "note"), ""))
    text = _body(row, ("transcript", "transcripts", "content", "text", "body", "markdown"))
    summary = _body(row, ("summary", "summaries", "note_summary", "abstract"))
    raw_status = str(_first(row, ("artifact_status", "status", "error", "message"), ""))
    status = []
    if "permission" in raw_status.lower() or "no read permission" in raw_status.lower():
        status.append("permission_denied")
    if duration and duration < 120 and kind == "minute":
        status.append("truncated_recording")
    return {"candidate_kind": kind, "meeting_id": meeting_id, "minute_tokens": [minute_token] if minute_token else [], "note_id": note_id, "title": str(_first(row, ("title", "topic", "subject", "meeting_title", "name"), "未命名会议")), "start_time": start.isoformat(), "end_time": end.isoformat(), "duration_seconds": int((end - start).total_seconds()) if end else duration, "shared_docs": _first(row, ("shared_docs", "documents", "docs"), []) or [], "artifact_status": status, "transcripts": [text] if text else [], "summaries": [summary] if summary else [], "raw": row}


def _lark_json(command: list[str]) -> tuple[dict, int, str]:
    """Run one direct lark-cli request for meeting detail enrichment."""
    try:
        result = subprocess.run(command, text=True, capture_output=True, timeout=120)
    except (OSError, subprocess.SubprocessError) as exc:
        return {}, 1, str(exc)
    try:
        value = json.loads(result.stdout or "{}")
    except json.JSONDecodeError:
        value = {}
    return value if isinstance(value, dict) else {}, result.returncode, result.stderr.strip()


def _lark_detail_record(data: object, list_key: str, identity: object = "") -> dict:
    if not isinstance(data, dict):
        return {}
    payload = data.get("data") if isinstance(data.get("data"), dict) else data
    rows = payload.get(list_key) if isinstance(payload, dict) else None
    if isinstance(rows, list):
        wanted = str(identity or "")
        for row in rows:
            if not isinstance(row, dict):
                continue
            row_id = next(
                (
                    row.get(key)
                    for key in ("meeting_id", "meetingId", "vc_id", "minute_token", "minuteToken", "token", "id")
                    if row.get(key) not in (None, "")
                ),
                "",
            )
            if wanted and str(row_id) == wanted:
                return row
        return next((row for row in rows if isinstance(row, dict)), {})
    return payload if isinstance(payload, dict) else {}


def _lark_document_content(data: object) -> str:
    if not isinstance(data, dict):
        return ""
    payload = data.get("data") if isinstance(data.get("data"), dict) else data
    document = payload.get("document") if isinstance(payload, dict) else None
    if isinstance(document, dict) and document.get("content") not in (None, ""):
        return str(document["content"])
    if isinstance(payload, dict) and payload.get("content") not in (None, ""):
        return str(payload["content"])
    return ""


def _hydrate_meeting_row(project: Path, row: dict, kind: str) -> dict:
    """Fill note/minute bodies and explicit access states when export was a fixture/cache."""
    enriched = dict(row)
    profile = _feishu_profile(project)
    meeting_id = _first(enriched, ("meeting_id", "meetingId", "id", "vc_id", "token"), "")
    if kind == "vc" and meeting_id and not _first(enriched, ("note_id", "noteId", "note"), ""):
        detail, code, _ = _lark_json(
            [
                "lark-cli",
                "--profile",
                profile,
                "vc",
                "+detail",
                "--meeting-ids",
                str(meeting_id),
                "--format",
                "json",
            ]
        )
        detail = _lark_detail_record(detail, "meetings", meeting_id)
        if not detail:
            detail, code, _ = _lark_json(
                [
                    "lark-cli",
                    "--profile",
                    profile,
                    "vc",
                    "+detail",
                    "--meeting-id",
                    str(meeting_id),
                    "--format",
                    "json",
                ]
            )
            detail = _lark_detail_record(detail, "meetings", meeting_id)
        if isinstance(detail, dict):
            enriched.update({key: value for key, value in detail.items() if value not in (None, "")})
    note_id = _first(enriched, ("note_id", "noteId", "note"), "")
    if note_id and not _first(enriched, ("transcript", "transcripts", "content", "text", "body", "markdown")):
        detail, _, _ = _lark_json(
            [
                "lark-cli",
                "--profile",
                profile,
                "note",
                "+detail",
                "--note-id",
                str(note_id),
                "--format",
                "json",
            ]
        )
        detail = detail.get("data", detail) if isinstance(detail, dict) else {}
        if isinstance(detail, dict) and isinstance(detail.get("note"), dict):
            detail = detail["note"]
        if isinstance(detail, dict):
            enriched.update({key: value for key, value in detail.items() if value not in (None, "")})
            for token_key in ("note_doc_token", "verbatim_doc_token"):
                token = detail.get(token_key)
                if not token:
                    continue
                document, _, _ = _lark_json(
                    [
                        "lark-cli",
                        "--profile",
                        profile,
                        "docs",
                        "+fetch",
                        "--as",
                        "user",
                        "--doc",
                        str(token),
                        "--doc-format",
                        "markdown",
                    ]
                )
                text = _lark_document_content(document)
                if text:
                    if "verbatim" in token_key:
                        enriched.setdefault("transcript", text)
                    else:
                        enriched.setdefault("summary", text)
    if kind == "minute":
        token = _first(enriched, ("minute_token", "minuteToken", "token", "minute_id"), "")
        if token and not _first(enriched, ("transcript", "transcripts", "content", "text", "body", "markdown")):
            minutes_output_dir = Path("/tmp") / "minutes"
            minutes_output_dir.mkdir(parents=True, exist_ok=True)
            detail, code, stderr = _lark_json(
                [
                    "lark-cli",
                    "--profile",
                    profile,
                    "minutes",
                    "+detail",
                    "--as",
                    "user",
                    "--minute-tokens",
                    str(token),
                    "--summary",
                    "--todo",
                    "--chapter",
                    "--transcript",
                    "--output-dir",
                    str(minutes_output_dir),
                    "--format",
                    "json",
                ]
            )
            detail = _lark_detail_record(detail, "minutes", token)
            error = str(detail.get("error", "")) if isinstance(detail, dict) else ""
            artifacts = detail.get("artifacts", {}) if isinstance(detail, dict) else {}
            if not isinstance(artifacts, dict):
                artifacts = {}
            if code or "permission" in stderr.lower() or "permission" in error.lower():
                enriched["artifact_status"] = "permission_denied"
                enriched["permission_owner"] = _first(enriched, ("owner", "owner_name", "creator_name"), "")
            elif isinstance(detail, dict):
                enriched.update({key: value for key, value in detail.items() if value not in (None, "")})
                if artifacts.get("summary") not in (None, ""):
                    enriched.setdefault("summary", str(artifacts["summary"]))
                transcript_file = artifacts.get("transcript_file")
                if transcript_file:
                    transcript_path = Path(str(transcript_file))
                    candidates = [transcript_path]
                    if not transcript_path.is_absolute():
                        candidates.insert(0, minutes_output_dir / transcript_path)
                    for candidate in candidates:
                        try:
                            if candidate.is_file():
                                enriched.setdefault("transcript", candidate.read_text(encoding="utf-8", errors="ignore"))
                                break
                        except OSError:
                            continue
    return enriched


def _infer_artifact_kind(row: dict, fallback: str) -> str:
    if row.get("artifact_kind") in {"vc", "minute"}:
        return str(row["artifact_kind"])
    if fallback == "minute":
        return "minute"
    if (row.get("minute_token") or row.get("minuteToken")) and not row.get("note_id") and not row.get("meeting_no"):
        if not row.get("meeting_id") or row.get("detail") is not None or row.get("meta_data") is not None:
            return "minute"
    return "vc"


def _candidate_key(candidate: dict) -> str:
    kind = candidate.get("candidate_kind", "vc")
    if kind == "minute":
        tokens = candidate.get("minute_tokens") or []
        if tokens:
            return f"minute:{tokens[0]}"
    if candidate.get("meeting_id"):
        return f"vc:{candidate['meeting_id']}"
    return f"{kind}:{candidate.get('start_time', '')}:{candidate.get('title', '')}"


def discover_meeting_units(project: Path, work: Path, start: datetime, end: datetime) -> list[dict]:
    """Merge VC, note and personal minutes records within a twenty-minute window."""
    config = load_review_config(project)
    if (
        config.get("feishu", {}).get("enabled") is not False
        or (work / "feishu-raw").is_dir()
        or (project / "feishu-raw").is_dir()
    ):
        _ensure_feishu_raw(project, work, start, end, meeting_only=True)
    raw = _raw_root(work)
    by_key: dict[str, dict] = {}

    def register_rows(rows: Iterable[dict], default_kind: str, source_path: Path) -> None:
        for row in rows:
            if not isinstance(row, dict):
                continue
            row_kind = _infer_artifact_kind(row, default_kind)
            # Determine identity before hydrating so already-enriched artifacts skip redundant CLI calls.
            prelim = _meeting_candidate(row, row_kind)
            if prelim:
                existing = by_key.get(_candidate_key(prelim))
                if existing and (existing.get("transcripts") or existing.get("summaries") or existing.get("artifact_status")):
                    existing["raw_files"] = sorted(set(existing.get("raw_files", []) + [str(source_path)]))
                    continue
            hydrated = _hydrate_meeting_row(project, row, row_kind)
            candidate = _meeting_candidate(hydrated, row_kind)
            if not candidate:
                continue
            candidate["raw_files"] = [str(source_path)]
            key = _candidate_key(candidate)
            if key in by_key:
                prev = by_key[key]
                candidate["transcripts"] = list(dict.fromkeys(prev.get("transcripts", []) + candidate.get("transcripts", [])))
                candidate["summaries"] = list(dict.fromkeys(prev.get("summaries", []) + candidate.get("summaries", [])))
                candidate["artifact_status"] = sorted(set(prev.get("artifact_status", []) + candidate.get("artifact_status", [])))
                candidate["raw_files"] = sorted(set(prev.get("raw_files", []) + candidate.get("raw_files", [])))
                if not candidate.get("note_id") and prev.get("note_id"):
                    candidate["note_id"] = prev["note_id"]
            by_key[key] = candidate

    artifacts_path = raw / "raw_meeting_artifacts.json"
    if artifacts_path.is_file():
        try:
            payload = read_json(artifacts_path)
        except (OSError, ValueError):
            payload = {}
        if isinstance(payload, dict) and isinstance(payload.get("artifacts"), list) and payload["artifacts"]:
            register_rows(payload["artifacts"], "vc", artifacts_path)
        else:
            if isinstance(payload, dict) and isinstance(payload.get("vc"), list):
                register_rows(payload["vc"], "vc", artifacts_path)
            if isinstance(payload, dict) and isinstance(payload.get("minutes"), list):
                register_rows(payload["minutes"], "minute", artifacts_path)
            if not (isinstance(payload, dict) and ("vc" in payload or "minutes" in payload)):
                register_rows(_items(payload), "vc", artifacts_path)

    for filename, kind in (("raw_vc.json", "vc"), ("raw_minutes.json", "minute")):
        path = raw / filename
        if not path.is_file():
            continue
        try:
            rows = _items(read_json(path))
        except (OSError, ValueError):
            continue
        register_rows(rows, kind, path)

    for path in sorted(raw.glob("meeting_*.json")):
        try:
            for row in _items(read_json(path)):
                candidate = _meeting_candidate(row, "minute" if "minute" in path.name else "vc")
                if candidate:
                    candidate["raw_files"] = [str(path)]
                    by_key[_candidate_key(candidate)] = candidate
        except (OSError, ValueError):
            continue

    candidates = list(by_key.values())
    lower, upper = start.astimezone(), end.astimezone()
    candidates = [row for row in candidates if lower <= _parse_time(row["start_time"]) < upper]
    candidates.sort(key=lambda row: row["start_time"])
    groups: list[list[dict]] = []
    for row in candidates:
        row_time = _parse_time(row["start_time"])
        target = next((group for group in reversed(groups) if abs((row_time - _parse_time(group[-1]["start_time"])).total_seconds()) <= 20 * 60 and row_time.date() == _parse_time(group[-1]["start_time"]).date()), None)
        if target is None:
            groups.append([row])
        else:
            target.append(row)
    units = []
    for group in groups:
        first = group[0]
        start_time = min(_parse_time(row["start_time"]) for row in group)
        end_time = max(_parse_time(row["end_time"]) for row in group)
        meeting_id = next((row["meeting_id"] for row in group if row.get("meeting_id")), "")
        digest = hashlib.sha256(json.dumps(group, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()[:12]
        unit_id = f"mtg-{start_time.strftime('%Y%m%d-%H%M')}-{meeting_id or digest}"
        transcripts, summaries, minute_tokens, shared_docs, statuses, raw_files = [], [], [], [], [], []
        for row in group:
            transcripts.extend(row.get("transcripts", [])); summaries.extend(row.get("summaries", [])); minute_tokens.extend(row.get("minute_tokens", [])); shared_docs.extend(row.get("shared_docs", []) if isinstance(row.get("shared_docs"), list) else [row.get("shared_docs")]); statuses.extend(row.get("artifact_status", [])); raw_files.extend(row.get("raw_files", []))
        transcripts = list(dict.fromkeys(item for item in transcripts if item))
        summaries = list(dict.fromkeys(item for item in summaries if item))
        fingerprint_rows = []
        for row in group:
            stable = {
                key: row.get(key)
                for key in (
                    "candidate_kind",
                    "meeting_id",
                    "minute_tokens",
                    "note_id",
                    "title",
                    "start_time",
                    "end_time",
                    "duration_seconds",
                    "artifact_status",
                    "transcripts",
                    "summaries",
                )
            }
            fingerprint_rows.append(stable)
        fingerprint = hashlib.sha256(json.dumps({"group": fingerprint_rows}, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()
        units.append({"unit_id": unit_id, "meeting_id": meeting_id or unit_id, "minute_tokens": sorted(set(minute_tokens)), "note_id": next((row.get("note_id") for row in group if row.get("note_id")), ""), "title": next((row.get("title") for row in group if row.get("title") and row.get("title") != "未命名会议" and row.get("candidate_kind") == "vc"), next((row.get("title") for row in group if row.get("title") and row.get("title") != "未命名会议"), first.get("title", "未命名会议"))), "start_time": start_time.isoformat(), "end_time": end_time.isoformat(), "duration_seconds": int((end_time - start_time).total_seconds()), "shared_docs": [item for item in shared_docs if item], "artifact_status": sorted(set(statuses)), "source_fingerprint": fingerprint, "transcripts": transcripts, "summaries": summaries, "raw_files": sorted(set(raw_files))})
    return units
