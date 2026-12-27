# 双环调度

## harvest-meetings

每天 12:30、15:30、18:30、21:30 扫描近 72 小时会议。VC note、共享文档和个人妙记逐字稿合并为 `MeetingUnit`；源指纹升级才重新调用 Gemini，结果写 `slice.json` 与 `slice.md`。正文延迟时保留 `pending_artifacts`，超过三小时无正文则按会议 ID 幂等提醒补传。法定节假日没有有效正文的循环会议记为 `holiday_no_artifacts`，不发催办。

## prep-meeting

历史入口 `prep-meeting` 仍可构造 work 增量并创建 Yard 会话，也接受 `--event-title`、`--event-start`、`--event-end`、`--event-url`、`--organizer`。新日程由 Agent Yard `Feishu Calendar` 决定提醒和会话，使用 `bundle-prep` 时只写 `data/meeting_review/prep-YYYY-MM-DD/bundle.json`，不在 workspace 内嵌套创建线程。

## prep-week

周六 20:30 构造最近七天的 work 周数据和会议切片，个人互动只以摘要元数据附在下半场。`bundle-week` 只写 `baseline_or_context.json`，由 Yard 会话读取；`prep-week` 保留旧的会话创建和提醒兼容路径。{{owner_name}}确认收尾后再写周页、月页和年页。

`systemd --user` 只运行 `archive` 与 `meetings` 两个零会话后台采集器；用户可见会话与日程提醒统一由 Agent Yard `Scheduled` 和 `Feishu Calendar` 驱动。
