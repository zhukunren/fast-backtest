# 项目结构详细分析 - 2026-05-31

本文是 `docs/architecture/PROJECT_STRUCTURE_REVIEW_2026-05-31.md` 的已核验详细说明。

本文不替代 `docs/architecture/CURRENT_ARCHITECTURE.md`。当前架构事实仍以
`CURRENT_ARCHITECTURE.md` 为准；本文只记录 2026-05-31 结构审查中哪些结论成立、
哪些结论经代码核查后需要修正，以及哪些重构项因风险较高暂缓执行。

## 核验摘要

原始结构审查报告“部分正确”。

成立的结论：

- `engine_batch.py` 仍是较大的编排模块，可以继续按职责拆分。本轮已先拆出
  panel 信号结果组装 helper。
- 日期归一化逻辑确实在多个框架路径中重复出现。本轮已通过复用
  `core.invariants.ensure_trade_date_normalized()` 做了部分收敛。
- `core/` 中存在若干跨层公共契约，后续仍需要持续关注边界。

已修正的结论：

- 原报告提到的静态循环依赖
  `core.strategy_runtime -> backtest.engine_one_stock` 当前并不存在。
  `core.strategy_runtime` 通过 `importlib` 动态加载
  `strategies.strategy_loader`，没有静态导入 `backtest`。
- 原报告中 `data/data_loader.py:load_stock_data(...)` 按
  `mysql/local/tushare` 分支硬编码的例子不符合当前代码。当前数据源选择复杂度主要集中在
  `data/market_panel.py`、panel/parquet/summary table 快路径与 fallback 逻辑。
- 原报告中的部分行数已经过时。
- 将 `core.strategy_*` 和 `core.execution_policy` 作为 P0 立即移动并不合适。
  这些模块当前是 app、backtest、tools、tests 共同使用的公共契约，迁移前必须有兼容层、
  import-boundary 证明和回滚方案。

## 当前结构优点

### 分层入口仍然清晰

当前实际运行链路可简化为：

```text
main.py / app session service
-> backtest session engine selector
-> backtest V1 runner 或 Engine V2 session runner
-> signal / allocation / broker / netvalue / evaluation helpers
-> core contracts and utility helpers
-> data readers and panel cache paths
```

这条链路基本保持了应用编排在上、回测业务在中、公共契约和工具在下的分层关系。
执行策略、策略元数据、schema 常量、runtime reset、验证工具等公共能力集中在 `core/`。

### 策略插件面是真实有效的

策略插件机制当前仍在使用：

```text
strategies/base.py
strategies/strategy_loader.py
strategies/builtin/
strategies/custom/
strategies/generated/
strategies/templates/
```

loader 支持 V1 的 `class Strategy(BaseStrategy)` 模块，也支持 V2-native 策略模块。
这是有效的扩展点，不能在没有兼容计划的情况下随意移动。

### 测试是结构调整的主要护栏

仓库有较广的测试覆盖，尤其是 import-boundary 相关测试。未来任何 `core/`、`backtest/`、
`app/` 模块迁移，都应先用这些测试证明边界没有被破坏。

## 已纠正的问题分析

### 大型编排模块

`backtest/engine_batch.py` 曾接近千行。这个问题成立，但不适合一次性重写。
本轮已先将 panel 级 `build_panel_signals(panel)` 结果组装逻辑拆到
`backtest/engine_batch_panel.py`，并把批量结果收集、skip 诊断、T+1 汇总、
profile 明细日志与 `BatchBacktestResult` 构造拆到
`backtest/engine_batch_collect.py`。`run_backtest_all_stocks(...)` 公开门面保持不变。

拆分后当前大致行数：

- `backtest/engine_batch.py`：约 628 行；
- `backtest/engine_batch_panel.py`：约 299 行。
- `backtest/engine_batch_collect.py`：约 156 行。

后续更安全的拆分候选：

- panel 预加载和 fallback；
- batch 调度和 backend 选择；
- `BatchBacktestResult` 构造。

拆分时应保留 `run_backtest_all_stocks(...)` 作为公开门面，直到内部调用全部迁移完成。

`backtest/allocation/allocator.py` 当前约 977 行，也可以作为后续拆分候选，但本轮未处理。

### `core/` 边界

`core/` 边界偏宽这个方向判断成立，但原报告给出的移动清单过于激进。

当前事实：

- `core.strategy_spec` 和 `core.execution_policy` 是公共契约，被 app、backtest、tools、
  tests 广泛引用。
- `core.strategy_runtime` 没有静态 `backtest` 导入，只动态加载策略 loader。
- `core.shared_price_cache` 有一个 fallback 读取路径会延迟导入 data 层能力；这是需要关注的边界，
  但不是原报告所说的 `core <-> backtest` 静态循环。
