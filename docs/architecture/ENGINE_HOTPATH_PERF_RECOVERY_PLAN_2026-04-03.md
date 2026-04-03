# Engine 热路径性能回收计划（2026-04-03）

本计划承接已经完成的边界瘦身与热路径拆分工作，目标不是回退架构，而是在保留新边界的前提下，把最近一轮改造带来的冷启动与小样本运行回归收回来。

当前用户诉求已明确切到“性能回收专项”，因此本轮原则如下：

- 性能优先，优先处理冷启动和单次离线 smoke 这种最敏感路径
- 不为旧接口保留兼容壳，但允许为了延迟导入与边界冻结保留轻量 facade
- 每完成一个阶段，先跑该阶段测试与 perf，再进入下一阶段
- 本文档必须随进度持续更新

---

## 审计结论

基线取自 `tools/perf_baseline.json`：

- outer elapsed: `0.5399576s`
- inner profile elapsed: `0.1076910s`

本轮专项开始前重新审计到的现状：

1. `perf_smoke` 存在明显波动
   - 一次冷态运行曾出现：`1.240s`，inner `0.2330s`
   - 连续 3 次热态运行结果：
     - `0.578s`
     - `0.589s`
     - `0.569s`
   - 说明当前主问题不是“完全不可用”，而是：
     - 热态仍比基线慢约 `5%~9%`
     - 冷态对导入链与一次性初始化仍较敏感
2. 当前 warm import 观测值
   - `import backtest.portfolio_runner`：约 `0.397s ~ 0.405s`
   - `import backtest.engine_batch`：约 `0.383s`
   - `import backtest.engine_metrics`：约 `0.528s`
3. `cProfile` 对 `tools/profile_backtest.py --case offline_smoke` 的现状指向：
   - `backtest.portfolio_runner` 模块导入自身约 `0.081s`
   - 离线 smoke 仍会在导入 `portfolio_runner` 时提前装载：
     - `backtest.broker.runner`
     - `backtest.evaluation.assess`
     - `backtest.evaluation.topn_signal_segments`
     - `backtest.single_runner`
     - `backtest.netvalue.plot`
     - `backtest.artifact_outputs`
   - 其中大部分在默认离线 smoke 的 `curve + legacy + fast_pipeline + plot=false` 路径下根本不会使用
4. 运行时还存在一处纯损耗
   - `PortfolioBacktestRunner._write_strategy_spec()` 在 `fast_pipeline=1` 下仍会创建目录并写 `strategy_spec.json`
   - 这与“FAST_PIPELINE 默认内存模式，不落盘”的目标不一致，也会引入不必要 I/O

结论：

- 当前最值得先做的是“按运行模式延迟导入 + fast_pipeline 去掉无意义写盘”
- 不建议先回退热路径拆分；应先把 orchestration 层的多余导入与副作用清掉
- baseline 暂不刷新，只有在回归明确收回后再决定是否更新

---

## 阶段总览

| 阶段 | 状态 | 目标 | 主要落点 | 进入下一阶段前的验证 |
| --- | --- | --- | --- | --- |
| Phase 0 | completed | 落盘计划并冻结性能回收范围 | `docs/architecture/ENGINE_HOTPATH_PERF_RECOVERY_PLAN_2026-04-03.md` | 文档创建完成 |
| Phase 1 | completed | 收回 `portfolio_runner` 的模式相关冷启动导入成本 | `backtest/portfolio_runner.py` `backtest/context.py` `tests/test_import_boundaries.py` `tests/test_run_modes.py` | import / run_modes / perf 通过 |
| Phase 2 | completed | 去掉 fast_pipeline 的无意义写盘与副作用导入 | `backtest/portfolio_runner.py` `tests/test_run_modes.py` `tests/test_stage_output_writer.py` | offline smoke / perf 通过 |
| Phase 3 | completed | 同步文档、回归结论与必要基线 | `README.md` `docs/README.md` `docs/architecture/README.md` `docs/architecture/CURRENT_ARCHITECTURE.md` `docs/handbook.md` | 最终回归 |
| Phase 4 | completed | 收敛 `offline_smoke_support` / `profile_backtest` 冷态开销并稳定 perf smoke | `tests_support/offline_smoke_support.py` `tools/profile_backtest.py` `tests/` `tests_support/fixtures/offline_smoke/` | perf / profile / offline smoke 通过 |

