#!/usr/bin/env python3
"""Build a self-contained 1280x720 HTML slide deck from a JSON page spec."""
from __future__ import annotations

import argparse
import html
import json
from pathlib import Path
from typing import Any

ASSET_ROOT = Path(__file__).resolve().parents[1] / "assets"


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, (int, float, bool)):
        return str(value)
    return json.dumps(value, ensure_ascii=False)


def _safe_html(value: Any) -> str:
    return html.escape(_text(value), quote=False).replace("\n", "<br>\n")


def _inline_content(value: Any) -> str:
    if isinstance(value, dict):
        if isinstance(value.get("html"), str):
            return value["html"]
        if isinstance(value.get("text"), str):
            return _safe_html(value["text"])
    if isinstance(value, list):
        return "<ul>" + "".join(f"<li>{_safe_html(item)}</li>" for item in value) + "</ul>"
    return _safe_html(value)


def _classes(slide: dict[str, Any], index: int) -> str:
    classes = ["slide"]
    if index == 0 or slide.get("cover"):
        classes.append("cover")
    extra = slide.get("class") or slide.get("classes") or ""
    if isinstance(extra, str):
        classes.extend(part for part in extra.split() if part.isidentifier() or part.replace("-", "").isalnum())
    return " ".join(classes)


def _render_cover(slide: dict[str, Any]) -> str:
    title = slide.get("title") or slide.get("heading") or "未命名演示"
    subtitle = slide.get("subtitle") or slide.get("description") or slide.get("content") or ""
    metrics = slide.get("metrics") or slide.get("stats") or []
    metric_html = []
    for metric in metrics:
        if isinstance(metric, dict):
            value = metric.get("value", metric.get("v", ""))
            label = metric.get("label", metric.get("l", ""))
        else:
            value, label = metric, ""
        metric_html.append(f'<div class="cover-stat"><div class="val">{_safe_html(value)}</div><div class="lbl">{_safe_html(label)}</div></div>')
    return f'<div class="cover-main"><h1>{_safe_html(title)}</h1><p class="cover-sub">{_inline_content(subtitle)}</p></div>' + (f'<div class="cover-metrics">{"".join(metric_html)}</div>' if metric_html else "")


def _render_body(slide: dict[str, Any], mode: str) -> str:
    if slide.get("html") is not None:
        return str(slide["html"])
    blocks = slide.get("blocks")
    if isinstance(blocks, list):
        rendered = []
        for block in blocks:
            if not isinstance(block, dict):
                rendered.append(f'<div class="card">{_inline_content(block)}</div>')
                continue
            kind = block.get("type", "card")
            if kind == "stat":
                rendered.append(f'<div class="stat"><div class="v">{_safe_html(block.get("value", ""))}</div><div class="l">{_safe_html(block.get("label", ""))}</div></div>')
            elif kind == "timeline":
                rows = block.get("items", [])
                body = "".join(f'<div class="tl-row"><span class="k">{_safe_html(row.get("key", ""))}</span><span class="d">{_safe_html(row.get("date", ""))}</span><span class="t">{_safe_html(row.get("text", row.get("title", "")))}</span></div>' for row in rows if isinstance(row, dict))
                rendered.append(f'<div class="tl">{body}</div>')
            elif kind == "chart":
                rendered.append(f'<div class="chart-box"><div class="chart-title">{_safe_html(block.get("title", ""))}</div>{block.get("html", _safe_html(block.get("content", "")))}</div>')
            else:
                title = block.get("title", block.get("heading", ""))
                desc = block.get("description", block.get("content", block.get("text", "")))
                tags = block.get("tags", [])
                tag_html = "".join(f'<span class="pill">{_safe_html(tag)}</span>' for tag in tags)
                rendered.append(f'<div class="card"><div class="card-title">{_safe_html(title)}</div><div class="card-desc">{_inline_content(desc)}</div>{f"<div class=\"tag-row\">{tag_html}</div>" if tag_html else ""}</div>')
        grid_class = slide.get("grid", "grid-3" if len(rendered) >= 3 else "grid-2" if len(rendered) == 2 else "")
        return f'<div class="{html.escape(str(grid_class), quote=True)}">{"".join(rendered)}</div>' if grid_class else "".join(rendered)
    content = slide.get("content", slide.get("body", ""))
    return f'<div class="card white"><div class="card-desc">{_inline_content(content)}</div></div>' if content else '<div class="card white"><div class="card-desc">本页暂无正文。</div></div>'


def render_deck(spec: dict) -> str:
    """Render ``spec`` to one standalone HTML document without network assets."""
    if not isinstance(spec, dict):
        raise TypeError("spec must be a mapping")
    title = _text(spec.get("title") or "HTML Slide Deck")
    mode = spec.get("mode", "sync")
    if mode not in {"sync", "sharing"}:
        raise ValueError("mode must be 'sync' or 'sharing'")
    slides = spec.get("slides")
    if not isinstance(slides, list) or not slides:
        raise ValueError("slides must be a non-empty list")
    css = (ASSET_ROOT / "deck-base.css").read_text(encoding="utf-8")
    js = (ASSET_ROOT / "deck-runtime.js").read_text(encoding="utf-8")
    slide_html, dots = [], []
    for index, raw in enumerate(slides):
        slide = raw if isinstance(raw, dict) else {"content": raw}
        heading = slide.get("title") or slide.get("heading") or (title if index == 0 else f"第 {index + 1} 页")
        eyebrow = slide.get("eyebrow") or ("同步总览" if mode == "sync" else "技术分享")
        notes = _text(slide.get("notes", ""))
        header = f'<div class="slide-header"><span class="eyebrow {html.escape(str(slide.get("accent", "blue")), quote=True)}">{_safe_html(eyebrow)}</span><span class="slide-index">{index + 1:02d} / {len(slides):02d}</span></div>'
        subtitle = f'<p class="subtitle">{_inline_content(slide["subtitle"])}</p>' if slide.get("subtitle") else ""
        body = _render_cover(slide) if index == 0 and (slide.get("cover") or not slide.get("blocks") and not slide.get("html") and slide.get("subtitle")) else _render_body(slide, mode)
        slide_html.append(f'<section class="{_classes(slide, index)}" data-title="{html.escape(_text(heading), quote=True)}" data-notes="{html.escape(notes, quote=True)}">{header}{"" if index == 0 and slide.get("cover") else f"<h2>{_safe_html(heading)}</h2>"}{subtitle}<div class="body">{body}</div></section>')
        dots.append(f'<button class="dot" title="{html.escape(_text(heading), quote=True)}" aria-label="第 {index + 1} 页"></button>')
    template = (ASSET_ROOT / "deck-template.html").read_text(encoding="utf-8")
    return template.replace("{{TITLE}}", html.escape(title, quote=True)).replace("{{CSS}}", css).replace("{{JS}}", js).replace("{{SLIDES}}", "".join(slide_html)).replace("{{DOTS}}", "".join(dots))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)
    spec = json.loads(args.input.read_text(encoding="utf-8"))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(render_deck(spec), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
