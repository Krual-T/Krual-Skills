"""Read visible Gemini Antigravity conversation records for registered projects."""
from __future__ import annotations

import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import re
from typing import Iterable
from urllib.parse import unquote, urlsplit


def _time(value):
    result = value if isinstance(value, datetime) else datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if result.tzinfo is None or result.utcoffset() is None:
        raise ValueError("timestamps must include a timezone")
    return result


def _redact(text: str) -> str:
    text = re.sub(r"-----BEGIN [^-]*PRIVATE KEY-----.*?(?:-----END [^-]*PRIVATE KEY-----|\Z)", "[REDACTED PRIVATE KEY]", text, flags=re.S)
    text = re.sub(r"(?im)\b(authorization|cookie|set-cookie)\s*:\s*[^\r\n]+", r"\1: [REDACTED]", text)
    text = re.sub(r"(?i)\b(Bearer|Basic)\s+[A-Za-z0-9._~+/=-]+", r"\1 [REDACTED]", text)
    assignment = re.compile(r'''(?i)(["']?\b(?:[\w-]*(?:api[_-]?key|access[_-]?token|refresh[_-]?token|secret|password|passwd|credential)[\w-]*|token|cookie|authorization)["']?\s*[:=]\s*)("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|[^\s,;}]+)''')
    text = assignment.sub(lambda match: match[1] + '"[REDACTED]"', text)
    text = re.sub(r"\b(?:sk-[A-Za-z0-9_-]{8,}|gh[pousr]_[A-Za-z0-9_]+|github_pat_[A-Za-z0-9_]+|AKIA[A-Z0-9]{16})\b", "[REDACTED]", text)
    return re.sub(r"(\w+://)[^\s/@:]+:[^\s/@]+@", r"\1[REDACTED]@", text)


def _path_from_uri(value: object) -> str:
    if not isinstance(value, str):
        return ""
    parsed = urlsplit(value)
    if parsed.scheme == "file":
        return unquote(parsed.path)
    return unquote(value)


def _summary_dict(metadata: dict) -> dict:
    summary = metadata.get("summary")
    return summary if isinstance(summary, dict) else {}


def _workspace_uris(metadata: dict) -> list[str]:
    for container in (metadata, _summary_dict(metadata)):
        for key in ("WorkspaceURIs", "workspaceURIs", "workspace_uris", "workspaces", "workspaceUris"):
            value = container.get(key)
            if isinstance(value, str):
                return [value]
            if isinstance(value, list):
                return [str(item) for item in value]
    return []


def _iter_metadata(root: Path):
    path = root / "cache" / "conversation_metadata.json"
    if not path.is_file():
        return []
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if isinstance(value, list):
        return [row for row in value if isinstance(row, dict) and not row.get("is_internal")]
    if isinstance(value, dict):
        for key in ("conversations", "items", "data"):
            rows = value.get(key)
            if isinstance(rows, list):
                return [row for row in rows if isinstance(row, dict) and not row.get("is_internal")]
            if isinstance(rows, dict):
                out = []
                for conv_id, row in rows.items():
                    if not isinstance(row, dict) or row.get("is_internal"):
                        continue
                    merged = dict(row)
                    merged.setdefault("conversation_id", str(conv_id))
                    out.append(merged)
                return out
        rows = []
        for key, row in value.items():
            if isinstance(row, dict) and not row.get("is_internal"):
                row = dict(row)
                row.setdefault("conversation_id", key)
                rows.append(row)
        return rows
    return []


def _conversation_id(row: dict) -> str:
    summary = _summary_dict(row)
    for container in (row, summary):
        for key in ("conversation_id", "conversationId", "ID", "id", "conv_id", "thread_id"):
            if container.get(key):
                return str(container[key])
    return ""


def _metadata_title(row: dict) -> str:
    summary = _summary_dict(row)
    for container in (row, summary):
        for key in ("title", "Title", "name", "conversation_title", "display_name"):
            if container.get(key):
                return str(container[key])
    return ""


def _tags(row: dict) -> list[str]:
    summary = _summary_dict(row)
    for container in (row, summary):
        if "Tags" in container or "tags" in container:
            value = container.get("Tags", container.get("tags", []))
            if isinstance(value, str):
                return [value]
            if isinstance(value, list):
                return [str(item) for item in value]
    return []


def _belongs(path: str, root: str) -> bool:
    if not path or not root:
        return False
    try:
        return Path(path).resolve().is_relative_to(Path(root).resolve())
    except (OSError, ValueError):
        return path.rstrip("/") == root.rstrip("/") or path.startswith(root.rstrip("/") + "/")


def _is_umbrella_source(item: dict) -> bool:
    return item.get("is_umbrella") is True or item.get("role") == "workspace"


def _select_source(metadata: dict, source: dict, all_sources: list[dict] | None) -> dict | None:
    workspace_paths = [_path_from_uri(item) for item in _workspace_uris(metadata)]
    candidates = []
    for item in all_sources or [source]:
        roots = item.get("session_project_roots") or ([item["project_root"]] if item.get("project_root") else [])
        matched_indices: list[int] = []
        matched_lens: list[int] = []
        for idx, path in enumerate(workspace_paths):
            for root in roots:
                if _belongs(path, root):
                    matched_indices.append(idx)
                    matched_lens.append(len(str(root)))
        if matched_lens:
            candidates.append((item, not _is_umbrella_source(item), max(matched_indices), max(matched_lens)))
    if not candidates:
        return None
    return max(candidates, key=lambda row: (row[1], row[2], row[3]))[0]


