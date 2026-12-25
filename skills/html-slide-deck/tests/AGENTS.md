# html-slide-deck 测试约定

通用测试设计、内部禁 Mock 铁律与开发/测试并发读写分离协议遵循 `write-tests` Skill；本文件只记录本目录事实。

1. **测试目录与层级映射**：`test_build_deck.py` 同时覆盖 `scripts/build_deck.py` 的纯函数入口和 CLI 合同。
2. **框架、运行命令与资源约束**：运行命令为 `python3 -m unittest discover -s /home/Shaokun.Tang/Projects/Krual-Skills/worktrees/html-slide-deck/skills/html-slide-deck/tests`；仅使用标准库、临时 JSON 和临时输出文件。
3. **已有共享测试设施与工厂**：当前 skill 没有共享夹具；测试通过 `importlib.util` 加载脚本，并用 `TemporaryDirectory` 隔离 CLI 输入输出。
4. **允许与禁止的替身边界**：渲染器和模板逻辑走真实实现；不连接网络、不注入 CDN、不 Mock 内部渲染函数。
5. **本仓高危坑点与环境红线**：输出必须是单文件自包含 HTML，禁止真实凭据、外链资源和对易变自然语言说明文案的快照断言。
6. **本仓自带测试技能与治理脚本**：测试规范见 `/home/Shaokun.Tang/Projects/Krual-Skills/skills/write-tests/SKILL.md`；本目录无额外测试技能或治理脚本。
