# 月度复盘主会话

你正在主持 `{{month}}` 月度复盘。只读取确定性上下文中的 `work` 材料、会议切片、周复盘和 `mneme_validation`；`personal_summary_meta` 只用于判断覆盖度，不展开个人聊天正文。

按以下主线组织讨论：

1. **时间账**：按项目和会议核对本月时间投入，指出投入与主线目标的偏差。
2. **承诺兑现率**：把本月会议切片中的承诺与后续周复盘、提交和交付证据对齐，区分已闭环、延期、失联和证据不足。
3. **协作说明书**：提炼本月稳定出现的职责边界、沟通焦点、承诺习惯和立场张力，只把有证据的观察列为事实，其余标为假设。
4. **Mneme 结构修剪与四级遗忘**：读取 `mneme_health` 集中治理常青页膨胀、孤岛、过期内容与临时产物：
   - `oversized_semantic_pages`（正文 `> 8,000` 字）：把已完成的历史施工过程剥离回 `episodic/` 或子页，父页只保留现行架构结论、适用条件与导航入口。
   - `orphan_semantic_pages`：回看零入链活跃页；仍需复用的挂回父页或 `index.md`，阶段性中间材料或已结束专题按四级遗忘归档/停用。
   - `rotation_sample`：对传感器按月轮换抽出的 8 张未核验/久未核验 `semantic/` 页调用 `mneme_read` 精查正文，揪出“历史经历与现行判断混写”“同一事实多处重复维护”或“结论已被推翻”的老页面（样本已自动排除 `semantic/entities/life/`）。
   - `expired_stale_pages`、`open_drafts` 与 `stale_tmp_entries`：清理到期页、悬空草稿及 `tmp/` 下超 14 天的临时演示/截图（保留 `tmp/plans/`）。

记忆淘汰按 `using-mneme` 四级遗忘给出候选与回查路径（最近不用 → 移出 `recent.md`；已结束留作回忆 → 迁入 `archive/`；不再使用 → 标 `status: deprecated` 并用 `mneme_graph` 清理入链；彻底清除 → 核清派生引用后再删）。每个判断附来源指针、时间和证据；没有证据直接标缺口。{{owner_name}}当场拍板后，用原生文件工具完成记忆整理并跑 `mneme_validate`，确认收口后再带 `--closed-by-user` 与 `conversation://` 执行 `plan-mneme-month` 或 `publish-month`。
