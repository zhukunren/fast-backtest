# 项目手册

## 1. 项目定位

本项目是性能优先的 A 股日线级回测系统。主项目只保留 V1 引擎，不再把研究脚本、生成式 Web 链路或 replacement 逻辑混入主执行链。

V2、V3 分别位于 `projects/engine_v2/`、`projects/engine_v3/`，作为独立项目维护；主项目不依赖它们的文件。

## 2. 目录

```text
main.py                  # CLI 入口
app/                     # 会话编排：配置校验、策略加载、执行、摘要、元数据
config/                  # dataclass 配置、INI/env 解析、显式覆盖
core/                    # 基础设施：日志、异常、schema、运行元数据、策略协议、缓存基础
core/caching/            # RuntimeCache / PriceDataCache / SharedPriceFrameCache / Parquet L2
runtime_lifecycle/       # 进程级 reset 边界
trading/                 # 市场规则与策略信号 guardrails
strategies/              # 策略运行时契约、loader、校验、templates
strategy_library/        # builtin / generated / custom / validated 具体策略
data/                    # 本地 CSV、MySQL、交易日历、股票池、panel 读取
backtest/                # V1 回测域：单票、批量、TopN、组合、broker、净值、评估
backtest/orchestration/  # run mode 路由、信号 pipeline、engine composition root
backtest/decisions/      # SignalDecision / TargetWeightDecision / MarketDataView
backtest/engines/        # legacy / slot / slot_broker / broker / fixed_rebalance presets
backtest/result/         # schema-v2 RunResult 与显式 execution artifacts
backtest/artifacts/      # artifact catalog、immutable generation writer/reader
backtest/metrics/        # 交易、权益曲线和指标计算
backtest/reporting/      # 诊断、benchmark、market state、artifact 写盘
web/                     # 策略首页、回测详情、缓存与 API
tools/                   # smoke、性能、数据、策略校验和运维脚本
tools/strategy_authoring/ # 本地策略 authoring 安全校验 helper
tests/                   # 回归与 smoke
projects/engine_v2/      # 独立 V2 项目，不侵入主项目
projects/engine_v3/      # 独立 V3 项目，不侵入主项目
```

## 3. 主调用链

```text
main.py
-> app.run_application()
-> app.backtest_session_service.run_backtest_session()
-> app.runtime_bootstrap_service.RuntimeBootstrapService
-> strategies.load_strategy()
-> strategy_library.<family>.<module>.Strategy
-> backtest.orchestration.run_backtest()
-> BacktestOrchestrator
-> Decision -> compose_engine().run(EngineRequest)
-> backtest.result.RunResult
```

`run_mode` 支持：

- `curve`：批量信号 -> TopN -> 组合净值。
- `assess`：批量信号 -> 交易段评估。
- `single`：单票净值和可选图表。

结果统一返回 schema-v2 `backtest.result.RunResult`。读侧先按 `CurvePayload`、`AssessPayload`
或 `SinglePayload` 收窄，再读取显式 decision/execution 字段；orders、fills、risk fills、daily
state 和 position snapshots 不再通过可选容器、反射 accessor 或 `DataFrame.attrs` 传递。

## 4. 策略契约

策略模块必须导出：

```python
from strategies.base import BaseStrategy

class Strategy(BaseStrategy):
    STRATEGY_META = {
        "top_n": 10,
        "sort_spec": ["-score"],
    }

    def trade_function(self, df):
        ...
        return df
```

要求：

- `trade_function(df)` 输出 `buy_signal_raw` / `sell_signal_raw` 或可由模板生成的等价列。
- rolling / shift 前必须按 `trade_date` 排序。
- `sort_spec` 所需列必须存在且可排序。
- 交易状态机在引擎内执行，策略只发原始信号。

模板入口：`strategies/templates/template.py`，模板说明和 AI 自检清单见 `strategies/templates/README.md`。具体策略模块放在 `strategy_library/`，例如 `strategy_library.builtin.offline_smoke`。

## 5. 缓存和生命周期

- `RuntimeCache`：单 run、单进程价格帧与诊断容器，生命周期跟随 `BacktestContext`。
- `PriceDataCache`：单对象读取 facade，优先显式 frames / runtime cache，其次对象内缓存，再可选 Parquet L2 或数据源读取。
- `SharedPriceFrameCache`：跨进程共享内存缓存，owner 负责 `cleanup()` / `close()`，worker 只 attach/read slice。
- `data.market_data` 保留 reader facade 与 MySQL/local 编排；`data.market_data_l2` 独立拥有 Parquet L2 policy、窗口校验、缓存读写和错误分类，避免缓存职责继续堆入大 facade。
- `runtime_lifecycle.reset`：以固定、延迟导入的函数清单清理 worker/测试进程状态；没有动态 registry 或模块导入期 callback 注册，也不提供同进程多 run 并发安全。

