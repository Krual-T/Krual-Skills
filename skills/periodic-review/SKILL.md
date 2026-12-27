---
name: periodic-review
description: 运行 workspace 的双环周期复盘：确定性归档、会议切片、会前准备和周六交互复盘。
---

# 周期复盘

先读工作区 `AGENTS.md`、`review.config.yaml` 和 `sources/projects.json`，确认本次信源范围。把确定性归档和模型会话分成两层：归档保留可回查原件与结构索引，模型只处理已取得的正文和索引。

- **归档**：`run_codex_automation.sh archive-day [YYYY-MM-DD]` 写当天 `activity_index.json`，必要时附快照。
- **会议切片**：`run_codex_automation.sh harvest-meetings [ISO]` 回扫近 72 小时，正文齐备才调用 Gemini，结果写入 `data/meeting_review/`。
- **会前上下文**：`run_codex_automation.sh bundle-prep --now ISO --event-title ... --event-start ... --event-end ... --event-url ... --organizer ...` 只写确定性 bundle，不创建嵌套会话；需要兼容旧流程时使用同样支持 `--event-*` 参数的 `prep-meeting`。
- **周复盘**：`bundle-week [--cutoff ISO]` 生成带 `mneme_health` 的 `baseline_or_context.json`；交互会话确认后再运行 `show-week`、`plan-mneme-week`、`publish-week` 完成周页。
- **月/年复盘**：`bundle-month [--month YYYY-MM]` / `bundle-year [--year YYYY]` 生成带月度或年度 `mneme_health` 的可回查上下文；人工确认并带 `--closed-by-user` 后，分别用 `plan-mneme-month` / `publish-month` 和 `plan-mneme-year` / `publish-year` 归档。

周报上半场使用 `build_work_weekly_bundle()` 的 work 数据；个人互动只以摘要元数据进入下半场。跨期分析按 `references/review-guide.md` 写出变化、机制、证据和验证动作。HTML 演示稿沿用 `skills/html-slide-deck/SKILL.md`。

用户可见会话和日程提醒统一由 Agent Yard `Scheduled` 与 `Feishu Calendar` 驱动。`systemd --user` 只运行 `archive` 与 `meetings` 两个零会话后台采集器。

## Mneme 健康传感器

`mneme_health.py` 是零 LLM、零写入的确定性扫描器。它只读取 `memory/` 和 `tmp/`，把页面时间、链接图、生命周期字段与临时产物整理成上下文中的 `mneme_health`：

- 周包报告本周经历页、同步到常青页的增量、`recent.md` 小节、过期页和开放草稿，服务于“增量升格”和近期入口维护。
- 月包报告超长语义页、活跃孤岛、8 页轮换抽检和过期 `tmp/` 直接子项；轮换样本只带页头元数据与前三级标题，并跳过 `semantic/entities/life/`。
- 年包报告库内活跃/停用计数、休眠项目、核心身份与方法页，并复用超长页、孤岛页、过期页和草稿清单。

传感器输出是复盘候选，不是记忆变更命令。复盘会话依据 `references/` 中的周、月、年主提示词逐项核对来源，{{owner_name}}确认后才执行 `mneme_save_pages`、`plan-mneme-*` 或 `publish-*`。四级遗忘依次处理 `recent.md` 移出、归档、`status: deprecated` 停用和彻底清除前的引用核对；夜间 `archive-day` 仍保持确定性归档与零 Token。
