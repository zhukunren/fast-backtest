# Project 9-Score Readiness

**更新日期**: 2026-06-02

9 分目标不是继续扩大系统，而是把主项目收敛成清晰、快、可验证的小系统。

## 已完成的关键边界

- 主项目只保留 V1 引擎。
- V2 只在 `projects/engine_v2/` 独立维护，不侵入主项目配置、CLI、Web 或策略 loader。
- 研究实验目录已从主项目移除。
- Web 子系统收缩为策略库。
- `core/` 不再承载市场规则、状态机、根级缓存兼容入口或 reset registry。
- 缓存实现集中在 `core.caching`，生命周期显式。
- 进程级 reset 集中在 `runtime_lifecycle`，只用于遗留状态和测试隔离。
- 交易状态机位于 `backtest.trade_state_machine`。
- 市场规则和策略 guardrails 位于 `trading/`。

## 当前验收矩阵

```powershell
python -m pytest tests/test_import_boundaries.py tests/test_runtime_cache_boundaries.py tests/test_runtime_artifact_boundaries.py tests/test_documentation_contracts.py -q
python -m pytest tests/test_backtest_session_service.py tests/test_web_execution.py web/tests/test_library_regressions.py -q
python tests/test_offline_smoke.py
python tools/perf_smoke.py
python tools/hotpath_smoke.py
python tools/check_topn_slice.py --date 2025-05-16 --top 10
```

## 性能预算

- 每次代码或架构修改必须跑 `python tools/perf_smoke.py`。
- 触及缓存、状态机、行情切片、panel、批量调度、净值、Web 导出时追加 `python tools/hotpath_smoke.py`。
- 长窗口真实回测应使用 `tools/profile_backtest.py` 和 `tools/performance_budget.py` 留结构化证据。

## 剩余风险

- 历史文档和 archive 仍可能保留旧术语；active 文档不再引用它们作为当前事实。
- 真实数据长窗口验收还主要依赖人工触发，后续应进夜间任务。
- `projects/engine_v2/` 后续迁出仓库前，应继续保持不引用主项目包。
