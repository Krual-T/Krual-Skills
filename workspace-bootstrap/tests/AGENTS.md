# workspace-bootstrap 测试约定

通用测试设计、内部禁 Mock 铁律与独立测试协议遵循仓库内 `skills/write-tests/SKILL.md`；本文件只记录本目录事实。

1. **测试目录与层级映射**：`test_bootstrap.py` 覆盖 `bootstrap.py` 的 CLI、模板生成、软链、报告和 scope 清单契约；静态门禁检查放在同一文件。
2. **框架、运行命令与资源约束**：运行命令为 `python3 -m pytest -q workspace-bootstrap/tests`；每个场景在 `TemporaryDirectory` 中创建独立工作区，不触碰当前仓库配置。
3. **已有共享测试设施与工厂**：CLI 通过 `subprocess.run` 走真实脚本入口；报告统一使用 `--json` 解析；软链、文件字节和可执行位直接检查。
4. **允许与禁止的替身边界**：不 Mock bootstrap 内部实现；仅隔离外部进程环境和临时工作区，模板、配置和 JSON 通过真实文件系统验证。
5. **本目录高危坑点与环境红线**：`--dry-run` 必须零写入；无 `--force` 不得覆盖已有用户文件；静态扫描只检查公共目录并排除测试自身的断言串。
6. **本仓自带测试技能与治理脚本**：测试方法论见 `skills/write-tests/SKILL.md`；交付前只做 `python3 -m py_compile` 静态检查，不在测试树提前运行依赖开发实现的失败测试。
