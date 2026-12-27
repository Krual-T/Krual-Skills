"""Configuration and prompt helpers for the portable periodic-review skill."""

from __future__ import annotations

import os
from pathlib import Path
import re
import shutil
from typing import Any

try:
    import yaml
except ModuleNotFoundError:  # pragma: no cover - the skill documents PyYAML as optional
    yaml = None


DEFAULT_CONFIG_FILENAME = "review.config.yaml"
SKILL_ROOT = Path(__file__).resolve().parents[1]


DEFAULT_CONFIG: dict[str, Any] = {
    "schema_version": 1,
    "workspace": {
        "name": "Workspace",
        "memory_dir": "memory",
        "data_dir": "data",
        "tmp_dir": "tmp",
    },
    "owner": {
        "name": "User",
        "git_branch_prefix": "user/me",
    },
    "runner": {
        "harness": "antigravity",
        "model": "gemini-4-neon-high",
        "lock_model": False,
        "agy_bin": "",
        "yard_mcp_bin": "",
        "yard_endpoint": "http://127.0.0.1:18788/yard/mcp",
    },
    "storage": {
        "backend": "local",
        "object_store_config": "",
        "object_store_script": "",
    },
    "feishu": {
        "enabled": False,
        "accounts_file": "feishu/身份/accounts.yaml",
        "scope_file": "feishu/scope.yaml",
        "default_profile": "",
        "work_bundle_kind": "work-weekly",
        "notify_on_missing_recording": True,
    },
    "sources": {
        "projects_file": "sources/projects.json",
        "excluded_threads_file": "sources/codex/excluded-threads.json",
    },
    "review": {
        "timezone": "Asia/Shanghai",
        "weekly_report_guide": "",
        "baseline_path": "",
        "prompt_overrides_dir": "",
        "asr_glossary": [],
        "html_slide_skill_path": "",
        "core_methods_paths": [],
    },
}


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged: dict[str, Any] = {}
    for key, value in base.items():
        if isinstance(value, dict):
            merged[key] = _deep_merge(value, {})
        else:
            merged[key] = value
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def _read_yaml(path: Path) -> dict[str, Any]:
    if yaml is None:
        raise RuntimeError("PyYAML is required to read review.config.yaml")
    value = yaml.safe_load(path.read_text(encoding="utf-8"))
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError(f"review configuration must be a mapping: {path}")
    return value


def _config_candidate(project: Path, config_path: Path | None) -> Path | None:
    if config_path is not None:
        return config_path.expanduser()
    env_path = os.environ.get("PERIODIC_REVIEW_CONFIG", "").strip()
    if env_path:
        return Path(env_path).expanduser()
    return project / DEFAULT_CONFIG_FILENAME


def load_review_config(project: Path, config_path: Path | None = None) -> dict[str, Any]:
    """Load one instance configuration and recursively fill all safe defaults."""

    project = Path(project).expanduser().resolve()
    candidate = _config_candidate(project, config_path)
    loaded = bool(candidate and candidate.is_file())
    overrides = _read_yaml(candidate) if loaded else {}
    config = _deep_merge(DEFAULT_CONFIG, overrides)

    # Old instances often only have the Feishu account registry or scope file.
    # Preserve that compatibility while keeping a brand-new workspace offline.
    if not loaded:
        accounts = project / "feishu/身份/accounts.yaml"
        scope = project / "feishu/scope.yaml"
        config["feishu"]["enabled"] = accounts.is_file() or scope.is_file()

    # Be conservative about malformed optional sections supplied by callers.
    for section in ("workspace", "owner", "runner", "storage", "feishu", "sources", "review"):
        if not isinstance(config.get(section), dict):
            config[section] = _deep_merge(DEFAULT_CONFIG[section], {})
    config["schema_version"] = int(config.get("schema_version") or 1)
    config["storage"]["backend"] = str(config["storage"].get("backend") or "local").lower()
    if config["storage"]["backend"] not in {"local", "s3"}:
        raise ValueError("storage.backend must be local or s3")
    config["_config_path"] = str(candidate) if loaded and candidate else ""
    return config


def resolve_binary(name: str, configured: str = "", env_var: str = "") -> Path:
    """Resolve a CLI without coupling the skill to one user's home directory."""

    if configured:
        return Path(configured).expanduser()
    if env_var:
        from_env = os.environ.get(env_var, "").strip()
        if from_env:
            return Path(from_env).expanduser()
    found = shutil.which(name)
    if found:
        return Path(found)
    return Path.home() / ".local" / "bin" / name


def _relative_or_absolute(project: Path, value: str | None) -> Path | None:
    if not value:
        return None
    path = Path(str(value)).expanduser()
    return path if path.is_absolute() else project / path


def _html_slide_skill(project: Path, config: dict[str, Any]) -> str:
    configured = str(config.get("review", {}).get("html_slide_skill_path") or "").strip()
    if configured:
        candidate = _relative_or_absolute(project, configured)
        if candidate and candidate.is_file():
            return str(candidate)
        if candidate and (candidate / "SKILL.md").is_file():
            return str(candidate / "SKILL.md")
        return configured
    candidates = [
        project / ".agents/skills/html-slide-deck/SKILL.md",
        project / ".codex/skills/html-slide-deck/SKILL.md",
        SKILL_ROOT.parent / "html-slide-deck/SKILL.md",
    ]
    for candidate in candidates:
        if candidate and candidate.is_file():
            return str(candidate)
    return ""


def _standard_prompt_vars(project: Path, config: dict[str, Any]) -> dict[str, str]:
    review = config.get("review", {})
    glossary = review.get("asr_glossary") or []
    if isinstance(glossary, dict):
        glossary = [f"{key} -> {value}" for key, value in glossary.items()]
    if not isinstance(glossary, list):
        glossary = [str(glossary)]
    glossary_block = "\n".join(f"- {item}" for item in glossary if str(item).strip())
    return {
        "owner_name": str(config.get("owner", {}).get("name") or ""),
        "workspace_name": str(config.get("workspace", {}).get("name") or ""),
        "weekly_report_guide": str(review.get("weekly_report_guide") or ""),
        "baseline_path": str(review.get("baseline_path") or ""),
        "asr_glossary_block": glossary_block,
        "html_slide_skill": _html_slide_skill(project, config),
    }


_PROMPT_VARIABLE = re.compile(r"\{\{([A-Za-z0-9_]+)\}\}")


def render_prompt(
    template_name: str,
    project: Path,
    config: dict[str, Any] | None = None,
    extra_vars: dict[str, str] | None = None,
) -> str:
    """Read an override first, then the bundled prompt, and render ``{{vars}}``."""

    project = Path(project).expanduser().resolve()
    config = config or load_review_config(project)
    override_dir = _relative_or_absolute(
        project, str(config.get("review", {}).get("prompt_overrides_dir") or "")
    )
    candidates = []
    if override_dir:
        candidates.append(override_dir / template_name)
    candidates.append(SKILL_ROOT / "references" / "prompts" / template_name)
    prompt_path = next((path for path in candidates if path.is_file()), None)
    if prompt_path is None:
        raise FileNotFoundError(f"prompt template not found: {template_name}")
    variables = _standard_prompt_vars(project, config)
    variables.update({key: str(value) for key, value in (extra_vars or {}).items()})
    return _PROMPT_VARIABLE.sub(
        lambda match: variables.get(match.group(1), ""),
        prompt_path.read_text(encoding="utf-8"),
    )


__all__ = [
    "DEFAULT_CONFIG",
    "DEFAULT_CONFIG_FILENAME",
    "load_review_config",
    "render_prompt",
    "resolve_binary",
]
