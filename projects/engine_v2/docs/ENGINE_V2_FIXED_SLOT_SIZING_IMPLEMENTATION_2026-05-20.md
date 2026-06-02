# Engine V2 Fixed Slot Sizing Implementation

**文档状态**: completed implementation note  
**日期**: 2026-05-20  
**范围**: `engine_v2.portfolio` / `engine_v2.execution` / `engine_v2.rules` / root real-data semantic gap

## 背景

真实三窗口复测中，V2 `topn_equal_weight` 与 V1 TopN 信号已经对齐，但 V2 出现 `portfolio_sizing_gap`：

| 窗口 | V2 portfolio sizing skip | 典型缺失 |
| --- | ---: | --- |
| 2025-03 | 1 | `2025-03-13 688386.SH` |
| 2025-04 | 1 | `2025-04-29 300765.SZ` |
| 2025-05 | 4 | `2025-05-13 300923.SZ/301008.SZ/301066.SZ`, `2025-05-23 301070.SZ` |

逐笔建仓复测没有消除这些 skip，说明问题不是同日多笔 entry 的预算分摊顺序。

## 根因

V2 原来的 `TopNEqualWeightPortfolioPolicy` 使用：

```text
target_weight = 1 / selected_count_for_that_day
```

当某个交易日只有 1 个入场候选时，V2 会把这只票按 100% buying power 建仓。真实策略元数据是：

```text
portfolio_num_j = 2
portfolio_num_i = 2
top_n = 4
max_positions = 4
```

V1 legacy 组合语义更接近固定 4 个槽位，每个槽位约 25% 资金。V2 一票满仓后，后续 V1 已成立的交易段在 V2 中被 portfolio 阶段 `insufficient_cash` 拒单。

## 实现

本轮只修复 `topn_equal_weight + batch_topn` 的默认 sizing 语义：

```text
target_weight = 1 / sizing_denominator
sizing_denominator = portfolio.max_positions
```

补充修正：固定槽位的预算基准必须是组合权益，而不是剩余 buying power：

```text
target_budget = portfolio_equity / portfolio.max_positions
budget = min(target_budget, live_buying_power_remaining)
```

原因是 V1 legacy slot 是独立槽位净值合成。若 V2 在已有持仓时用剩余 buying power 再乘 `1/max_positions`，会把后续新槽位压低到约 `remaining_cash / max_positions`，例如已有 1 个 25% 槽位时，后续每笔只得到约 18.75% 资金，而不是固定槽位应有的约 25%。

改动点：

- `EqualWeightSizingPolicy` 新增可选 `denominator`。
- `TopNEqualWeightPortfolioPolicy` 新增可选 `sizing_denominator`。
- `PortfolioContext` 新增 `equity`，interleaved runner 从最新 ledger snapshot 注入。
- `topn_equal_weight` 固定槽位 sizing 使用 `context.equity` 作为目标预算基准，并继续用 live buying power 做现金/结算/保证金上限。
- `compile_rule_profile()` 对 `topn_equal_weight` 传入 `sizing_denominator=max_positions`。
- `sequential_entry` 保持逐笔语义，不使用固定槽位分母。

## 复测结果

复测输出目录：

```text
.tmp_v2_fixed_slot_sizing_compare/
.tmp_v2_equity_slot_sizing_compare/
```

三窗口 `topn_equal_weight` 结果：

| 窗口 | V1 TopN | V2 entry intents | V2 buy orders | portfolio sizing skip | primary |
| --- | ---: | ---: | ---: | ---: | --- |
| 2025-03 | 5 | 5 | 5 | 0 | `ledger_or_net_value_gap` |
| 2025-04 | 3 | 3 | 3 | 0 | `ledger_or_net_value_gap` |
| 2025-05 | 6 | 6 | 6 | 0 | `ledger_or_net_value_gap` |

这证明本轮已把“V2 少建仓”收敛掉。剩余 gap 已下沉为净值/账本口径差异，后续应继续核对成本、卖出日、结算和 V1 slot net-value merge 语义。

## 后续归因

权益基准槽位补丁在真实 baseline 三窗口的结果：

| 窗口 | V1 final | V2 fixed cash-slot final | V2 equity-slot final | 结论 |
| --- | ---: | ---: | ---: | --- |
| 2025-03 | 1.068072 | 1.075252 | 1.075158 | 基本不变 |
| 2025-04 | 1.016840 | 1.011438 | 1.015354 | 明显收敛 |
| 2025-05 | 1.032038 | 1.035625 | 1.043335 | 偏差扩大 |

这说明固定槽位预算基准确实是一个问题，但不是剩余性能差异的唯一主因。

当时发现的更大剩余差异来自执行时点和槽位身份：