并发运行应依赖独立 `BacktestContext` / `RuntimeCache` / 显式数据对象，而不是在运行中调用进程 reset。

## 6. 性能原则

- 热路径优先局部变量、显式参数、结构化结果对象，不为抽象牺牲日线批量速度。
- `FAST_PIPELINE=1` 默认内存模式，不写 reporting 文件，也不发布 result generation。
- Pydantic 行级校验默认关闭，仅在审计和排查中开启。
- 本地 Parquet panel 用于减少 MySQL 维护和读取成本。
- 需要保留 `panel.source=off` 旧表路径时，可用 `SOURCE_OFF_PRELOAD=1` 先构建 `SharedPriceFrameCache`，再执行逐股策略和状态机；真实收益需用 `tools/profile_backtest.py --case mysql_real --panel-source off` 对比。

## 7. A 股交易语义

- V1 静态支持 `legacy`、`slot`、`slot_broker`、`broker`、`fixed_rebalance` 五个 engine id；`single` 不进入组合 engine，`fixed_rebalance` 只支持 `curve`。
- `legacy/slot/slot_broker` 共享 vectorized preset，但由 preset 显式选择 close/cash 记账和账本投影；`broker` 使用订单、成交和持仓账本；`fixed_rebalance` 消费目标权重 Decision。
- engine 通过 `SegmentAssessmentSource` 或 `LedgerAssessmentSource` 显式提供 assess 输入，评估与净值底层不再读取 engine 名称。
- 各引擎不是 parity 实现，成交、收益、回撤、交易数和资金利用率不要求一致。候选、基线或回归比较必须绑定相同 engine、相同 protocol hash、相同 resolved config 和相同 data identity。
- 默认验真协议中的 `broker_replay_full` 只是可选跨引擎观察，不是 legacy/broker 数值一致性 gate，也不替代同引擎比较。
- 默认 `run.signal_available_at=after_close`；收盘后生成或收盘后才可见的信号必须使用 `exec_buy_timing=next_open`。
- `exec_buy_timing=signal_close` 只适用于收盘前已经可见并可下单的信号，需显式设置 `signal_available_at=before_close`，否则配置校验会报错。
- `portfolio.force_close_mode=mark_to_market` 是默认窗口末处理：持仓按收盘价估值，不写出卖出成交。
- `portfolio.force_close_mode=tradable_only` 会在窗口末尝试普通卖出，并继续遵守停牌、无量、涨跌停和成交量约束。
- `portfolio.force_close_mode=force` 保留旧强平行为，会绕过窗口末可交易性检查，仅用于复现旧基线。
- T+1 顺延失败时不再回退为同日卖出；状态机会记录 `shift_fail`，持仓交由窗口末估值或后续扩展行情处理。

常用性能命令：

```powershell
python tools/perf_smoke.py
python tools/hotpath_smoke.py
python tools/profile_backtest.py --case offline_smoke
python tools/benchmark_panel_fastpath.py --repeats 3 --stock-limit 500
```

`perf_smoke.py` 默认正式采样 3 次，并优先比较 `profile.backtest_elapsed_sec` 中位数；同时用 `psutil` 轮询主进程及全部后代，比较每次运行的进程树峰值 RSS 中位数。时间回退预算保持 20%，RSS 增长预算为 5%，任一基线缺失或非法都会失败。每次调用使用唯一 fixture 子目录，避免历史临时文件污染；报告仍保留端到端 `elapsed_sec`、setup 耗时和单样本最大 RSS，便于区分引擎回归与 Windows 文件系统/fixture 准备波动。full gate 在大规模 coverage 测试前运行微基准，预算与基线不因顺序调整而放宽。

`hotpath_smoke.py` 的 canonical baseline 使用 schema version 2，固定 `rows=5000`、`benchmark_rounds=3`、`repeat=5`、`warmup=3`、每批最少 `100ms` 和 `price_normalize/price_slice/shared_slice/parquet_l2_roundtrip` 四个 case。每批先回收并暂停循环 GC，用 `perf_counter_ns` 记录单次调用墙钟均值，并保留 `process_time_ns` CPU 诊断；每轮取 5 个样本的最小值，再按 case 取 3 轮最小结果。缺失、非法、测量协议/参数或 case 集不一致、非正/非有限墙钟耗时均硬失败，不会自动创建 baseline。只有维护者明确执行 `python tools/hotpath_smoke.py --update-baseline` 才能刷新完整基线；canonical 路径拒绝局部 case 或非默认参数覆盖，`--json-out` 未获该显式授权时也不能指向 baseline。

