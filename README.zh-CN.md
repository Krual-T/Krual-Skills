<div align="center">

# Krual-Skills

**让编码 Agent 盲写会失败的测试、写出的中文不再像 AI，并直接交付带验收门槛的网页幻灯片与排版 PDF。**

原生适配 **Antigravity (AGY)** 与 **Codex**（纯 Markdown 技能同样可直接供 Claude Code / Gemini CLI 读取使用）。

[English](README.md) · [简体中文](README.zh-CN.md) · [外部上游技能指南](EXTERNAL_SKILLS.md)

<p>
  <img alt="17 个技能" src="https://img.shields.io/badge/Skills-17%20%E4%B8%AA%E6%A8%A1%E5%9D%97-064E3B?style=flat-square">
  <img alt="原生宿主" src="https://img.shields.io/badge/%E5%8E%9F%E7%94%9F%E5%AE%BF%E4%B8%BB-Antigravity%20%7C%20Codex-111827?style=flat-square">
  <img alt="内容形态" src="https://img.shields.io/badge/%E5%86%85%E5%AE%B9-%E8%84%9A%E6%9C%AC%20%2B%20%E6%B5%8B%E8%AF%95%20%2B%20%E6%96%B9%E6%B3%95%E8%AE%BA-111827?style=flat-square">
  <a href="LICENSE"><img alt="MIT License" src="https://img.shields.io/badge/License-MIT-111827?style=flat-square"></a>
</p>

<br />

<img src="assets/hero-stack.svg" alt="Krual-Skills 4 大领域 17 个可组合技能模块总览" width="100%" />

</div>

---

## 先看这 3 个王牌技能

这不是一堆泛泛的系统提示词合集。如果只想先挑三个上手，直接看这几个：

1. **双 Worktree 物理盲写测试协议 — [`write-tests`](skills/write-tests/SKILL.md)**  
   根治 AI “边写实现边放宽断言凑绿灯”的顽疾：把开发与测试物理隔离在两个 worktree（`<任务>-dev` 禁碰正式测试，`<任务>-test` 严格按规格并发盲写边界用例），最后做 `feat -> test` 汇合裁决 Red→Green；同时支持为仓库补齐 `tests/AGENTS.md` 测试契约。
2. **中英文去 AI 味 + 中文词性搭配精审 — [`ai-writing-rules`](skills/ai-writing-rules/SKILL.md) + [`chinese-pos-expression-audit`](skills/chinese-pos-expression-audit/SKILL.md)**  
   提供 `draft/prevent` / `detect` / `edit` 三模式写作与审校框架（含 `references/prompt-writing.md`），叠加中文名/动/形/副词性组合审查，专抓中文技术文稿和规范里的主谓动宾失配与修饰歧义。
3. **带脚本与验收门槛的可交付技能 — [`html-slide-deck`](skills/html-slide-deck/SKILL.md) 与 [`markdown-to-pdf`](skills/markdown-to-pdf/SKILL.md)**  
   自带 Python/Node 构建脚本、样式资产与自动化测试（`test_build_deck.py`、`test_export_pdf.py`）：一键生成 1280×720 自包含 HTML 演示稿与演讲备注，或按中文正式汇报规范导出 PDF（黑体标题、小四宋体、Times New Roman 与三线表）。

---

## 全部 17 个内置技能

### 工程与产品

| 技能 | 内含资产 | 适用场景 |
| --- | --- | --- |
| [`write-tests`](skills/write-tests/SKILL.md) | 方法论 + 核对清单 | 边界穿透测试设计、双 worktree 盲写隔离、`tests/AGENTS.md` 规范补齐 |
| [`write-dev-plan`](skills/write-dev-plan/SKILL.md) | 执行计划指南 | 跨模块改动、迁移和委派实施前的契约优先计划 |
| [`periodic-review`](skills/periodic-review/SKILL.md) | **Python 脚本 + Prompt + systemd 模板** | 配置驱动的本地归档、会议切片与周/月/年复盘上下文 |
| [`write-technical-design`](skills/write-technical-design/SKILL.md) | 模板 + 审阅样例 | 编写与审阅 HLD/LLD 功能技术设计、契约、异常并发与复用核查 |
| [`develop-dsh-plugins`](skills/develop-dsh-plugins/SKILL.md) | **Python 脚本** + 模板 + 参考 | 开发、校验、发布与回滚持久化 DSH/Cordis 插件包 |
| [`langfuse`](skills/langfuse/SKILL.md) | 13 篇运维与评测指南 | Langfuse 链路追踪、Prompt/数据集管理、评测与 CI/CD |
| [`product-management`](skills/product-management/SKILL.md) | 目录 + 子技能库 | 需求澄清、用户研究、PRD、优先级排序、路线图与市场分析 |

