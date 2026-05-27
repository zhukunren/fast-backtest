# Research 目录

本目录存放研究策略、参数搜索脚本、批量筛选脚本，以及仅服务于研究流程的辅助模块。

当前状态：独立研究子系统，不属于主回测运行时。仓库瘦身边界见 `docs/architecture/REPOSITORY_SLIM_BOUNDARY_2026-05-26.md`；新增研究脚本必须有可运行入口或明确归档位置，默认产物写入 `research/_runs/`。

约定：

- `research/` 不属于主回测运行时数据域
- 运行时行情/交易日历/MySQL 访问仍保留在 `data/`
- 新增实验脚本、扫描脚本优先放在 `research/`
- 共享 helper 优先放在 `research/common/`
- 长期保留的研究探针源码放在 `research/probes/`
- 新实验默认输出到 `research/_runs/`
- `research/` 可通过 `python -m research ...` 作为独立子系统入口运行
- `research/requirements.txt` 作为 research 子系统的单独依赖入口
- 顶层 `research/*.py` 只保留真实可运行入口或研究编排模块，不再保留策略 wrapper
- `research.strategies.*` 与 `research.searches.*` 是唯一真实实现路径

瘦身边界：

- 本轮不批量搬迁 `research/` 源码；当前目录里的多数文件是策略、搜索或批量筛选实现，不能仅凭文件数量判定为历史包袱。
- 新增顶层脚本必须能被 `python -m research list` 发现，或明确放入 `research/searches/`、`research/probes/`、`research/common/` 等子目录。
- 一次性实验源码若不再作为入口，应先形成候选清单，再移动到明确的归档位置；不要在没有依赖审计时批量删除。
- 所有研究运行产物默认写入 `research/_runs/`；不要把 CSV/JSON/Excel 等实验输出散落到仓库其他路径。

当前已迁入：

- 研究策略模块
- 参数搜索 / exhaustive scan / distinct scan 脚本
- `common/strategy_proxy.py`
- `common/style_common.py`
- `common/board_leader_common.py`
- `probes/` 下的研究探针源码

说明：

- 旧的 `data/_runs/` 已移除
- 旧的 probe runtime 运行产物已收口到 `research/_runs/`
- 以当前代码为准，新增研究流程只向 `research/_runs/` 写入产物
- `research/common/strategy_proxy.py` 负责研究域内部的路径/pyc 策略装配；主运行时 loader 不再承担函数式兼容
- `python -m research list` 现在只暴露真正定义 `main()` 的顶层入口，不会再枚举内部代理模块

Research layout:

- `research/strategies/` - strategy definition modules used for research iteration.
- `research/search_*.py` - retained search/batch-evaluation entry modules moved out of `tools/`.
- `research/searches/` - grouped batch-search packages and slot-search helpers.
- `research/probes/` - probe sources and probe-only artifacts.
- `research/common/` - shared helpers for research-only workflows.
- `research/_runs/` - runtime outputs for research jobs.
- `research/strategies/` - canonical research strategy definition modules.

统一入口：

```powershell
python -m research list
python -m research run search_broad_template_candidates
python -m research run search_focus_medium_frontier -- --help
```

依赖安装：

```powershell
pip install -r research/requirements.txt
```

Compatibility note:

- Top-level `research/search_*.py` search entries are now the real implementations; `tools/` no longer carries research-search code.
- `research/searches/slot_search_*` now resolves source strategies from stable modules, not from historical `_runs/.../strategies/*.py` snapshots.
