# periodic-review 测试约定

通用测试设计、内部禁 Mock 铁律与独立测试协议遵循仓库内 `skills/write-tests/SKILL.md`；本文件只记录本目录事实。

1. **测试目录与层级映射**：`test_*.py` 使用 `unittest.TestCase`；采集器、会议切片、复盘编排、模型边界、配置契约和隐私防火墙按文件分组。`fake_storage.py` 只提供对象存储进程外边界替身。
2. **框架、运行命令与资源约束**：整组命令为 `python3 -m pytest -q skills/periodic-review/tests`；测试只使用临时目录、内存对象和仓库内公共脚本，不连接真实飞书、Gemini、Yard 或 RustFS。
3. **已有共享测试设施与工厂**：模块从 `skills/periodic-review` 根目录按路径加载；文件系统夹具统一使用 `TemporaryDirectory`；需要对象存储时复用 `fake_storage.py` 的版本化 `FakeS3`。
4. **允许与禁止的替身边界**：只在 Lark、Yard、Gemini、对象存储和 HTTP 等进程外边界使用替身；`review_sources`、`review_cycle`、`config_loader`、解析器和归并逻辑必须走真实实现。
5. **本目录高危坑点与环境红线**：不得使用真实凭据、私人聊天原文或生产记忆库；会议验收必须验证 `memory/semantic/entities/people/` 字节与 `mtime` 不变；所有测试数据必须落在临时目录，不能改变共享服务状态。
6. **本仓自带测试技能与治理脚本**：测试方法论见 `skills/write-tests/SKILL.md`；本目录没有额外测试技能或治理脚本。交付前只做语法/编译静态检查，不在测试树提前运行依赖开发实现的失败测试。