- 2026-06-01 后，`core.shared_price_cache` 已删除 MySQL 构建入口；该能力移至
  `data.shared_price_cache.build_shared_price_frame_cache_from_mysql(...)`。
  `core.market_timing` 也不再动态导入 `data` 或 `config`，仅保留择时对齐、缓存类型与纯计算辅助。

建议姿态：

- 不在没有兼容层和 import-boundary 测试的情况下移动公共 `core.*` 模块。
- 优先在现有模块内部收窄 helper，而不是先搬目录。
- 未来任何迁移都应以 `tests/test_import_boundaries.py` 为护栏。
- 新代码不得在 `core/` 内新增对 `data` 的静态或动态依赖；数据读取应放在 `data/`
  或更高层 orchestration 中。

本轮已把 `tests/test_import_boundaries.py` 从部分单点断言扩展为扫描式边界约束：

- `core/` 不允许静态导入 `app`、`ai`、`backtest`、`web`；
- `data/` 不允许静态导入 `strategies`；
- `backtest`、`data`、`strategies` 不允许依赖应用入口层 `app`、`ai`、`web`。

### 日期归一化重复

这个问题成立，并且本轮已经完成部分修复。

已完成：

- 在 portfolio signals、TopN segments、allocation extraction、broker runner、slot broker、
  netvalue merge/positions、evaluation helpers、diagnostics、market timing、shared price cache、
  board cache、dataframe utilities 等框架路径中复用
  `core.invariants.ensure_trade_date_normalized()`。

有意保留：

- `errors="coerce"` 的容错解析/过滤路径；
- `core.invariants`、`core.price_frame_cache` 等底层 helper 自身实现；
- net-value simulator 使用的事件日期字符串数组；
- generated/custom strategy 代码。

这符合当前维护窗口的风险边界。

### 数据源抽象

原报告的数据源硬编码例子不准确。当前真实的数据源复杂度主要集中在：

- `data/market_panel.py` 的 source selection：`auto`、parquet、summary table；
- 本地/panel cache manifest 校验；
- panel 读取失败后回退到旧 OHLCV 路径。

未来可以考虑数据源抽象，但应围绕真实的 panel/parquet/summary-table 代码路径设计，
而不是围绕不存在的 `load_stock_data(...)` 示例设计。

### 命名一致性

命名并不完全统一，但大规模重命名优先级较低。许多模块名已经是公开 import surface。
除非能明确减少耦合或改善所有权边界，否则不应为了风格统一做广泛 rename。
确需重命名时，应保留兼容 shim。

## 本轮已完成处理

本次审查结论已经反映到代码和文档中：

- 扩大了 `core.invariants.ensure_trade_date_normalized()` 的复用范围。
- 补强了 `tests/test_import_boundaries.py`，新增目录扫描式架构边界测试。
- 将 `backtest/engine_batch.py` 中的 panel 信号结果组装职责拆到
  `backtest/engine_batch_panel.py`，保留 `run_backtest_all_stocks(...)` 公开入口不变。
- 将 `backtest/engine_batch.py` 中的批量结果收集、skip 诊断、T+1 汇总、
  profile 明细日志和 `BatchBacktestResult` 构造拆到
  `backtest/engine_batch_collect.py`。
- 清理确认存在的边界债：
  - `core` 不再导入/动态导入 `data`；
  - `data` 运行时不再调用全局 `get_config()`；
  - timing/board cache 不再依赖模块级默认全局实例；
  - `resolve_main_limit_percent(...)` 不再回退全局配置，必须显式传 `cfg`
    或直接传 `limit_up_pct`。
- AI `BacktestExecutor` 主回测不再强制覆盖为 `run.engine=v1`。
- AI V2 session result 已适配回现有 `PortfolioRunResult` 调用契约。
- market-state artifact 输出测试显式隔离 `RUN_QUIET` / `TAG_LOG_PATH`，避免 stdout 断言受前序测试影响。
- `docs/README.md` 和 `docs/architecture/README.md` 已链接到已核验的结构审查记录。

## 延期重构项

以下事项延期，不应被理解为已经接受的立即执行计划：

- 将 `core.strategy_*` 移到 `strategies/`；
- 将 `core.execution_policy` 移到 `backtest/`；
- 继续一次性重写或大规模拆分 `engine_batch.py`；
- 引入 dependency injection container；
- 新增统一 data-source factory 层；
- 大规模模块重命名；
- 在当前依赖文件之外推进项目打包改造。
- 批量修复所有历史 `research/` 旧实验脚本里的旧 timing/helper 导入。
  本轮已更新活跃 `strategies/`、`web/strategy_library/`、`web/library.py`
  与 factor runner，并用 import-boundary 测试禁止活跃入口继续引用已删除 API；
  `research/` 历史脚本仍应在再次启用前迁移或归档。