def _strip_wrappers(text: str, role: str) -> str:
    text = str(text or "")
    if role == "user":
        match = re.search(r"<USER_REQUEST>(.*?)</USER_REQUEST>", text, flags=re.S | re.I)
        if match:
            text = match.group(1)
    text = re.sub(r"<(ADDITIONAL_METADATA|USER_SETTINGS_CHANGE|SYSTEM|environment_context)>.*?</\1>", "", text, flags=re.S | re.I)
    text = re.sub(r"</?(USER_REQUEST|ADDITIONAL_METADATA|USER_SETTINGS_CHANGE)>", "", text, flags=re.I)
    return text.strip()


def _value_text(value: object) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "\n".join(_value_text(item.get("text", item.get("content", "")) if isinstance(item, dict) else item) for item in value)
    if isinstance(value, dict):
        for key in ("text", "content", "message", "output", "value"):
            if key in value:
                return _value_text(value[key])
    return "" if value is None else json.dumps(value, ensure_ascii=False)


def _visible(row: dict):
    payload = row.get("payload") if isinstance(row.get("payload"), dict) else row
    raw_source = str(payload.get("source") or row.get("source") or "").upper()
    raw_type = str(payload.get("type") or payload.get("kind") or "").upper()
    if raw_source == "USER_EXPLICIT" and raw_type == "USER_INPUT":
        text = _strip_wrappers(_value_text(payload.get("content", "")), "user")
        return ("user", None, _redact(text)) if text else None
    if raw_source == "MODEL" and raw_type == "PLANNER_RESPONSE":
        if payload.get("tool_calls"):
            return None
        text = _strip_wrappers(_value_text(payload.get("content", payload.get("response", ""))), "assistant")
        return ("assistant", "final", _redact(text)) if text else None
    if raw_source in {"SYSTEM", "MODEL"} and raw_type in {"GENERIC", "SYSTEM_MESSAGE", "CHECKPOINT"}:
        return None
    role = payload.get("role") or (payload.get("author", {}).get("role") if isinstance(payload.get("author"), dict) else None)
    kind = str(payload.get("type", payload.get("kind", "message"))).lower()
    phase = str(payload.get("phase", payload.get("channel", "final"))).lower()
    if role not in {"user", "assistant"}:
        return None
    if role == "assistant" and phase in {"analysis", "commentary", "thinking", "tool"} and not payload.get("final"):
        return None
    if kind not in {"message", "text", "assistant_message", "user_message", "response"}:
        return None
    text = _strip_wrappers(_value_text(payload.get("content", payload.get("text", payload.get("message", "")))), role)
    if not text:
        return None
    return role, "final" if role == "assistant" else None, _redact(text)


def _transcript_path(root: Path, conversation_id: str) -> Path:
    return root / "brain" / conversation_id / ".system_generated" / "logs" / "transcript.jsonl"


def read_antigravity_records(source: dict, start: datetime | str, end: datetime | str,
                             excluded_threads: Iterable[str] = (), all_sources: list[dict] | None = None) -> dict:
    result = {"records": [], "failures": [], "context_gaps": []}
    try:
        lower, upper = _time(start), _time(end)
        if lower >= upper:
            raise ValueError("empty window")
    except (TypeError, ValueError):
        result["failures"].append({"code": "invalid_config_or_window"})
        return result
    root = Path(source.get("antigravity_root") or "~/.gemini/antigravity-cli").expanduser()
    excluded = {str(item) for item in excluded_threads}
    for metadata in _iter_metadata(root):
        conversation_id = _conversation_id(metadata)
        if not conversation_id or conversation_id in excluded:
            continue
        if any(tag.lower() == "periodic-review-auto" for tag in _tags(metadata)):
            continue
        selected = _select_source(metadata, source, all_sources or source.get("all_sources"))
        if selected and selected.get("id") != source.get("id"):
            continue
        if not selected and all_sources:
            continue
        path = _transcript_path(root, conversation_id)
        if not path.is_file():
            # Skip pruned or empty conversations without brain logs instead of failing the whole project reader.
            continue
        title = _metadata_title(metadata)
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError as exc:
            result["failures"].append({"code": "unreadable_transcript", "thread_id": conversation_id, "error": type(exc).__name__})
            continue
        for line_no, line in enumerate(lines, 1):
            try:
                row = json.loads(line)
                timestamp = _time(row.get("timestamp") or row.get("created_at") or row.get("time"))
            except (ValueError, TypeError, KeyError):
                continue
            if not (lower <= timestamp < upper):
                continue
            visible = _visible(row)
            if not visible:
                continue
            role, phase, text = visible
            record = {"timestamp": timestamp.isoformat(), "kind": "message", "role": role,
                      "thread_id": conversation_id, "title": title, "text": text,
                      "origin": {"source_id": source.get("id", "unknown"), "file": str(path), "line": line_no}}
            if phase:
                record["phase"] = phase
            result["records"].append(record)
    result["records"].sort(key=lambda row: (row["timestamp"], row["thread_id"]))
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-json", required=True)
    parser.add_argument("--start", required=True)
    parser.add_argument("--end", required=True)
    parser.add_argument("--exclude-thread", action="append", default=[])
    args = parser.parse_args(argv)
    try:
        source = json.loads(args.source_json)
        if not isinstance(source, dict):
            raise ValueError("source must be an object")
        result = read_antigravity_records(source, args.start, args.end, args.exclude_thread)
    except (ValueError, TypeError, json.JSONDecodeError):
        result = {"records": [], "failures": [{"code": "invalid_source_json"}], "context_gaps": []}
    print(json.dumps(result, ensure_ascii=False))
    return 1 if result["failures"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
