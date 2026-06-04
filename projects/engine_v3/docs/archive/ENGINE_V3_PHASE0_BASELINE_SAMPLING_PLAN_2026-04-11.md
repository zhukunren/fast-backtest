# Engine V3 Phase 0 Baseline Sampling Plan (2026-04-11)

## 1. 文档定位

本文件是 V3 在 Phase 0 的第二轮实施文档。

上一轮已经完成 manifest 冻结，本轮目标是：
- 采集正式的 benchmark 环境信息
- 采集首批 V1 baseline
- 把结果固化到 `projects/engine_v3/benchmarks/reports/`

本轮结束前，不进入 V3 contract / data plane / kernel 实现。

相关文档：
- 总规划：`projects/engine_v3/docs/ENGINE_V3_MASTER_PLAN_2026-04-11.md`
- 工作流规则：`projects/engine_v3/docs/ENGINE_V3_CHANGE_WORKFLOW_RULE_2026-04-11.md`
- benchmark 规范：`projects/engine_v3/docs/ENGINE_V3_BENCHMARK_FREEZE_SPEC_2026-04-11.md`
- Phase 0 manifest 轮次记录：`projects/engine_v3/docs/ENGINE_V3_PHASE0_MANIFEST_FREEZE_PLAN_2026-04-11.md`

## 2. 本轮目标

输出以下正式产物：
- `projects/engine_v3/benchmarks/reports/environment_2026-04-11.json`
- `projects/engine_v3/benchmarks/reports/v1_baseline_2026-04-11.json`

并保留与正式 baseline 对应的原始采样目录，用于后续追踪：
- `projects/engine_v3/benchmarks/reports/raw/phase0_2026-04-11/`

## 3. 本轮边界

### 3.1 做什么

- 记录当前机器、Python、依赖版本、git 状态
- 对 W1 与 W3 各采样一组真实 V1 baseline
- 明确本轮 baseline 的命令、输入、结果与局限

### 3.2 不做什么

- 不补 W2 的完整批量 baseline
- 不补 W4 的批量 AI benchmark runner
- 不进入 V3 contract skeleton
- 不为了本轮 baseline 新增复杂 runner 框架

## 4. 为什么本轮只采 W1 与 W3

- W1 代表“常规 TopN 研究”主路径
- W3 代表“timing / board / 约束研究”主路径
- 这两组 together 足以回答“V3 是否真的有必要”的第一阶段问题
- W2 是更大的吞吐目标，但先用 W1/W3 冻结真实基线，更利于控制复杂度
- W4 当前仍以历史 validation artifact 为主，等 V3 contract skeleton 后再补更结构化基线

## 5. 采样对象

### W1 - medium TopN research

- strategy module: `strategy_library.custom.grid_candidate`
- command:
  - planned: `python tools/multi_strategy_backtest.py --dir strategy_library/custom grid_candidate --keep-artifacts --output-dir projects/engine_v3/benchmarks/reports/raw/phase0_2026-04-11/w1_custom_medium`
  - actual sampled fallback: `MULTI_STRATEGY_PRELOAD=0 python tools/multi_strategy_backtest.py --dir strategy_library/custom grid_candidate --keep-artifacts --output-dir projects/engine_v3/benchmarks/reports/raw/phase0_2026-04-11/w1_custom_medium_nopreload`

### W3 - timing / board constrained research

- strategy module: `strategy_library.validated.ai_iterative_momentum`
- command:
  - planned: `python tools/multi_strategy_backtest.py --dir strategy_library/validated ai_iterative_momentum --keep-artifacts --output-dir projects/engine_v3/benchmarks/reports/raw/phase0_2026-04-11/w3_timing_board`
  - actual sampled fallback: `MULTI_STRATEGY_PRELOAD=0 python tools/multi_strategy_backtest.py --dir strategy_library/validated ai_iterative_momentum --keep-artifacts --output-dir projects/engine_v3/benchmarks/reports/raw/phase0_2026-04-11/w3_timing_board_nopreload`

## 6. 正式输出格式

### 6.1 `environment_2026-04-11.json`

至少包含：
- timestamp
- os / platform / machine
- Python 版本
- 关键依赖版本
- CPU / RAM 基本信息
- repo commit / branch / dirty 状态

### 6.2 `v1_baseline_2026-04-11.json`

至少包含：
- manifest version
- sampled workloads
- 每个 workload 的 command、output_root、summary.csv、run_meta
- 关键性能/语义指标
- 注意事项与已知限制

## 7. 风险与控制

### 风险 A：仓库 dirty 导致 baseline 不纯

控制：
- 环境报告必须显式记录 dirty 状态
- baseline 报告中明确这是一轮“冻结初始基线”，不是 release benchmark

### 风险 B：单次运行波动

控制：
- 本轮先冻结 first baseline，不声称统计稳定
- 后续若继续投资 V3，再补重复 warm / median 口径

### 风险 C：multi_strategy 输出过多原始文件

控制：
- 原始采样统一放到 `projects/engine_v3/benchmarks/reports/raw/phase0_2026-04-11/`
- 正式报告只保留两份 JSON

## 8. 进度清单

- [ ] 新增本轮 baseline 采样文档
- [ ] 更新 `projects/engine_v3/docs/README.md`
- [ ] 更新 `docs/README.md`
- [ ] 采集 `environment_2026-04-11.json`
- [ ] 运行 W1 baseline 命令
- [ ] 运行 W3 baseline 命令
- [ ] 生成 `v1_baseline_2026-04-11.json`
- [ ] 回写本轮进度
- [ ] 运行最小自检

## 9. 退出条件

满足以下条件后，本轮结束：
- 环境报告已生成
- W1 / W3 baseline 已落地
- 正式 baseline JSON 已生成
- 文档索引和本轮进度已更新

## 10. 下一轮输入

只有本轮关闭后，才允许进入：
- V3 `StrategyIR / ResearchRequest / ResearchResult` contract skeleton
- 最小 contract tests

## 11. 本轮结果

- [x] 新增本轮 baseline 采样文档
- [x] 更新 `projects/engine_v3/docs/README.md`
- [x] 更新 `docs/README.md`
- [x] 采集 `environment_2026-04-11.json`
- [x] 运行 W1 baseline 命令
- [x] 运行 W3 baseline 命令
- [x] 生成 `v1_baseline_2026-04-11.json`
- [x] 回写本轮进度
- [x] 运行最小自检

已产出：
- `projects/engine_v3/benchmarks/reports/environment_2026-04-11.json`
- `projects/engine_v3/benchmarks/reports/v1_baseline_2026-04-11.json`

本轮观察到的额外信息：
- preload 模式下，W1 在当前 V1 路径触发 `'NoneType' object has no attribute 'memmap'`
- preload 模式下，W3 在 244 秒超时前仍未完成
- 因此本轮正式 baseline 采用 `MULTI_STRATEGY_PRELOAD=0` 作为冻结口径，并把 preload 不稳定性写入 baseline 报告
