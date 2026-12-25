<div align="center">

# Krual-Skills

**15 battle-tested `SKILL.md` workflows for Antigravity (AGY) and Codex — clone once, symlink only what each project needs.**

[English](README.md) · [简体中文](README.zh-CN.md) · [External Skills & CLI Tools](EXTERNAL_SKILLS.md)

<p>
  <img alt="15 Skills" src="https://img.shields.io/badge/Skills-15%20Standalone%20Modules-064E3B?style=flat-square">
  <img alt="Hosts" src="https://img.shields.io/badge/Hosts-Antigravity%20%7C%20Codex-111827?style=flat-square">
  <img alt="Install" src="https://img.shields.io/badge/Install-Selective%20Symlink-111827?style=flat-square">
</p>

<br />

<img src="assets/hero-stack.svg" alt="Krual-Skills 15 standalone SKILL.md modules across four domains" width="100%" />

</div>

---

## Why Selective Symlinks?

Loading dozens of unrelated skills into every workspace bloats system prompts and causes wrong triggers. Each subdirectory under `skills/` is a self-contained `SKILL.md` module (with its own references/scripts where needed) so you can:

- **Keep every workspace lean**: link only the 2–4 skills a repository actually uses.
- **Upgrade once, apply everywhere**: a single `git pull` updates every symlinked project without copy-paste drift.
- **Keep upstream CLIs clean**: external tool skills maintained via official package managers stay documented separately in [EXTERNAL_SKILLS.md](EXTERNAL_SKILLS.md) rather than vendored.

---

## Quick Start (30 seconds)

### 1. Clone once to a shared local path

```bash
git clone https://github.com/Krual-T/Krual-Skills.git ~/Projects/Krual-Skills
```

### 2. Symlink only the skills your project needs

```bash
# Project-local (recommended: scoped strictly to this repo)
mkdir -p .agents/skills
ln -s ~/Projects/Krual-Skills/skills/write-technical-design .agents/skills/write-technical-design
ln -s ~/Projects/Krual-Skills/skills/write-tests .agents/skills/write-tests
```

<details>
<summary>Or install globally for all workspaces / ask your AI agent to link them</summary>

```bash
# Global (Antigravity / Codex user skills dir)
mkdir -p ~/.agents/skills
ln -s ~/Projects/Krual-Skills/skills/ai-writing-rules ~/.agents/skills/ai-writing-rules
```

Or paste into Codex / Antigravity:

```text
Clone https://github.com/Krual-T/Krual-Skills into ~/Projects/Krual-Skills and symlink `write-technical-design` and `write-tests` into this repo's `.agents/skills/`.
```

</details>

---

## Skill Catalog (15 Skills)

### Engineering & Product

| Skill | Use it when… |
| --- | --- |
| [`write-technical-design`](skills/write-technical-design/SKILL.md) | Authoring or reviewing HLD/LLD technical specs, contracts, failure states, and reuse checks |
| [`write-tests`](skills/write-tests/SKILL.md) | Designing boundary-piercing unit/API/runtime tests, isolating dev vs. test worktrees, or adding `tests/AGENTS.md` |
| [`product-management`](skills/product-management/SKILL.md) | Routing product discovery, PRDs, prioritization, roadmaps, and market analysis |
| [`langfuse`](skills/langfuse/SKILL.md) | Tracing, evaluating, managing prompts/datasets, and running AI observability workflows in Langfuse |
| [`develop-dsh-plugins`](skills/develop-dsh-plugins/SKILL.md) | Developing, testing, installing, or rolling back persistent DSH/Cordis plugin packages |

### Writing, Visuals & Document Export

| Skill | Use it when… |
| --- | --- |
| [`ai-writing-rules`](skills/ai-writing-rules/SKILL.md) | Drafting, auditing, or de-slopping Chinese & English technical docs, PRs, prompts, and reports |
| [`chinese-pos-expression-audit`](skills/chinese-pos-expression-audit/SKILL.md) | Auditing Chinese prose precision using noun/verb/adjective/adverb grammatical pairing |
| [`presentation-style`](skills/presentation-style/SKILL.md) | Choosing between clear prose, diagrams, interactive demos, or narrated videos for human explanations |
| [`html-slide-deck`](skills/html-slide-deck/SKILL.md) | Generating self-contained 1280×720 HTML slide decks with speaker notes for syncs and tech talks |
| [`markdown-to-pdf`](skills/markdown-to-pdf/SKILL.md) | Exporting formal Chinese Markdown reports to publication-grade PDF (SimHei/SimSun/Times New Roman, 3-line tables) |
| [`document-to-markdown`](skills/document-to-markdown/SKILL.md) | Converting local Office, OpenDocument, RTF, EPUB, CSV, and text PDFs into Markdown via pinned AnyDoc |

### Research & Deep Learning

| Skill | Use it when… |
| --- | --- |
| [`research`](skills/research/SKILL.md) | Running quick fact-checks or cross-verified systematic technical/domain research |
| [`research-starter-kit`](skills/research-starter-kit/SKILL.md) | Navigating paper discovery, reading, problem framing, academic writing, and rebuttals |
| [`pytorch-patterns`](skills/pytorch-patterns/SKILL.md) | Structuring reproducible PyTorch models, data pipelines, training loops, and checkpoint recovery |

### Methodology & External Tools

| Skill / Guide | Use it when… |
| --- | --- |
| [`find-methodology`](skills/find-methodology/SKILL.md) | Unblocking stuck analysis by selecting and applying structured thinking frameworks |
| [External Skills (`EXTERNAL_SKILLS.md`)](EXTERNAL_SKILLS.md) | Installing upstream package-managed CLI/MCP skills (e.g., official **Chrome DevTools CLI/MCP** + SSH debugging) |

---

## Part of the Krual Agent Stack

| Project | Role |
| --- | --- |
| [**Agent Yard**](https://github.com/Krual-T/agent-yard) | Self-hosted browser workspace for local & SSH Codex sessions |
| [**OpenRelay**](https://github.com/Krual-T/OpenRelay) | Remote coding-agent control surface over Feishu threads |
| [**Mneme**](https://github.com/Krual-T/mneme) | Local-first Markdown + Git long-term memory via MCP |
| [**agent-rspill**](https://github.com/Krual-T/agent-rspill) | Rust output refinery & disk spiller that saves 70%+ agent context |
| **Krual-Skills** *(this repo)* | 15 composable `SKILL.md` workflows for Antigravity & Codex |
