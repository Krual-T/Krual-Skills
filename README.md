# life-skills

Reusable agent skills for **Antigravity (AGY)** and **Codex**, packaged as a dual-compatible plugin repository (`plugin.json` + `.codex-plugin/plugin.json`) sharing a single `skills/` directory.

## Included Skills

- **Writing**: `ai-writing-rules`, `chinese-pos-expression-audit`, `document-to-markdown`, `markdown-to-pdf`, `presentation-style`
- **Research**: `research`, `research-starter-kit`, `pytorch-patterns`
- **Engineering**: `write-technical-design`, `orchestrate-subagents`, `product-management`, `langfuse`, `develop-dsh-plugins`
- **Methodology**: `find-methodology`

## Local / Plugin Installation

- **Antigravity**: symlink or copy this directory to `~/.gemini/config/plugins/life-skills`, then enable it in **Plugins**.
- **Codex**: load as a local plugin directory (reads `.codex-plugin/plugin.json` and `./skills/`).
- **Workspace symlink**: symlink individual `skills/<name>` directories into your workspace's `.agents/skills/`.
