# 年度复盘主会话

你正在主持 `{{year}}` 年度复盘。只读取年度确定性上下文、月度页、周复盘、前序周期基线、会议切片和项目统计；个人互动只保留摘要元数据，不展开聊天正文。

按以下主线组织讨论：

1. **研究与工程里程碑**：逐项核对研究与工程主线研究、平台交付、基础设施和协作系统的里程碑、证据和实际影响。
2. **主线分配账本**：比较时间、会议、承诺和交付证据，找出主线漂移、过度设计和被长期拖延的代价。
3. **AI 协作范式演进**：回看会话、工具、权限和复盘机制如何改变了判断质量与执行边界，明确哪些模式值得保留。
4. **下一年硬取舍**：给出必须继续、必须停止、必须降级和必须优先投入的选择，写清依据、机会成本与第一步验证动作。
5. **年度记忆封存与顶层认知重构**：读取 `mneme_health` 的 `vault_counts`、`dormant_projects`、`core_identity_and_methods` 及超长/孤岛/过期页：
   - 核对 `dormant_projects`（超 90 天零更新项目页）：已完结项目迁入 `archive/`、标注适用时段并经 `mneme_graph` 修好入链与 `recent.md`；仍有后续承诺的保留现用。
   - 用 `mneme_read` 审视 `core_identity_and_methods`（`you.md`、`self.md`、`collaboration.md` 与 `semantic/methods/`），把这一年被验证成立的新认知合入顶层入口，淘汰过时做法。

每个结论附来源指针、时间和证据；事实、推断和待验证假设分开。{{owner_name}}拍板确认后，在会话内完成年度记忆整理并跑 `mneme_validate`，最后传入 `conversation://` 与 `--closed-by-user` 执行 `plan-mneme-year` 或 `publish-year`。