## 8. Artifact generation

写盘模式把 V1 后端产物发布到 release 隔离目录：

```text
output/artifact_generations/v1-schema-v2/
  .staging/<run_id>/
  generations/<run_id>/
  current.json
```

- direct `run_backtest()` 在 reporting 文件全部完成后立即发布 `run_result_only` generation。
- application session 先暂存结果，等 run metadata、compiled plan、research audit、robustness 和 artifact manifest 完成后再发布 `session_complete` generation。
- writer 先校验 catalog/schema/size/hash，再写 `manifest.json` 和 `READY.json`，最后 rename generation 并用 `os.replace` 切换 `current.json`；失败时旧 current 保持不变。
- reader 拒绝路径穿越、非法 generation id、未登记 catalog key、版本/身份不一致及 size/hash 篡改。
- `run_log` 与 `run_events` 完成后仍可能追加，catalog 将其标为 `external_append_only`，不纳入 immutable hash generation。

只读检查和显式回切：

```powershell
python tools\inspect_run_artifacts.py --generation-root output current
python tools\inspect_run_artifacts.py --generation-root output <generation-id>
python tools\manage_artifact_generations.py --output-root output list
python tools\manage_artifact_generations.py --output-root output inspect current
python tools\manage_artifact_generations.py --output-root output activate <generation-id>
```

`activate` 只原子切换已验证的 READY generation，不提供旧 engine runtime 开关，也不等同于真实 release rollback drill。Web strategy cache 使用同一底层协议，但在每个策略自己的 `web_cache/artifact_generations/v1-schema-v2/` 下维护独立 current。

## 9. Web 策略库

启动：

```powershell
python -m web
```

Web 只负责策略库：

- 前端主信息架构为策略首页和回测详情页。
- 首页负责策略搜索、来源/状态筛选、排序和结果概览，并通过轻量弹窗发起单策略或全部策略回测。
- 首页统一展示回测进度，任务运行期间禁用重复提交，完成后自动刷新结果。
- 详情页展示指标、净值、收益、持仓和成交明细，并提供单策略重跑与导出。
- 对比、日志和治理接口仅保留后端兼容，不作为主前端路由。
- 读取 `web/strategy_library/<name>/config.ini` 和 `strategy.py`。
- 通过主项目 V1 session facade 执行回测。
- schema-v2 cache 先进入 staging，严格校验 payload、manifest、READY、大小和 SHA-256 后才原子切换 current；reader 不回退到旧平面缓存。

Web 不再包含生成终端、替代引擎接口或研究脚本入口。

Web cache 检查、回切、重建和严格健康检查：

```powershell
python web/tools/manage_cache_generations.py list
python web/tools/manage_cache_generations.py inspect <strategy-name>
python web/tools/manage_cache_generations.py activate <strategy-name> <generation-id>
python web/tools/rebuild_cache_generations.py --archive-flat --report output/tools/web_cache_rebuild/final.json
python web/tools/check_strategy_library_health.py --strict --json
```

2026-07-16 的本地真实数据演练已归档 14 个旧 schema-v1 平面缓存并完成 14/14
generation 重建；耗时 `1085.47s`、generation 总大小 `25,261,630 bytes`、进程树峰值
RSS `8,317,964,288 bytes`。这完成了 D4 的 Web cache 子项；release 隔离的真实旧 release
rollback drill 也已通过。五引擎 32 对 Attempt 3 已绑定这些 supporting evidence，但性能 CI
仍有 `inconclusive`，不能据此完成 D4。

## 10. Codex 策略工厂

Codex 是仓库内唯一主动策略研究 agent：

- `python tools/codex_strategy.py backtest ... --n-jobs auto`：在可信本地独立进程中使用全部可用 CPU 核心执行单候选 discovery 回测。
- `python tools/codex_strategy.py validate ...`：在可信本地独立进程中执行 diagnostic 或 sealed validation。
- `python tools/codex_campaign.py protocol-hash/init/status/freeze ...`：预注册 sealed protocol，登记候选预算、查询状态和冻结 shortlist。