### 写作、可视化与文档导出

| 技能 | 内含资产 | 适用场景 |
| --- | --- | --- |
| [`ai-writing-rules`](skills/ai-writing-rules/SKILL.md) | 7 篇参考 + 评测用例 | 中英文技术文档、PR、Prompt 与汇报的起草、审计与最小去 AI 味改写 |
| [`chinese-pos-expression-audit`](skills/chinese-pos-expression-audit/SKILL.md) | 6 课语法净稿 | 按名/动/形/副组合模型精修说理文、规范与教程 |
| [`html-slide-deck`](skills/html-slide-deck/SKILL.md) | **Python 脚本 + 测试 + 资产** | 生成 1280×720 自包含 HTML 演示稿、演讲备注与构建验收门 |
| [`markdown-to-pdf`](skills/markdown-to-pdf/SKILL.md) | **Python/Node 脚本 + 测试 + CSS** | 按中文正式汇报版式导出 PDF（三线表、首行缩进、原版字体） |
| [`document-to-markdown`](skills/document-to-markdown/SKILL.md) | **Shell 脚本**（AnyDoc） | 本地 Office、ODF、RTF、EPUB、CSV 与文本 PDF 转 Markdown |
| [`presentation-style`](skills/presentation-style/SKILL.md) | 6 篇参考 + ISO 图示 | 面向人类解释复杂机制的四级选型（文字 → 图解 → 交互 → 视频） |

### 科研、深度学习与思考方法

| 技能 / 文档 | 内含资产 | 适用场景 |
| --- | --- | --- |
| [`research`](skills/research/SKILL.md) | 2 篇方法参考 | 事实查证与经过交叉检验的系统专题调研 |
| [`research-starter-kit`](skills/research-starter-kit/SKILL.md) | 导航指南 + 资产 | 找论文、读论文、研究问题构思、学术写作与 Rebuttal |
| [`pytorch-patterns`](skills/pytorch-patterns/SKILL.md) | 6 套工程参考目录 | 可复现 PyTorch 模型组织、数据管线、训练循环与断点恢复 |
| [`find-methodology`](skills/find-methodology/SKILL.md) | 13 种思考框架 | 用苏格拉底追问、第一性原理、钢人论证与最小实验打破分析卡壳 |
| [外部上游工具](EXTERNAL_SKILLS.md) | 上游 CLI 指南 | 官方包管理器维护的外部技能（如 **Chrome DevTools CLI/MCP** + SSH 调试） |

### 工作区初始化

| 包 | 内含资产 | 适用场景 |
| --- | --- | --- |
| [`workspace-bootstrap`](workspace-bootstrap/README.md) | Bootstrap CLI、通用模板与飞书权限清单 | 为新工作区生成幂等的规则、复盘配置和可选 Codex 护栏 |

---

## 按项目按需软链安装

克隆一次到本地共享路径，只把项目真用到的技能软链进 `.agents/skills/`，保持提示词精简且一次 `git pull` 全局更新：

```bash
git clone https://github.com/Krual-T/Krual-Skills.git ~/Projects/Krual-Skills

# 项目级接入（推荐）
mkdir -p .agents/skills
ln -s ~/Projects/Krual-Skills/skills/write-tests .agents/skills/write-tests
ln -s ~/Projects/Krual-Skills/skills/ai-writing-rules .agents/skills/ai-writing-rules
ln -s ~/Projects/Krual-Skills/skills/write-dev-plan .agents/skills/write-dev-plan
ln -s ~/Projects/Krual-Skills/skills/periodic-review .agents/skills/periodic-review
```

<details>
<summary>用户全局接入（<code>~/.agents/skills</code>）</summary>

```bash
mkdir -p ~/.agents/skills
ln -s ~/Projects/Krual-Skills/skills/ai-writing-rules ~/.agents/skills/ai-writing-rules
```

</details>

---

*属于 **Krual Agent Stack**：[Agent Yard](https://github.com/Krual-T/agent-yard) · [Mneme](https://github.com/Krual-T/mneme) · [agent-rspill](https://github.com/Krual-T/agent-rspill) · **Krual-Skills***
