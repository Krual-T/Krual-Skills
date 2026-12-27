#!/usr/bin/env python3
"""Bootstrap portable development rules and periodic-review configuration."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import shutil
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_ROOT = Path(__file__).resolve().parent / "templates"


def _existing_workspace_name(workspace: Path) -> str:
    config = workspace / "review.config.yaml"
    if not config.is_file():
        return workspace.name or "Workspace"
    match = re.search(r"(?m)^\s*name:\s*[\"']?([^\"'\n#]+)", config.read_text(encoding="utf-8"))
    return match.group(1).strip() if match else workspace.name or "Workspace"


def _render(template: Path, variables: dict[str, str]) -> str:
    text = template.read_text(encoding="utf-8")
    for key, value in variables.items():
        text = text.replace("{{" + key + "}}", value)
    return text


def _relative(path: Path, workspace: Path) -> str:
    try:
        return path.relative_to(workspace).as_posix()
    except ValueError:
        return str(path)


def _record_file(
    *,
    destination: Path,
    content: str,
    workspace: Path,
    report: dict[str, Any],
    force: bool,
    dry_run: bool,
) -> None:
    relative = _relative(destination, workspace)
    if destination.exists() and not force:
        report["skipped"].append(relative)
        return
    report["created"].append(relative)
    if dry_run:
        return
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(content, encoding="utf-8")


def _record_symlink(
    *,
    destination: Path,
    target: Path,
    workspace: Path,
    report: dict[str, Any],
    force: bool,
    dry_run: bool,
) -> None:
    relative = _relative(destination, workspace)
    if destination.exists() or destination.is_symlink():
        if not force or not destination.is_symlink():
            report["skipped"].append(relative)
            return
        if not dry_run:
            destination.unlink()
    report["symlinks"].append({"path": relative, "target": str(target)})
    if dry_run:
        return
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.symlink_to(target)


def _soul(owner: str, workspace_name: str) -> str:
    return f"""# Soul

This workspace belongs to {owner}.

The assistant should preserve the workspace's stated boundaries, keep private
material in its configured private scope, and surface evidence before changing
long lived records.

Workspace: {workspace_name}
"""


def bootstrap(
    *,
    workspace: Path,
    owner: str = "User",
    handle: str = "me",
    workspace_name: str | None = None,
    skills_root: Path | None = None,
    with_review: bool = False,
    with_codex_guards: bool = False,
    dry_run: bool = False,
    force: bool = False,
) -> dict[str, Any]:
    workspace = Path(workspace).expanduser().resolve()
    skills_root = Path(skills_root or REPO_ROOT).expanduser().resolve()
    workspace_name = workspace_name or _existing_workspace_name(workspace)
    variables = {
        "owner_name": str(owner),
        "workspace_name": str(workspace_name),
        "workspace_root": str(workspace),
        "git_handle": str(handle),
        "skills_root": str(skills_root),
    }
    report: dict[str, Any] = {
        "workspace": str(workspace),
        "created": [],
        "skipped": [],
        "symlinks": [],
        "dry_run": bool(dry_run),
    }

    _record_file(
        destination=workspace / "Soul.md",
        content=_soul(str(owner), str(workspace_name)),
        workspace=workspace,
        report=report,
        force=force,
        dry_run=dry_run,
    )
    _record_file(
        destination=workspace / "AGENTS.md",
        content=_render(TEMPLATE_ROOT / "AGENTS.dev-rules.md", variables),
        workspace=workspace,
        report=report,
        force=force,
        dry_run=dry_run,
    )

    if with_review:
        _record_file(
            destination=workspace / "review.config.yaml",
            content=_render(TEMPLATE_ROOT / "review.config.yaml", variables),
            workspace=workspace,
            report=report,
            force=force,
            dry_run=dry_run,
        )
        _record_file(
            destination=workspace / "feishu/scope.yaml",
            content=_render(TEMPLATE_ROOT / "scope.yaml", variables),
            workspace=workspace,
            report=report,
            force=force,
            dry_run=dry_run,
        )
        _record_file(
            destination=workspace / "sources/projects.json",
            content=_render(TEMPLATE_ROOT / "projects.json", variables),
            workspace=workspace,
            report=report,
            force=force,
            dry_run=dry_run,
        )

    if with_codex_guards:
        codex_files = {
            ".codex/config.toml": "codex-config.toml",
            ".codex/rgrc": "rgrc",
            ".codex/tool-usage.md": "tool-usage.md",
            ".codex/compact-prompt.md": "compact-prompt.md",
            ".codex/codex-rg-guard.py": "codex-rg-guard.py",
            ".agents/skills/dev-workflow/SKILL.md": "dev-workflow-SKILL.md",
        }
        for relative, template_name in codex_files.items():
            destination = workspace / relative
            _record_file(
                destination=destination,
                content=_render(TEMPLATE_ROOT / template_name, variables),
                workspace=workspace,
                report=report,
                force=force,
                dry_run=dry_run,
            )
            if relative.endswith(".py") and not dry_run and destination.is_file():
                destination.chmod(destination.stat().st_mode | 0o111)

    skill_names = ["write-dev-plan", "write-tests", "write-technical-design", "html-slide-deck", "ai-writing-rules"]
    if with_review:
        skill_names.append("periodic-review")
    for skill_name in skill_names:
        source = skills_root / "skills" / skill_name
        if not source.exists():
            report["skipped"].append(f".agents/skills/{skill_name} (source missing)")
            continue
        _record_symlink(
            destination=workspace / ".agents/skills" / skill_name,
            target=source,
            workspace=workspace,
            report=report,
            force=force,
            dry_run=dry_run,
        )

    if not dry_run:
        workspace.mkdir(parents=True, exist_ok=True)
    return report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--owner", default="User")
    parser.add_argument("--handle", default="me")
    parser.add_argument("--workspace-name", default=None)
    parser.add_argument("--skills-root", default=REPO_ROOT, type=Path)
    parser.add_argument("--with-review", action="store_true")
    parser.add_argument("--with-codex-guards", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--json", action="store_true", dest="as_json")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    report = bootstrap(
        workspace=args.workspace,
        owner=args.owner,
        handle=args.handle,
        workspace_name=args.workspace_name,
        skills_root=args.skills_root,
        with_review=args.with_review,
        with_codex_guards=args.with_codex_guards,
        dry_run=args.dry_run,
        force=args.force,
    )
    if args.as_json:
        print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    else:
        print(f"workspace: {report['workspace']}")
        print(f"created: {len(report['created'])}")
        print(f"skipped: {len(report['skipped'])}")
        print(f"symlinks: {len(report['symlinks'])}")
        if report["dry_run"]:
            print("dry-run: true")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