- 当前根配置是 `buy_timing=next_open`、`sell_timing=signal_close`、`shift_t1_sell=true`。
- V1 legacy 的交易段显示卖出按 signal close 语义，例如 `301008.SZ` 在 2025-03-04 买入、2025-03-05 卖出。
- 修复前 V2 production 的 `RunSpec.execution_timing=NEXT_OPEN` 只有单一时点，卖出也会推到下一交易日开盘，例如同一笔在 V2 fill 中为 2025-03-06 卖出。
- V1 净值合成是多个独立 slot 的净值平均，且 `slot_assignment_mode=round_robin`；V2 仍是全局账户账本，缺少可复现的 slot identity / slot equity。

因此后续顺序应先实现 V2 side-specific execution timing（buy next_open + sell signal_close），再实现 V1-compatible fixed-slot ledger / slot assignment。

## 2026-05-21 补充：side-specific execution timing

V2 production 现已支持买卖侧执行时点拆分：

- `execution.buy_timing=next_open`
- `execution.sell_timing=signal_close | next_open`
- `cn_a_share_cash_v1` 默认模板显式写出 `buy_timing=next_open`、`sell_timing=signal_close`

撮合层对 `sell_timing=signal_close` 的卖单使用信号日 bar，并按 `close` 列作为默认成交参考；组合 sizing 层同步使用同一卖出时点估算回款，并在买入侧继续按 next open 估算成本。类默认值仍保留 `next_open/next_open`，以维持旧 shadow / unit case 的兼容性；通过规则模板编译进入 production runtime 时才采用 A 股默认 side-specific timing。

三窗口真实复验输出目录：

```text
.tmp_v2_side_timing_gap_report_root/
```

| 窗口 | V1 final | V2 final | delta | TopN overlap | V2 fills | primary |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| 2025-03 | 1.068072300 | 1.066998136 | -0.001074164 | 5/5 | 10 | `ledger_or_net_value_gap` |
| 2025-04 | 1.016839802 | 1.017521655 | 0.000681853 | 3/3 | 4 | `ledger_or_net_value_gap` |
| 2025-05 | 1.032038278 | 1.032091668 | 0.000053390 | 6/6 | 12 | `ledger_or_net_value_gap` |

这证明 side-specific timing 已把卖出日差异收敛掉，V2 entry intent / buy order 与 V1 TopN 在三窗口内全部对齐，且无拒单。剩余差异已压到净值记账、费用、取整和 V1 slot merge 口径级别。

同次复验的性能结论：

| 窗口 | V1 elapsed | V2 elapsed | V2/V1 | V2 主要耗时 |
| --- | ---: | ---: | ---: | --- |
| 2025-03 | 19.768s | 99.701s | 5.04x | price frame load 38.250s; root signal frame/selection 52.289s/53.067s |
| 2025-04 | 19.776s | 86.693s | 4.38x | price frame load 38.630s; root signal frame/selection 41.299s/42.069s |
| 2025-05 | 19.011s | 91.446s | 4.81x | price frame load 41.216s; root signal frame/selection 42.875s/43.814s |

因此下一步应分两条线处理：精确 V1 parity 继续做 V1-compatible fixed-slot identity / `slot_assignment_mode=round_robin` / slot equity ledger；性能优先做 price-frame 批量读取/缓存与 root signal frame 复用，而不是继续调整单账户 TopN 权重。

## 2026-05-21 补充：price-frame load diagnostics

root `app/v2_request_mapper.py` 已补 price-frame 读取 diagnostics，并保留 `V2_PRICE_FRAME_N_JOBS` 作为显式并发覆盖；未设置覆盖时 price-frame 读取仍按串行执行，避免 MySQL 连接池与线程争用被默认放大。该改动只影响行情读取诊断和调度，不改变策略、撮合、账本或净值语义。

2025-04 单窗口最终代码真实 probe：

```text
projects/engine_v2/.tmp_v2_perf_probe_202504/gap_report.json
```

| 指标 | 值 |
| --- | ---: |
| V1 elapsed | 23.575s |
| V2 elapsed | 281.001s |
| V2/V1 | 11.92x |
| `v2_price_frame_load_backend` | `threading` |
| `v2_price_frame_load_n_jobs` | 8 |
| `v2_price_frame_source_read_count` | 1942 |
| `v2_load_price_frames_sec` | 98.638s |
| `v2_build_root_signal_frames_sec` | 174.400s |
| `v2_production_runtime_sec` | 4.073s |

结论：本次 probe 显式启用了 price-frame threading，但当前单窗口仍会对全 universe 做 1942 次逐股读取；真实耗时会随 MySQL/CPU 状态波动，且最终代码 probe 中 root signal frame 全量构建成为更大的热点。V1 也会逐标的读数和逐标的构建信号，因此 11.92x 不能只解释为“逐标的”问题；更准确的归因是 root V2 mapper 把 V1 已融合的路径拆成独立 price-frame load、DataFrame copy、root signal-frame rebuild、Engine V2 request packing，且 root signal-frame 之前默认直接使用 `joblib.n_jobs=24` 的 threading 并发，容易放大 Pandas/state-machine 的线程争用和内存带宽成本。

后续新增轻量阶段 benchmark：