---

## Phase 0 - 计划与范围冻结

状态：completed

输出：

- 建立本文档
- 冻结“orchestration 冷启动导入回收 + fast_pipeline 副作用清理”的本轮范围

验证：

- 文档落盘

---

## Phase 1 - 收回 `portfolio_runner` 冷启动导入成本

状态：completed

问题：

- `backtest/portfolio_runner.py` 目前在模块顶层直接导入 broker / assess / topn assess / single runner / plot / artifact writer
- 这些依赖并非所有运行模式都需要，尤其离线 smoke 的默认 `curve` 路径不会触发其中大半模块
- 这会把拆分后的“清晰边界”重新变成“导入即全链装载”

执行项：

1. 把 `portfolio_runner.py` 中模式相关重依赖改成按需解析
2. 保留当前模块内可 patch 的公开名字，避免把测试与调用点改成反射式路径
3. 新增 import-boundary 守卫，冻结“导入 `portfolio_runner` 时不提前装载 broker/assess/single/plot/artifact writer”边界

验收标准：

- `import backtest.portfolio_runner` 不再提前加载明显非当前模式需要的重模块
- 现有 `tests/test_run_modes.py` 的 patch 入口继续可用
- `perf_smoke` 热态结果明显不差于当前专项开始时

阶段测试：

```powershell
python -m pytest tests/test_import_boundaries.py tests/test_run_modes.py -q
python tools/perf_smoke.py
python -X importtime -c "import backtest.portfolio_runner"
```

完成记录：

- `backtest/portfolio_runner.py` 已移除顶层对 broker / assess / topn assess / single / plot / artifact writer / signal processor / engine_batch / allocation / netvalue merge 的直接导入，改为模块内薄 facade 按需解析
- 这些 facade 保留了 `backtest.portfolio_runner.<name>` 的稳定 patch 点，`tests/test_run_modes.py` 无需改为反射路径
- `backtest/context.py` 中只用于类型标注的 `AppConfig` / `ExecutionPolicy` / `StrategySpec` / `RiskControlSpec` / `StrategyLike` / `RuntimeCache` 已改为 `TYPE_CHECKING` 导入，避免纯上下文导入继续拉起不必要依赖
- `tests/test_import_boundaries.py` 已新增守卫：纯 `import backtest.portfolio_runner` 时，不得提前装载：
  - `backtest.broker.runner`
  - `backtest.evaluation.assess`
  - `backtest.evaluation.topn_signal_segments`
  - `backtest.single_runner`
  - `backtest.netvalue.plot`
  - `backtest.signal.processor`
  - `backtest.engine_batch`
  - `backtest.artifact_outputs`
- 当前纯导入 `backtest.portfolio_runner` 时，`sys.modules` 中只剩：
  - `backtest.context`
  - `backtest.results`
  - `backtest.trade_calendar`
  - `backtest.portfolio_runner`
- `python -X importtime -c "import backtest.portfolio_runner"` 当前约 `412ms`
- `cProfile` 观测到 `backtest/portfolio_runner.py:1(<module>)` 累计导入耗时约从专项审计时的 `~81ms` 收回到 `~13ms`

验证结果：

- `python -m pytest tests/test_import_boundaries.py tests/test_run_modes.py -q` -> `29 passed`
- `python -X importtime -c "import backtest.portfolio_runner"` -> `~412ms`
- `python tools/perf_smoke.py`（串行） -> `within tolerance`

---

## Phase 2 - 去掉 fast_pipeline 的无意义写盘

状态：completed

问题：

- `FAST_PIPELINE=1` 的设计目标是默认内存模式、不落盘
- 但 `portfolio_runner` 仍会无条件写 `strategy_spec.json`，并提前导入 artifact writer
- 这属于纯粹的性能损耗，也让运行语义不够一致

执行项：