## 后续执行准则

后续结构性工作应遵守：

1. 先拿 import-boundary 证据，再移动模块。
2. 保持公开门面稳定。
3. 优先复用 helper 和做小范围内部拆分，不优先做公开模块搬迁。
4. 每批至少运行聚焦 pytest 切片，并补以下固定验证：

```powershell
python tests/test_offline_smoke.py
python tools/check_topn_slice.py --date 2025-05-16 --top 10
python tools/perf_smoke.py
git diff --check
```

5. 如触及热路径、行情切片、缓存、状态机、净值、批量调度或 panel 路径，额外运行：

```powershell
python tools/hotpath_smoke.py
```

6. 新增架构文档时，同步更新 `docs/README.md` 和 `docs/architecture/README.md`。

### 2026-06-01 性能回归定位与修复状态

本轮通过 git 历史对比确认，完整 offline profile 高于 2026-05-04 基线主要来自两类变化：

- `6541798` 引入 `PRICE_PANEL_SOURCE=auto` 后，离线基准在无 DB/无 panel cache 时会先尝试 panel
  再回退旧 OHLCV 路径，导致轻量 profile 被 fallback 成本放大。
- `1545593` 引入 panel 模式后，普通批量路径也会急切导入 panel、market-rank 与共享缓存相关模块，
  即使 `PRICE_PANEL_SOURCE=off` 仍有固定导入成本。

已做的处置：

- offline smoke 环境显式固定为 `PRICE_PANEL_SOURCE=off`，避免轻量基准误测 panel fallback。
- `backtest.engine_batch_panel` 只在 `build_panel_signals(panel)` 分支内按需导入。
- `backtest.engine_batch` 中 panel 读取、market-rank 构建与 `SharedPriceFrameCache` 改为按需加载；
  保留 `preload_panel_ohlcv_result` 与 `SharedPriceFrameCache` 的兼容入口，避免破坏测试补丁点。
- `backtest.engine_one_stock` 仅在传入 `market_rank_store` 时导入 rank merge helper。
- `data/__init__.py` 改为懒导出 facade，避免 `from data import compute_trade_date_offset`
  触发 `data_loader -> market_panel` 的完整导入链。

当前门禁状态：

- `python tools/perf_smoke.py --repeat-runs 5`：相对 2026-05-04 旧基线仍失败；
  最新 median compare `0.102s`，基线 `0.075s`，20% 容差上限约 `0.090s`。
- 同机 A/B 显示本轮清债相对上个提交没有性能回退：干净 `HEAD=76534d3`
  median compare `0.472s`（离线 smoke 命中 panel auto fallback），当前工作区
  median compare `0.112s`。
- `python tools/hotpath_smoke.py --repeat 9`：通过。
- 普通 `import backtest.engine_batch` 不再加载 `data.market_panel`、`backtest.market_rank`
  或 `core.shared_price_cache`。

后续约束：

- 新增可选快路径时，默认采用按需导入，避免普通 offline profile 为未启用功能付费。
- 如确需刷新性能基线，应在完成专门性能复核并记录原因后进行。

## 本轮使用的代表性验证命令

```powershell
python -m pytest tests/test_documentation_contracts.py tests/test_price_frame_cache.py tests/test_market_timing.py tests/test_signal_processor_topn.py tests/test_import_boundaries.py tests/test_stage_output_writer.py tests/test_backtest_executor_diagnostics.py -q
python -m pytest tests/test_batch_session_cache.py tests/test_import_boundaries.py tests/test_topn_signal_segments.py tests/test_topn_trade_segments_summary.py tests/test_assess_weighting.py tests/test_assess_broker_mode.py tests/test_run_modes.py tests/test_price_frame_cache.py tests/test_market_timing.py tests/test_single_runner_plot.py tests/test_engine_helpers_copy_on_write.py tests/test_signal_payload_extra_columns.py tests/test_backtest_diagnostics.py tests/test_backtest_executor_diagnostics.py tests/test_application_diagnostics.py tests/test_stage_output_writer.py -q
python -m pytest tests/test_import_boundaries.py tests/test_batch_session_cache.py tests/test_signal_processor_topn.py -q
python -m pytest tests/test_run_modes.py tests/test_topn_signal_segments.py tests/test_topn_trade_segments_summary.py tests/test_backtest_diagnostics.py -q
python tests/test_offline_smoke.py
python tools/check_topn_slice.py --date 2025-05-16 --top 10
python tools/perf_smoke.py
python tools/hotpath_smoke.py
git diff --check
```
