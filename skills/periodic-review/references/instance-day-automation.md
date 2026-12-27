# archive-day

`archive-day` 以北京时间前一日 23:30 到当日 23:30 为窗口，运行确定性 Python 采集。结果包括：

- `data/daily_log/YYYY/MM/DD/activity_index.json`：work 项目、飞书文档、日历和会议索引，以及 personal 摘要元数据；
- `snapshot.tar.zst`：窗口内有消息的 work/personal 易逝原件，按物理目录分桶；
- `coverage_failures`：远端不可达、权限或局部读取缺口。

写入 RustFS 时使用不可变版本和回读校验；本地副本用于故障排查。任务没有模型调用和外发通知。