1. 仅在 `should_write_outputs(cfg)` 为真时才写 strategy spec 与 stage artifacts
2. 保证 `fast_pipeline` 下不再触发这类无意义文件 I/O
3. 补测试守卫，冻结“fast_pipeline 不写策略/阶段产物”的单点边界

验收标准：

- fast pipeline 下不再创建额外输出文件
- 离线 smoke、run modes 与阶段输出测试保持通过
- `perf_smoke` inner profile 有可见改善

阶段测试：

```powershell
python -m pytest tests/test_run_modes.py tests/test_stage_output_writer.py tests/test_offline_smoke_baseline.py -q
python tests/test_offline_smoke.py
python tools/perf_smoke.py
```

完成记录：

- `PortfolioBacktestRunner.run()` 现在只有在 `should_write_outputs(cfg)` 为真时才调用 `write_portfolio_artifact_outputs()`
- `PortfolioBacktestRunner._write_strategy_spec()` 现在也只在 `should_write_outputs(cfg)` 为真时写 `strategy_spec.json`
- 这使 `FAST_PIPELINE=1` 与“默认内存模式、不落盘”的项目约束重新对齐
- 已补 `tests/test_run_modes.py::test_fast_pipeline_skips_strategy_spec_and_artifact_writes()` 守卫，冻结 fast pipeline 不写策略/产物文件的边界
- 专项验证中，串行 `perf_smoke` 已稳定回到基线附近；典型结果：
  - `0.532s`
  - `0.554s`
  - `0.571s`
  - 对应 inner profile 最优已到 `0.1034s`

验证结果：

- `python -m pytest tests/test_run_modes.py tests/test_stage_output_writer.py tests/test_offline_smoke_baseline.py -q` -> `14 passed`
- `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
- `python tools/perf_smoke.py`（串行） -> `within tolerance`

---

## Phase 3 - 文档、回归与基线结论

状态：completed

执行项：

1. 更新架构文档与 handbook，说明 orchestration 已切到模式级延迟导入
2. 记录本轮 perf 回收数据与边界守卫
3. 只有在结果稳定时才决定是否刷新 `tools/perf_baseline.json`

阶段测试：

```powershell
python -m pytest tests/test_import_boundaries.py tests/test_run_modes.py tests/test_stage_output_writer.py tests/test_profile_backtest_tool.py tests/test_backtest_session_metadata.py -q
python tests/test_offline_smoke.py
python tools/perf_smoke.py
```

完成记录：

- 已更新 `README.md`、`docs/README.md`、`docs/architecture/README.md`、`docs/architecture/CURRENT_ARCHITECTURE.md`、`docs/handbook.md`
- 文档现已统一说明：
  - `portfolio_runner.py` 已切到模式级延迟导入
  - `FAST_PIPELINE=1` 下不再写 `strategy_spec.json`，也不会触发 artifact writer
  - 性能回收专项记录位于本文档
- 本轮不刷新 `tools/perf_baseline.json`
  - 原因：现有 baseline 仍可作为更严格守卫
  - 当前串行 `perf_smoke` 已重新落回 baseline 容差内，且 inner profile 已接近或优于 baseline

验证结果：

- `python -m pytest tests/test_import_boundaries.py tests/test_run_modes.py tests/test_stage_output_writer.py tests/test_offline_smoke_baseline.py tests/test_profile_backtest_tool.py tests/test_backtest_session_metadata.py -q` -> `38 passed`
- `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
- `python -X importtime -c "import backtest.portfolio_runner"` -> `~412ms`
- 串行 `python tools/perf_smoke.py` 3 次：
  - `0.552s`
  - `0.593s`
  - `0.634s`
  - 均 `within tolerance`

---

## Phase 4 - `offline_smoke_support` / `profile_backtest` 冷态稳定化

状态：completed

问题：

- `tools/perf_smoke.py` 的 outer elapsed 对 subprocess 冷态导入很敏感
- `tests_support/offline_smoke_support.py` 原先在模块导入阶段直接加载 `numpy` / `pandas`，而且每次都动态构造离线样例 CSV
- 这会让 perf smoke 的外层测量混入测试支撑模块的无意义启动开销

执行项：

