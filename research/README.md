# Research 目录

本目录存放研究策略、参数搜索脚本、批量筛选脚本，以及仅服务于研究流程的辅助模块。

约定：

- `research/` 不属于主回测运行时数据域
- 运行时行情/交易日历/MySQL 访问仍保留在 `data/`
- 新增实验脚本、扫描脚本优先放在 `research/`
- 共享 helper 优先放在 `research/common/`
- 新实验默认输出到 `research/_runs/`

当前已迁入：

- 研究策略模块
- 参数搜索 / exhaustive scan / distinct scan 脚本
- `common/strategy_proxy.py`
- `common/style_common.py`
- `common/shared_price_cache.py`
- `common/board_leader_common.py`

说明：

- 旧的 `data/_runs/` 已移除
- 以当前代码为准，新增研究流程只向 `research/_runs/` 写入产物
- `research/common/strategy_proxy.py` 负责研究域内部的路径/pyc 策略装配；主运行时 loader 不再承担函数式兼容

