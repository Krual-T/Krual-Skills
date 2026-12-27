# Periodic Review v3

这个 Skill 通过四个节点把易逝活动留下可回查的工作现场，再把需要判断的材料交给 Gemini Neon (High) 和 Yard 可见会话：

```text
archive-day 23:30 ─┐
harvest-meetings ──┼─> activity_index / raw archive / meeting slice
bundle-prep / bundle-week ────────────┘ -> Yard 会话在会话内读取 bundle
bundle-month / bundle-year ───────────┘ -> 人工确认后写 Mneme
```

运行前配置 `feishu/身份/accounts.yaml`、`feishu/scope.yaml` 和 `sources/projects.json`。本目录的 systemd 文件只是模板，宿主安装和启用属于上线步骤。

会前包与周/月/年包都是零 Token、零嵌套的确定性产物。`prep-meeting` 和 `prep-week` 保留向后兼容，但用户可见会话与飞书日程提醒由 Agent Yard `Scheduled` / `Feishu Calendar` 负责；`systemd --user` 只运行 `archive` 与 `meetings` 两个后台采集器。

月度和年度归档必须经过交互会话确认，文档带 `type: Note`、`status: stable`、对应周期标题、上下文来源和 `conversation://` 来源，并显式传入 `--closed-by-user`。