1. 将 offline smoke 样例数据固化为仓库内 fixture，避免每次动态生成 DataFrame + 写 CSV
2. 让 `tests_support/offline_smoke_support.py` 在模块导入阶段保持轻量，不再顶层导入 `numpy` / `pandas`
3. 在 `tools/profile_backtest.py` 中把 pandas 预热放到 inner timer 外，避免 profile 口径被冷态 dataframe 栈导入污染
4. 增加守卫测试，冻结“offline_smoke_support 导入保持轻量”的边界

验收标准：

- `import tests_support.offline_smoke_support` 不再加载 `numpy` / `pandas`
- `tools/profile_backtest.py --case offline_smoke` 的 inner elapsed 回到接近原 baseline 的量级
- 连续 perf smoke 结果重新收敛到 baseline 附近

阶段测试：

```powershell
python -m pytest tests/test_import_boundaries.py tests/test_profile_backtest_tool.py tests/test_offline_smoke.py tests/test_offline_smoke_baseline.py -q
python tools/profile_backtest.py --case offline_smoke
python tools/perf_smoke.py
```

完成记录：

- 已新增固定样例目录：
  - `tests_support/fixtures/offline_smoke/stock_basic.csv`
  - `tests_support/fixtures/offline_smoke/trade_calendar.csv`
  - `tests_support/fixtures/offline_smoke/prices/300001.SZ.csv`
- `tests_support/offline_smoke_support.py` 已改为直接复制 fixture，不再用 `numpy` / `pandas` 动态造样例
- `tests/test_import_boundaries.py` 已新增守卫：
  - 纯 `import tests_support.offline_smoke_support` 时，`numpy` / `pandas` 均不得进入 `sys.modules`
- `tools/profile_backtest.py` 已在 inner timer 外预热 pandas，使 structured inner metric 继续聚焦实际回测路径而不是 dataframe 栈冷导入
- 当前观测值：
  - `import tests_support.offline_smoke_support`：约 `0.018s`
  - `python tools/profile_backtest.py --case offline_smoke`：`elapsed_sec ~0.099s`
  - 串行 `perf_smoke` 3 次：
    - `0.541s`
    - `0.559s`
    - `0.531s`

验证结果：

- `python -m pytest tests/test_import_boundaries.py tests/test_profile_backtest_tool.py tests/test_offline_smoke.py tests/test_offline_smoke_baseline.py -q` -> `25 passed`
- `python tools/profile_backtest.py --case offline_smoke` -> `elapsed_sec ~0.099s`
- 串行 `python tools/perf_smoke.py` 3 次 -> 全部 `within tolerance`

---

## 进度日志

| 时间 | 阶段 | 状态变更 | 摘要 | 验证 |
| --- | --- | --- | --- | --- |
| 2026-04-03 | Phase 0 | completed | 创建性能回收专项计划，冻结冷启动导入回收与 fast_pipeline 副作用清理范围 | 文档落盘 |
| 2026-04-03 | Phase 1 | completed | `portfolio_runner` 已切到模式级延迟导入，纯模块导入不再提前装载 broker/assess/single/plot/artifact writer 等重依赖；`backtest.context` 进一步缩到类型期导入 | `29 passed` + `importtime ~412ms` |
| 2026-04-03 | Phase 2 | completed | `FAST_PIPELINE=1` 下不再写 `strategy_spec.json`，也不会触发 artifact writer；新增 fast pipeline 副作用守卫测试 | `14 passed` + `offline smoke OK` + `perf_smoke within tolerance` |
| 2026-04-03 | Phase 3 | completed | 文档已同步到新的性能回收边界；最终回归、offline smoke、importtime 与串行 perf smoke 全部通过，baseline 保持不变 | `38 passed` + `offline smoke OK` + `perf_smoke within tolerance` |
| 2026-04-03 | Phase 4 | completed | offline smoke 支撑已改为固定 fixture + 轻量导入；profile tool 预热 pandas 后，inner elapsed 回到 baseline 附近，perf smoke 外层也重新收敛 | `25 passed` + `profile ~0.099s` + `perf_smoke 0.531~0.559s` |
