<div align="center">

# Krual-Skills

**`SKILL.md` workflows that make coding agents blind-write failing tests, strip LLM slop from technical writing, and ship gate-verified slides and PDFs.**

Built natively for **Antigravity (AGY)** and **Codex** (pure-Markdown skills also work directly in Claude Code or Gemini CLI).

[English](README.md) · [简体中文](README.zh-CN.md) · [External CLI Skills](EXTERNAL_SKILLS.md)

<p>
  <img alt="17 Skills" src="https://img.shields.io/badge/Skills-17%20Modules-064E3B?style=flat-square">
  <img alt="Hosts" src="https://img.shields.io/badge/Native%20Hosts-Antigravity%20%7C%20Codex-111827?style=flat-square">
  <img alt="Backed" src="https://img.shields.io/badge/Includes-Scripts%2C%20Tests%20%26%20Specs-111827?style=flat-square">
  <a href="LICENSE"><img alt="MIT License" src="https://img.shields.io/badge/License-MIT-111827?style=flat-square"></a>
</p>

<br />

<img src="assets/hero-stack.svg" alt="Krual-Skills 17 standalone SKILL.md modules across four domains" width="100%" />

</div>

---

## Start With These 3 Flagship Skills

This repository is not a dump of one-line system prompts. If you only try three skills first, start here:

1. **Blind Dual-Worktree Testing — [`write-tests`](skills/write-tests/SKILL.md)**  
   Stops coding agents from cheating by loosening assertions to match buggy implementations. Enforces physical read/write isolation across two git worktrees (`<task>-dev` is forbidden from editing formal tests; `<task>-test` writes boundary-piercing failing tests blind from the spec), then merges `feat -> test` for Red→Green adjudication. Also scaffolds repository-level `tests/AGENTS.md` contracts.
2. **De-Slopping & Chinese Grammatical Precision — [`ai-writing-rules`](skills/ai-writing-rules/SKILL.md) + [`chinese-pos-expression-audit`](skills/chinese-pos-expression-audit/SKILL.md)**  
   A three-mode editorial framework (`draft/prevent`, `detect`, `edit`) for Chinese and English technical docs, PRs, prompts (`references/prompt-writing.md`), and reports — paired with a part-of-speech (noun/verb/adjective/adverb) pairing audit that catches subtle ambiguity in Chinese technical prose.
3. **Executable-Backed Deliverables — [`html-slide-deck`](skills/html-slide-deck/SKILL.md) & [`markdown-to-pdf`](skills/markdown-to-pdf/SKILL.md)**  
   Ship real Python/Node scripts, templates, fonts, and automated tests (`test_build_deck.py`, `test_export_pdf.py`), not just prose instructions: build self-contained 1280×720 HTML slide decks with speaker notes and acceptance gates, or export formal Chinese reports to publication-grade PDF (SimHei / SimSun / Times New Roman + three-line tables).

---

## All 17 Skills

### Engineering & Product

| Skill | Contains | When to use |
| --- | --- | --- |
| [`write-tests`](skills/write-tests/SKILL.md) | Methodology + Checklists | Spec-driven boundary tests, dual-worktree dev/test blind isolation, `tests/AGENTS.md` setup |
| [`write-dev-plan`](skills/write-dev-plan/SKILL.md) | Execution-plan guide | Contract-first plans for cross-module changes, migrations, and delegated work |
| [`periodic-review`](skills/periodic-review/SKILL.md) | **Python scripts + prompts + systemd templates** | Config-driven local review archiving, meeting slices, and weekly/monthly/yearly bundles |
| [`write-technical-design`](skills/write-technical-design/SKILL.md) | Template + Validation Cases | Writing or reviewing HLD/LLD technical specs, contracts, failure states, and reuse checks |
| [`develop-dsh-plugins`](skills/develop-dsh-plugins/SKILL.md) | **Python Scripts** + Templates + Refs | Developing, verifying, promoting, and rolling back persistent DSH/Cordis plugin packages |
| [`langfuse`](skills/langfuse/SKILL.md) | 13 Operational Refs | Tracing, prompt/dataset management, LLM-as-a-judge evals, and CI/CD in Langfuse |
| [`product-management`](skills/product-management/SKILL.md) | Catalog + Sub-skill Library | Product discovery, user research, PRDs, prioritization, roadmaps, and market analysis |