```powershell
$env:V2_PRICE_FRAME_N_JOBS='8'
python tools\v2_mapper_stage_benchmark.py --start-date 20250401 --end-date 20250430 --joblib-n-jobs 24 --root-signal-n-jobs 1,4,8,24 --json-out output\tools\v2_mapper_stage_benchmark\202504_root_signal_njobs.json
```

该工具只测 root V2 mapper 的 `load_price_frames` 与 `build_root_signal_frames` 两个热点阶段，并支持一次加载行情后连续对比 `V2_ROOT_SIGNAL_FRAME_N_JOBS=1/4/8/24`，避免每档重复读取行情。

2025-04 全量 benchmark 证据：

```text
output/tools/v2_mapper_stage_benchmark/202504_root_signal_njobs.json
```

| root signal n_jobs | build_root_signal_frames |
| ---: | ---: |
| 1 | 47.448s |
| 4 | 61.546s |
| 8 | 170.468s |
| 24 | 41.315s |

同次 price-frame load 为 44.375s，`v2_price_frame_source_read_count=1943`，loaded=1443，skipped=500。结果证明 root signal-frame threading 不具备单调收益，`n_jobs=8` 反而是本次最差点；因此默认策略改为串行，只允许 `V2_ROOT_SIGNAL_FRAME_N_JOBS` 显式 opt-in。下一步真正的性能解法应是 V2 原生跨窗口/跨 run price-frame cache、root signal-frame 构建复用或增量 prefix evaluation；继续只调交易 runtime 不会解决数量级差距。

## 2026-05-21 补充：V1 batch signal-frame reuse opt-in

根项目已增加默认关闭的 `V2_REUSE_V1_SIGNAL_FRAMES=1` 兼容复用分支。启用后，root signal-frame builder 会调用 V1 batch fast-pipeline，并把 root 已加载的 `price_frames` 作为 `price_cache` 传入；V1 batch 结果新增 `runtime_signal_frames` 承载完整买/卖事件流，原 `signal_frames` 继续作为 TopN/precheck selection payload。

该分支是性能实验开关，不是默认语义路径；真实窗口语义/性能 probe 通过前不建议常规启用。主线仍优先通过 root signal-frame build diagnostics 观测 `trade_func`、state machine、postprocess 与 selection materialization 耗时，再决定是否转向 V2 原生缓存、策略字段契约或增量 evaluation。

## 验证

```powershell
python -B -m py_compile app\v2_request_mapper.py tests\test_v2_request_mapper.py
python -B -m pytest tests\test_v2_request_mapper.py -q
$env:PYTHONPYCACHEPREFIX='D:\tmp\engine_v2_pycache'; python -B tools\v2_mapper_stage_benchmark.py --start-date 20250401 --end-date 20250403 --stock-codes 301156.SZ --joblib-n-jobs 4 --root-signal-n-jobs 1,2,4
$env:PYTHONPYCACHEPREFIX='D:\tmp\engine_v2_pycache'; $env:V2_PRICE_FRAME_N_JOBS='8'; python -B tools\v2_mapper_stage_benchmark.py --start-date 20250401 --end-date 20250430 --joblib-n-jobs 24 --root-signal-n-jobs 1,4,8,24 --json-out output\tools\v2_mapper_stage_benchmark\202504_root_signal_njobs.json
python -B -m py_compile src\engine_v2\portfolio\sizers.py src\engine_v2\portfolio\order_builder.py src\engine_v2\rules\compiler.py
python -B -m pytest tests/test_portfolio_policy.py tests/test_rule_profile_compiler.py -q
python -B -m pytest tests/test_execution_policy.py tests/test_portfolio_policy.py tests/test_rule_profile_templates.py tests/test_rule_profile_compiler.py tests/test_rule_profile_authoring_contract.py -q
python -B D:\tmp\run_v2_sequential_compare.py --output-dir D:\项目\急速回测_重构版\projects\engine_v2\.tmp_v2_fixed_slot_sizing_compare --json-out D:\项目\急速回测_重构版\projects\engine_v2\.tmp_v2_fixed_slot_sizing_compare\comparison.json --max-records 10
$env:RUN_V2_RUNNER_MODE='interleaved'; $env:PYTHONPYCACHEPREFIX='D:\tmp\engine_v2_side_timing_gap_pycache'; python tools\v2_semantic_gap_report.py --output-dir projects\engine_v2\.tmp_v2_side_timing_gap_report_root --json-out projects\engine_v2\.tmp_v2_side_timing_gap_report_root\gap_report.json --max-records 20
$env:RUN_V2_RUNNER_MODE='interleaved'; $env:PYTHONPYCACHEPREFIX='D:\tmp\engine_v2_perf_probe_pycache'; python tools\v2_semantic_gap_report.py --window 20250401:20250430 --output-dir projects\engine_v2\.tmp_v2_perf_probe_202504 --json-out projects\engine_v2\.tmp_v2_perf_probe_202504\gap_report.json --max-records 5
```
