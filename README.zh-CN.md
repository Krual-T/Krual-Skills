<div align="center">

# Krual-Skills

**面向 Antigravity (AGY) 与 Codex 的 15 个实战 `SKILL.md` 技能库：克隆一次，按项目软链，零冗余污染上下文。**

[English](README.md) · [简体中文](README.zh-CN.md) · [外部上游技能指南](EXTERNAL_SKILLS.md)

<p>
  <img alt="15 Skills" src="https://img.shields.io/badge/Skills-15%20%E4%B8%AA%E7%8B%AC%E7%AB%8B%E6%A8%A1%E5%9D%97-064E3B?style=flat-square">
  <img alt="Hosts" src="https://img.shields.io/badge/Hosts-Antigravity%20%7C%20Codex-111827?style=flat-square">
  <img alt="Install" src="https://img.shields.io/badge/Install-%E6%8C%89%E9%9C%80%E8%BD%AF%E9%93%BE-111827?style=flat-square">
</p>

<br />

<img src="assets/hero-stack.svg" alt="Krual-Skills 4 大领域 15 个可组合技能模块总览" width="100%" />

</div>

---

## 为什么采用“按需软链”？

把几十个无关技能一股脑塞进所有项目，既拖慢提示词解析又容易误触发。`skills/` 下的每个子目录都是自包含的 `SKILL.md` 模块：

- **上下文克制**：每个仓库只挂自己真正需要的 2–4 个技能。
- **一次更新，全局生效**：在本地仓库执行一次 `git pull`，所有软链项目同步获得改进，不再四处复制粘贴。
- **外部工具不乱 vendor**：由官方包管理器维护的上游工具与技能（如 Chrome DevTools CLI/MCP）单独收录在 [EXTERNAL_SKILLS.md](EXTERNAL_SKILLS.md)。

---

## 30 秒快速接入

### 1. 克隆到本地共享目录

```bash
git clone https://github.com/Krual-T/Krual-Skills.git ~/Projects/Krual-Skills
```

### 2. 按需软链到目标工作区

```bash
# 项目级接入（推荐：仅对当前仓库生效）
mkdir -p .agents/skills
ln -s ~/Projects/Krual-Skills/skills/write-technical-design .agents/skills/write-technical-design
ln -s ~/Projects/Krual-Skills/skills/write-tests .agents/skills/write-tests
```

<details>
<summary>全局接入，或直接让 AI Agent 帮你软链</summary>

```bash
# 用户全局目录（对所有工作区生效）
mkdir -p ~/.agents/skills
ln -s ~/Projects/Krual-Skills/skills/ai-writing-rules ~/.agents/skills/ai-writing-rules
```

也可以直接发给 Codex / Antigravity：

```text
请将 https://github.com/Krual-T/Krual-Skills 克隆到 ~/Projects/Krual-Skills，并把 `write-technical-design` 和 `write-tests` 软链到当前项目的 `.agents/skills/` 下。
```

</details>

---

## 全部 15 个内置技能

### 工程与产品

| 技能 | 适用场景 |
| --- | --- |
| [`write-technical-design`](skills/write-technical-design/SKILL.md) | 编写与审阅 HLD/LLD 功能技术设计、接口契约、异常状态与复用核查 |
| [`write-tests`](skills/write-tests/SKILL.md) | 边界穿透测试设计、双 worktree 开发/测试物理隔离，以及补齐 `tests/AGENTS.md` |
| [`product-management`](skills/product-management/SKILL.md) | 需求澄清、用户研究、PRD、优先级排序、路线图与市场分析入口 |
| [`langfuse`](skills/langfuse/SKILL.md) | Langfuse 链路追踪、Prompt/数据集管理与 AI 评测工作流 |
| [`develop-dsh-plugins`](skills/develop-dsh-plugins/SKILL.md) | 开发、测试、安装、升级与回滚持久化 DSH/Cordis 插件包 |

### 写作、可视化与文档导出

| 技能 | 适用场景 |
| --- | --- |
| [`ai-writing-rules`](skills/ai-writing-rules/SKILL.md) | 中英文技术文档、PR、Prompt 与汇报的起草、质量审计与去 AI 味最小改写 |
| [`chinese-pos-expression-audit`](skills/chinese-pos-expression-audit/SKILL.md) | 用名词/动词/形容词/副词组合模型打磨说理文、规范与教程精度 |
| [`presentation-style`](skills/presentation-style/SKILL.md) | 面向人类解释复杂机制时，在清晰文字、图解、交互演示与讲解视频间选型与制作 |
| [`html-slide-deck`](skills/html-slide-deck/SKILL.md) | 生成 1280×720 自包含 HTML 演示稿与演讲备注（适配同步会与技术分享） |
| [`markdown-to-pdf`](skills/markdown-to-pdf/SKILL.md) | 按中文正式汇报格式导出 PDF（黑体标题、小四宋体正文、Times New Roman、三线表） |
| [`document-to-markdown`](skills/document-to-markdown/SKILL.md) | 通过固定版本 AnyDoc 将 Office、ODF、RTF、EPUB、CSV 与文本 PDF 转为 Markdown |

### 科研与深度学习

| 技能 | 适用场景 |
| --- | --- |
| [`research`](skills/research/SKILL.md) | 事实查证与经过交叉检验的系统专题调研 |
| [`research-starter-kit`](skills/research-starter-kit/SKILL.md) | 找论文、读论文、研究问题构思、学术写作与 Rebuttal 指南 |
| [`pytorch-patterns`](skills/pytorch-patterns/SKILL.md) | 可复现的 PyTorch 模型组织、数据管线、训练循环与断点恢复规范 |

### 思考方法与外部上游工具

| 技能 / 文档 | 适用场景 |
| --- | --- |
| [`find-methodology`](skills/find-methodology/SKILL.md) | 分析卡壳或复杂探索时选择并应用结构化思考方法 |
| [外部上游工具 (`EXTERNAL_SKILLS.md`)](EXTERNAL_SKILLS.md) | 通过官方包管理器安装上游 CLI/MCP 技能（如 **Chrome DevTools CLI/MCP** 与 SSH 远程调试） |

---

## Krual Agent Stack 生态

| 项目 | 定位 |
| --- | --- |
| [**Agent Yard**](https://github.com/Krual-T/agent-yard) | 自托管 Codex 浏览器工作台（本机 + SSH、文件预览、定时任务） |
| [**OpenRelay**](https://github.com/Krual-T/OpenRelay) | 把本地 Codex 真实会话按目录接进飞书线程 |
| [**Mneme**](https://github.com/Krual-T/mneme) | 本地优先的纯 Markdown + Git 长期记忆系统（MCP） |
| [**agent-rspill**](https://github.com/Krual-T/agent-rspill) | Rust 输出精炼与落盘工具，节省 70%+ Agent 上下文 |
| **Krual-Skills** *(本仓库)* | 15 个可按需软链的 `SKILL.md` 工程/科研/写作技能库 |