`integrations/agent_runtime/`、`integrations/openclaw/` 和 MCP 入口只保留 deprecated compatibility，不能作为新工作流或决策权来源。完整操作顺序、一次 sealed holdout 与 Bonferroni 规则见 `docs/agent/CODEX_ONLY_WORKFLOW.md`。

## 11. 验证

最小 smoke：

```powershell
python tests/test_offline_smoke.py
python tools/perf_smoke.py
```

热路径变更追加：

```powershell
python tools/hotpath_smoke.py
python tools/check_topn_slice.py --date 2025-05-16 --top 10
```

固定回归：

```powershell
python tools/run_curated_regression.py --group unit
python tools/run_curated_regression.py --group integration
python tools/run_curated_regression.py --group e2e
```

完整工程门禁：

```powershell
python tools/audit_ci_constraints.py
python -m mypy --config-file mypy-v1-contracts.ini
python tools/full_quality_gate.py --profile ci --include-web-build --json-out output/tools/full_quality_gate/local-ci.json
```

CI/full 模式收集 `tests` 与 `web/tests` 全部用例，并对主 V1 执行 75% 的语句/分支联合覆盖率门槛。结构化报告记录运行前后 Git 身份；工作树未提交时还会记录 dirty 内容 hash，前后身份不一致会由 `worktree_stability` 步骤硬失败。

### D4 正式验收

D4 协议已经冻结：默认 32 对、正式合同最低 15 对，旧/新 release 采用 AB/BA 交错顺序并各自
独立预热，每个 probe 再丢弃 1 次同进程 warmup。`legacy/slot/slot_broker/broker/fixed_rebalance`
的样本内计时迭代下限依次为 `3/6/6/3/12`。wall 与适用的 decision 门槛为 2%，RSS 为 5%；
`engine_run + result_projection` 增量不能超过 `max(旧版中位数的 10%, 20ms)`。

probe 从已哈希 Parquet panel 的排序去重 `trade_date` 生成本地 `trade_calendar.csv`，并将
calendar 快照与文件 SHA-256 纳入 input identity；禁止每轮查询远端交易日。正式默认
`cpu_affinity_index=2`，旧、新 release 使用同一逻辑 CPU，Windows 保持 `ABOVE_NORMAL`。
运行期按 100ms 采样全机 CPU，样本必须满足 `mean<=35%`、`p95<=50%`。任一 release 无效会
保留该次目录并重试整对，最多 10 次后 fail closed；10ms 完整进程树 RSS 采样不变。

正式统计报告中位数、均值、去掉一快一慢后的均值、标准差、CV 和 min/max，并使用精确二项
order-statistic 配对中位数 CI；CI 触及或跨过门槛即 `inconclusive`。RSS 每 10ms 采样完整
进程树。所有无落盘 wall/stage/RSS 配对完成后，再按每个 release、每个 engine 各 3 次运行真实
artifact writer，并绑定固定 TopN、Web 14/14 重建与真实 rollback drill 证据。

Attempt 3 证据路径为 `output/tools/v1_d4/strict_formal_final_20260717.json`，结果是
`status=failed`、`evidence_ok=false`：

- 候选/基线身份稳定；五引擎语义、输入身份、确定性、RSS、engine/result 增量均通过，artifact
  writer 均已执行；固定 TopN、Web 14/14 supporting evidence 与真实 rollback drill 通过。
- `broker` 与 `fixed_rebalance` 整体通过。
- `legacy`、`slot`、`slot_broker` 的 wall 与 gated decision 均为 `inconclusive`，原因是精确
  配对中位数 CI 触及或跨越 1.02 门槛。

按冻结协议，这个结论必须 fail closed；D4 仍为 `in progress`，D5 仍为 `not started`。后续
正式尝试必须使用新的唯一输出目录，不得覆盖 Attempt 3 证据。

新 guard 已有单 engine 探索证据：
`output/tools/v1_d4/explore_guarded_slot_broker_15_20260717.json` 对 `slot_broker` 运行 15 对，
paired wall 中位比 `0.9740`、CI 上界 `0.9882`、CV `0.0178`；paired decision 中位比
`0.9922`、CI 上界 `1.0055`、CV `0.0175`。其中 5 对重试，最高到第 3 次。该结果是
`status=smoke_only` 的 exploratory/smoke，不覆盖 Attempt 3，也不能完成 D4。

默认策略验真协议中的两个 half case 是可重复 diagnostic，不是 sealed OOS。真正 holdout 必须在 campaign shortlist 和候选源码冻结后，用未查看的 `sealed_holdout` protocol 执行一次；详见 `docs/validation/strategy_validation.md`。
