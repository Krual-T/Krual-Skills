# Krual-Skills

Reusable agent skills for **Antigravity (AGY)** and **Codex**. Each subdirectory under `skills/` is a standalone skill (`SKILL.md`) that you can symlink selectively into any workspace or global skills directory.

## Included Skills

- **Writing**: `ai-writing-rules`, `chinese-pos-expression-audit`, `document-to-markdown`, `markdown-to-pdf`, `presentation-style`
- **Research**: `research`, `research-starter-kit`, `pytorch-patterns`
- **Engineering**: `write-technical-design`, `write-tests`, `orchestrate-subagents`, `product-management`, `langfuse`, `develop-dsh-plugins`
- **Methodology**: `find-methodology`

## Selective Installation (Symlink)

Link only the skills a project needs:

```bash
mkdir -p .agents/skills
ln -s ~/Projects/Krual-Skills/skills/write-technical-design .agents/skills/write-technical-design
```

## External Skills

Upstream skills maintained and installed via official CLIs or marketplaces (not vendored into `skills/`) are documented in [EXTERNAL_SKILLS.md](./EXTERNAL_SKILLS.md), including **Modern Web Guidance**.