### Writing, Visuals & Document Export

| Skill | Contains | When to use |
| --- | --- | --- |
| [`ai-writing-rules`](skills/ai-writing-rules/SKILL.md) | 7 Refs + Eval Cases | Drafting, auditing, or de-slopping CN/EN technical docs, PRs, prompts, and reports |
| [`chinese-pos-expression-audit`](skills/chinese-pos-expression-audit/SKILL.md) | 6 Grammar Modules | Auditing Chinese prose precision via noun/verb/adjective/adverb pairing rules |
| [`html-slide-deck`](skills/html-slide-deck/SKILL.md) | **Python Scripts + Tests + Assets** | Generating 1280×720 self-contained HTML decks with speaker notes and builder gates |
| [`markdown-to-pdf`](skills/markdown-to-pdf/SKILL.md) | **Python/Node Scripts + Tests + CSS** | Exporting formal Chinese Markdown reports to publication-grade PDF with three-line tables |
| [`document-to-markdown`](skills/document-to-markdown/SKILL.md) | **Shell Scripts** (AnyDoc) | Converting local Office, ODF, RTF, EPUB, CSV, and text PDFs into Markdown |
| [`presentation-style`](skills/presentation-style/SKILL.md) | 6 Refs + ISO SVG Assets | Choosing and building 4-level human explanations (prose → diagram → interactive → video) |

### Research, Deep Learning & Methodology

| Skill / Guide | Contains | When to use |
| --- | --- | --- |
| [`research`](skills/research/SKILL.md) | 2 Method Refs | Fast fact-checking or cross-verified systematic domain research |
| [`research-starter-kit`](skills/research-starter-kit/SKILL.md) | Entry Guide + Assets | Paper discovery, reading, problem framing, academic writing, and rebuttals |
| [`pytorch-patterns`](skills/pytorch-patterns/SKILL.md) | 6 Engineering Ref Suites | Reproducible PyTorch models, data pipelines, training loops, and checkpoint recovery |
| [`find-methodology`](skills/find-methodology/SKILL.md) | 13 Thinking Frameworks | Unblocking analysis with Socratic inquiry, first principles, steelmanning, or minimum experiments |
| [External Skills](EXTERNAL_SKILLS.md) | Upstream CLI Guide | Package-manager-installed tools & skills (official **Chrome DevTools CLI/MCP** + SSH debugging) |

### Workspace setup

| Package | Contains | When to use |
| --- | --- | --- |
| [`workspace-bootstrap`](workspace-bootstrap/README.md) | Bootstrap CLI, templates, and Feishu scope manifest | Create a new workspace shell with idempotent rules, review config, and optional Codex guards |

---

## Install Only What a Project Needs

Clone once to a shared path, then symlink individual skills so you keep workspace prompts lean and update every repo with one `git pull`:

```bash
git clone https://github.com/Krual-T/Krual-Skills.git ~/Projects/Krual-Skills

# Project-local (recommended)
mkdir -p .agents/skills
ln -s ~/Projects/Krual-Skills/skills/write-tests .agents/skills/write-tests
ln -s ~/Projects/Krual-Skills/skills/ai-writing-rules .agents/skills/ai-writing-rules
ln -s ~/Projects/Krual-Skills/skills/write-dev-plan .agents/skills/write-dev-plan
ln -s ~/Projects/Krual-Skills/skills/periodic-review .agents/skills/periodic-review
```

<details>
<summary>Global install (<code>~/.agents/skills</code>)</summary>

```bash
mkdir -p ~/.agents/skills
ln -s ~/Projects/Krual-Skills/skills/ai-writing-rules ~/.agents/skills/ai-writing-rules
```

</details>

---

*Part of **Krual Agent Stack**: [Agent Yard](https://github.com/Krual-T/agent-yard) · [Mneme](https://github.com/Krual-T/mneme) · [agent-rspill](https://github.com/Krual-T/agent-rspill) · **Krual-Skills***
