# 项目手册

## 1. 项目定位

本项目是性能优先的 A 股日线级回测系统。主项目只保留 V1 引擎，不再把研究脚本、生成式 Web 链路或 replacement 逻辑混入主执行链。

V2、V3 已迁移到主项目上级目录的 sibling 项目 `../engine_v2/`、`../engine_v3/`，作为独立项目维护；主项目不依赖它们的文件。

## 2. 目录

```text
main.py                  # CLI 入口
app/                     # 会话编排：配置校验、策略加载、执行、摘要、元数据
config/                  # dataclass 配置、INI/env 解析、显式覆盖
core/                    # 基础设施：日志、异常、schema、运行元数据、策略协议
core/caching/            # 单 frame 规范化与可选 Parquet L2 工具
runtime_lifecycle/       # 进程级 reset 边界
trading/                 # 市场规则与策略信号 guardrails
strategies/              # 策略运行时契约、loader、校验、templates
strategy_library/        # builtin / generated / custom / validated 具体策略
quant_runtime/            # 候选共享量化运行时合同与 Feature/Label 研究组件
factor_runtime/           # 因子定义、评价、配置 loader 和结构化结果
factor_library/           # CLI/研究侧因子模块
data/                    # 本地 CSV/MySQL 行情、本地交易日历/股票池、AkShare 指数、panel 读取与合同校验
backtest/                # V1 回测域：panel、显式 single、批量、TopN、组合、broker、净值、评估
backtest/orchestration/  # run mode 路由、信号 pipeline、engine composition root
backtest/panel_native/   # sealed panel、位置索引、只读列、选择与行情查询
backtest/decisions/      # DecisionBatch / TargetWeightDecision
backtest/engines/        # legacy / slot / slot_broker / broker / fixed_rebalance presets
backtest/result/         # schema-v2 RunResult 与显式 execution artifacts
backtest/artifacts/      # artifact catalog、immutable generation writer/reader
backtest/metrics/        # 交易、权益曲线和指标计算
backtest/reporting/      # 诊断、benchmark、market state、artifact 写盘
web/                     # 策略首页、回测详情、缓存与 API
tools/                   # smoke、性能、数据、策略校验和运维脚本
tools/strategy_authoring/ # 本地策略 authoring 工具
strategies/code_security.py # 策略源码安全校验
tests/                   # 回归与 smoke
../engine_v2/           # 上级目录的独立 V2 项目，不侵入主项目
../engine_v3/           # 上级目录的独立 V3 项目，不侵入主项目
```

## 3. 主调用链

```text
main.py
-> app.run_application()
-> app.backtest_session_service.run_backtest_session()
-> app.runtime_bootstrap_service.RuntimeBootstrapService
-> strategies.api.load_strategy()
-> strategy_library.<family>.<module>.Strategy
-> backtest.orchestration.run_backtest()
-> BacktestOrchestrator
-> Decision -> compose_engine().run(EngineRequest)
-> backtest.result.RunResult
```

`run_mode` 支持：

- `curve`：完整 panel 信号 -> TopN -> 组合净值。
- `assess`：完整 panel 信号 -> 交易段评估。
- `single`：`build_single_signals` -> 单票净值和可选图表。

结果统一返回 schema-v2 `backtest.result.RunResult`。读侧先按 `CurvePayload`、`AssessPayload`
或 `SinglePayload` 收窄，再读取显式 decision/execution 字段；orders、fills、risk fills、daily
state 和 position snapshots 不再通过可选容器、反射 accessor 或 `DataFrame.attrs` 传递。

## 4. 策略契约

策略模块必须导出零参数 `Strategy`，并且只实现其执行模式需要的入口。`curve` / `assess` 的
执行形状始终是 panel-native，但作者可选择与任务匹配的输入形状：

- 默认 rule/factor：从 `strategies/templates/iterative_template.py` 开始，在一次完整 panel DataFrame
  上实现作者公式；先按 `stock_code`, `trade_date` 稳定排序并使用 grouped 时序操作，
  `compute_feature_batch()` / `compute_signal_batch()` 各只调用一次。这是普通 OHLCV 策略的标准路径。
- 专家数组路径：需要更低开销或直接 NumPy 计算时，使用 `scaffold --profile panel` 并直接实现
  `PanelView -> FeatureBatch/SignalBatch` hooks；两种 profile 都不拆分逐股 DataFrame。

下面是专家 direct full-panel 公共合同的中性骨架，不是普通策略的默认模板：

```python
import numpy as np

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch

class Strategy(BaseStrategy):
    STRATEGY_META = {
        "strategy_contract_version": "2.0",
        "execution_mode": "panel",
        "feature_scope": "stock",
        "sort_spec": ["-score"],
        "portfolio_num_j": 2,
        "portfolio_num_i": 2,
    }

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        close = np.asarray(panel.column("close"), dtype=float)
        return FeatureBatch(columns={"score": close.copy()})

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        score = np.asarray(panel.column("score"), dtype=float)
        return SignalBatch(
            buy_raw=np.zeros(panel.row_count, dtype=bool),
            sell_raw=np.zeros(panel.row_count, dtype=bool),
            columns={"score": score.copy()},
        )
```

执行模式合同：

- `curve` / `assess` 必须同时提供 `compute_features(panel)` 和 `compute_signals(panel)`，返回
  `FeatureBatch` 和 `SignalBatch`；框架只读取该合同，不回退到另一条信号路径。
- `single` 只提供 `build_single_signals(df)`，输出标准原始信号列。
- `fixed_rebalance` 只读取声明式目标权重配置，不需要信号 hook；当前 V1 不调用策略
  `build_target_weights(context)`。
- 三种模式之间没有 fallback、兼容别名或双轨开关。
- 所有 panel 公式的 rolling / shift / pct_change 前按 `stock_code`, `trade_date` 稳定排序；
  使用 `stock_id_by_row` 或 grouped 操作保持股票内时间顺序。框架不再提供逐股 DataFrame adapter。
- `feature_scope=stock` 只允许股票内特征，并通过完整 panel 与单股输入的特征对照执行隔离测试；
  `feature_scope=cross_section` 允许使用完整 panel 的横截面状态，但仍必须通过完整 panel 流水线、
  输入顺序不变和 prefix causality 验证。两者都必须保持键、行序和 OHLCV 不变。
- `sort_spec` 所需列必须存在且可排序。
- 策略只返回位置对齐的 raw bool 意图；finalization、预检、TopN 和交易状态机在框架内执行。

当前活动清单为 75 个可加载 V1 源码所有者：73 个 panel、1 个 single、1 个 fixed-rebalance；其中
27 个 panel 模块是 Web 目录独立拥有的策略副本，不代表新增 27 种算法。73 个 panel 模块
全部经过完整流水线、输入顺序不变和 prefix causality 测试；只有 `feature_scope=stock` 额外执行单股
特征隔离测试。`stock` 的 feature 阶段只生成股票内特征，`cross_section` 可以生成依赖完整 panel 的
横截面状态；声明式市场源和框架 rank/aggregate/cross-section 输出仍由各自所有者生成。signal 阶段只组合已有列并返回
raw bool 意图及排序分数。仓库不保留 `_add_features()`、`_add_market_source_features()` 兼容别名，
也不允许信号阶段重跑特征或策略自行 finalization。

`template.py`、`factor_template.py` 和 `strategies/templates/examples/` 均为 `REFERENCE_ONLY` 公式型
参考，公式、日期和章节边界不是默认结构或修改边界。默认操作合同见
`.agents/skills/strategy-research/SKILL.md`，模板角色、作者 profile 和按需能力见
`strategies/templates/README.md`；普通 OHLCV 策略不要求先查询 capabilities、运行 scaffold 或独立
draft check。命令入口见本手册“Codex 策略生产”。

Codex 是项目策略生产核心。具体策略、`strategies/authoring/**`、`strategies/templates/**`、
`strategies/static_check.py`、策略 schema/protocol、canonical 策略工具和专项测试可以完整表达，
不受 Python 文件行数、圈复杂度、
函数/指标/条件数量棘轮约束，也不要求为通过维护性门禁而拆散一个连贯策略。该豁免只移除
size/complexity 约束。源码安全、敏感配置拒绝和输出目录隔离在所有 profile 下始终硬阻断；
编译、导入、loader、未来数据、schema、标准信号归属、行情行与 OHLCV 不变量等问题由静态诊断和
真实框架分阶段反馈，并使对应轮次不能作为达标结果。研究合同只在用户明确要求 promotion / sealed
validation 时进入任务；coverage、性能、回测可复现性和研究治理继续按各自阶段执行。精确路径由
`tools/maintainability_scope.py` 统一定义。

## 5. 行情所有权和生命周期

- `data.panel_contract.PanelContract` 统一拥有 panel 请求列/股票代码规范化、stock/date 主键排序唯一性、
  OHLCV 数值与不完整行策略、manifest fail-closed 校验；`data.market_panel` 保留稳定 Parquet reader
  facade、过滤和 preload 编排，不复制第二套 panel 合同。
- `backtest.evaluation.assess_broker_projection` 统一拥有 broker fills 的输入校验、现金流规范化、部分
  成交重建和实际交易段投影；`backtest.evaluation.assess` 只组合风险权重与评估摘要，旧 assess 导出位置
  保持不变。
- `backtest.orchestration.result_projection` 统一拥有 execution/artifact/TopN 投影和净值日志，
  `assessment_projection` 统一拥有显式 assessment source 到 summary 的分派；`runner` 保留模式路由、
  生命周期和输出发布顺序。
- `web.library_metadata_contract` 统一拥有本地源码 identity、目录边界和描述 manifest 的
  schema/hash fail-closed 校验；`web.library_runtime_batch` 统一拥有批量回测日期预检、progress lease、
  stock-basic scope、worker 收尾和失败状态发布。`web.library_metadata`、`web.library_runtime` 保留
  目录/单策略 facade 与稳定 API，并通过显式 callback 接线，不复制 catalog/detail/health 或 schema-v2
  缓存语义。
- `PricePanel` 在读取边界一次规范化并 seal 行情；`PanelIndex` 固定 stock/date offset、日期排列和同股
  next-row 关系。
- `ColumnStore` 只登记与 panel 等长的只读派生数组；`QuoteStore` 在组合执行中复用相同索引，不再拆出
  逐股 DataFrame 或维护第二份价格 cache。
- `core.caching.price_frame` 与 `core.caching.price_l2` 只服务读取/规范化工具，不是 curve/assess 的
  runtime facade 或执行路径选择器。
- `runtime_lifecycle.reset` 以固定、延迟导入的函数清单清理测试进程状态；没有动态 registry、模块导入期
  callback 注册或同进程多 run 并发保证。

并发运行应依赖相互隔离的完整进程和独立 `BacktestContext`，而不是共享可变策略、panel 或组合状态。

## 6. 性能原则

- 热路径优先局部变量、显式参数、结构化结果对象，不为抽象牺牲日线批量速度。
- `ArtifactPolicy.NONE` 是纯计算模式，不物化 daily/selected/candidate/backtest-summary 报告 DataFrame，
  也不写 result generation；`ArtifactPolicy.FULL` 只在组合执行完成后投影并发布完整产物。
- 两种 ArtifactPolicy 使用同一个 `SelectionBatch`、`QuoteStore` 和组合引擎，财务结果必须完全一致。
- Pydantic 行级校验默认关闭，仅在审计和排查中开启。
- 本地 Parquet panel 用于减少 MySQL 维护和读取成本。
- `panel.source` 只支持 `parquet`；批量执行始终从完整 Parquet panel 读取。
  `summary_table` 和 `auto` 已从运行时合同删除，不存在 panel source 兼容回退；需要从数据库构建
  panel 时先运行 builder，不能把数据库 reader 当作回测数据源。
- curve/assess 的股票池和执行日历分别读取本地 `stock_basic.csv`、`trade_calendar.csv`，默认与
  `panel.path` 位于同一目录。`LOCAL_DATA_DIR` / `SAMPLE_DATA_DIR` 优先覆盖整个数据目录；未设置时可用
  `STOCK_BASIC_PATH` / `TRADE_CALENDAR_PATH` 分别覆盖。运行时不从价格 panel 推导日历，也不调用
  TuShare。指数择时、板块指数和基准行情在没有本地 fixture 时由 AkShare 在线读取，所以 token-free 运行仍可能
  需要网络。`tools/build_panel_parquet.py` 在维护环境使用 TuShare 获取完整股票列表和开放交易日，
  从 MySQL 构建 panel，并把两个 sidecar 原子写到 panel 同目录。
- Panel manifest 当前使用 schema-v3；稳定 identity 由 `dataset_id`、`content_sha256`、`semantic_fingerprint`、
  `source_config_hash` 和 canonical manifest hash 组成。`created_at_utc`、绝对 `path`/`output`、
  `manifest_path` 和 `provenance` 只作溯源，不参与 identity；source config hash 也不包含输出路径。
  同一逻辑数据换目录或生成时间后 identity 不变，文件内容或逻辑覆盖范围变化会产生新的 identity。
- 普通回测使用当前 schema manifest/缓存身份，不重复读取整个 panel 计算 SHA-256。schema-v2 或缺少
  nested `source_config` 的旧 manifest 只能降级为 metadata fallback 并发 warning；不能 freeze、进入
  promotion/sealed strict validation 或正式 benchmark，必须先用当前 builder 重建。panel build/freeze、
  promotion/sealed 的严格 strategy validation 和正式 benchmark `verify-inputs` 执行完整内容 hash；
  snapshot 的 READY/current/manifest/size 损坏仍 fail closed。
  SHA-256 用于复现、版本追踪和缓存完整性，不是恶意篡改防护，项目不引入签名或 HMAC。
- 日常可变 panel 与冻结输入分开管理。`tools/manage_panel_snapshots.py freeze` 在
  `.staging/<uuid>` 完成 panel、manifest、READY 后整体发布到 `versions/<dataset_id>`；`activate`
  先完整校验再原子替换 `current.json`，失败不改变旧 current。
- 不完整必需 OHLCV 行统一由 `data.incomplete_ohlcv` 处理。正式配置
  `panel.incomplete_ohlcv_policy` 默认 `drop_warn`：丢弃前输出 `[OHLCV_INCOMPLETE]` 结构化诊断，
  记录输入/保留/丢弃行数、必需列及最多 5 个按股票、日期稳定排序的错误样本；`reject` 遇到任一
  不完整行立即失败。两种模式在全部行无效时都失败，不能生成空 panel 冒充成功。
- 单次读取的诊断同时保存在返回 DataFrame 的 `incomplete_ohlcv_diagnostic` attrs；
  `tools/build_panel_parquet.py` 会聚合批次统计并写入相邻 `.manifest.json` 的
  `incomplete_ohlcv_policy` 与 `incomplete_ohlcv`，作为可审计的丢弃证据。
- `tools/multi_strategy_backtest.py` 为每个策略创建独立子进程，默认单策略 wall-clock timeout 为
  1800 秒；timeout 记为结构化状态并继续下一个策略。每个结果立即 flush 到 `summary.csv` 并原子
  更新 `checkpoint.json`。Windows timeout 或 Ctrl+C 使用 `taskkill /PID <pid> /T /F` 清理整棵进程树；
  POSIX 使用独立进程组。默认 `ArtifactPolicy.NONE`，一致性核验不物化全量报告。

## 7. A 股交易语义

- V1 静态支持 `legacy`、`slot`、`slot_broker`、`broker`、`fixed_rebalance` 五个 engine id；不可变
  built-in registry 统一拥有 ID、惰性 factory 和通用 capability，`single` 不进入组合 engine，
  `fixed_rebalance` 只支持 `curve`。
- `legacy/slot/slot_broker` 共享 vectorized preset，但由 preset 显式选择 close/cash 记账和账本投影；`broker` 使用订单、成交和持仓账本；`fixed_rebalance` 消费目标权重 Decision。
- `fixed_rebalance` 在每次目标权重调仓前也应用共享 `trade_constraints`：停牌/无量、涨跌停和启用的成交量参与率会阻止或缩减对应成交；当日仍按可用收盘价估值。
- `fixed_rebalance` 的目标数量先按当日开盘价冻结，再按订单 phase 执行。`open -> close` 时开盘卖出资金可用于收盘买入；`close -> open` 时收盘卖出资金不能提前用于开盘买入。成交价只允许 `open`/`close`，`high`/`low` 会被拒绝，因为不能定义因果执行阶段。
- engine 通过 `SegmentAssessmentSource` 或 `LedgerAssessmentSource` 显式提供 assess 输入，评估与净值底层不再读取 engine 名称。
- 各引擎不是 parity 实现，成交、收益、回撤、交易数和资金利用率不要求一致。候选、基线或回归比较必须绑定相同 engine、相同 protocol hash、相同 resolved config 和相同 data identity。
- 默认验真协议中的 `broker_replay_full` 只是可选跨引擎观察，不是 legacy/broker 数值一致性 gate，也不替代同引擎比较。
- 默认 `run.signal_available_at=after_close`；收盘后生成或收盘后才可见的信号买入使用 `next_open`。
- `exec_buy_timing=signal_close` 仍需显式设置 `signal_available_at=before_close`，否则配置校验会报错。
- `exec_sell_timing=signal_close` 在 `after_close` 下仅可通过显式的
  `run.exec_allow_after_hours_fixed_price_sell=1` 开启，且 `backtest.universe_prefixes` 必须是
  非空的 `300/301/688` 子集。该模式把卖出抽象为科创板/创业板官方收盘价的盘后固定价格成交，
  不模拟盘后成交量、排队、部分成交、容量或冲击成本，因此不是成交保证；普通主板和混合股票池仍应使用 `next_open`。
- `portfolio.force_close_mode=mark_to_market` 是默认窗口末处理：持仓按收盘价估值，不写出卖出成交。
- `portfolio.force_close_mode=tradable_only` 会在窗口末尝试普通卖出，并继续遵守停牌、无量、涨跌停和成交量约束。
- `portfolio.force_close_mode=force` 保留旧强平行为，会绕过窗口末可交易性检查，仅用于复现旧基线。
- 涨跌停判定优先使用执行日行情的 `pre_close`；仅在该字段缺失或无效时才回退到前一条收盘价，避免除权除息日使用复权前后不一致的价格基准。
- T+1 顺延失败时不再回退为同日卖出；状态机会记录 `shift_fail`，持仓交由窗口末估值或后续扩展行情处理。
- 共享 V1 输出根由 `output_run_lock` 在一次会话的清理、回测、诊断、协议元数据和 generation 发布期间串行保护；锁等待上限可由 `BACKTEST_OUTPUT_LOCK_TIMEOUT_SEC` 配置。

常用性能命令：

```powershell
python tools/perf_smoke.py
python tools/hotpath_smoke.py
python tools/profile_backtest.py --case offline_smoke
python tools/benchmark_v1_panel_native.py verify-inputs
python tools/benchmark_v1_panel_native.py candidate --cases P0 --warmups 0 --repeats 1
```

`perf_smoke.py` 默认正式采样 3 次，并优先比较 `profile.backtest_elapsed_sec` 中位数；同时用 `psutil` 轮询主进程及全部后代，比较每次运行的进程树峰值 RSS 中位数。时间回退预算保持 20%，RSS 增长预算为 5%，任一基线缺失或非法都会失败。每次调用使用 `.tmp/jshs/perf-smoke/<run-id>/` 下的唯一 fixture 子目录，避免历史临时文件污染和 `output` 膨胀；报告仍保留端到端 `elapsed_sec`、setup 耗时和单样本最大 RSS，便于区分引擎回归与 Windows 文件系统/fixture 准备波动。full gate 在大规模 coverage 测试前运行微基准，预算与基线不因顺序调整而放宽。

`hotpath_smoke.py` 的 canonical baseline 使用 schema version 2，固定 `rows=5000`、`benchmark_rounds=3`、`repeat=5`、`warmup=3`、每批最少 `100ms` 和 `price_normalize/price_slice/parquet_l2_roundtrip` 三个 case。每批先回收并暂停循环 GC，用 `perf_counter_ns` 记录单次调用墙钟均值，并保留 `process_time_ns` CPU 诊断；每轮取 5 个样本的最小值，再按 case 取 3 轮最小结果。缺失、非法、测量协议/参数或 case 集不一致、非正/非有限墙钟耗时均硬失败，不会自动创建 baseline。只有维护者明确执行 `python tools/hotpath_smoke.py --update-baseline` 才能刷新完整基线；canonical 路径拒绝局部 case 或非默认参数覆盖，`--json-out` 未获该显式授权时也不能指向 baseline。

`benchmark_v1_panel_native.py` 实现本轮 breaking refactor 的 canonical financial digest schema v1 和
正式性能协议。`verify-inputs` 校验固定 universe、交易日历、行业 snapshot、panel manifest 和实际
panel SHA-256；`candidate` 只生成本地 wall/process-tree peak RSS 与财务 digest，永远不构成正式
验收；`compare-digests` 报告首个 stage/column/row 差异。正式命令必须提供两个独立 clean worktree：

```powershell
python tools/benchmark_v1_panel_native.py paired `
  --baseline-worktree <baseline-clean-worktree> `
  --candidate-worktree <candidate-clean-worktree>
```

任一工作树 dirty、输入/source hash 不符或 digest 不同都会在验收前失败。正式默认对 P1-P5 各预热
3 次、采集 15 对交替顺序样本并按固定 seed bootstrap；当前 dirty worktree 只能保留
`formal_eligible=false` 的 candidate 报告。

2026-08-31 的本轮实现改造按批准的精简 Web 产品口径收口：现有 27 个 Web owner 的 cache/source
健康检查、策略迁移回归和后端回归通过，Web 策略结果未被本轮重写，完整 `perf_smoke` 与
`hotpath_smoke` 均未发现性能回退。该结论关闭本轮实现计划；完整全引擎 15-pair wall/RSS A/B
仍是独立发布证据，不能由精简验收替代。

采用新 panel 时先执行 `manage_panel_snapshots.py freeze` 形成 immutable version，再由维护者审阅并
执行 benchmark 的显式 `freeze-inputs` 写入新的 spec、universe/calendar/board 及 raw/canonical
manifest identity；不保留旧的 materialize 别名。不得直接修改旧 spec hash 来“修绿”。旧冻结
panel 不在当前 Git 历史中时，新的 freeze 会开启新的 evidence series，不能继承旧 P1-P5 结论。

## 8. Artifact generation

本机存储按职责拆分：

- `output/`：调用方明确保留的回测结果、immutable generation、审计报告和研究证据。
- `.cache/jshs/`：可重建、可跨运行复用的模型、LibreOffice/Poppler/文档 QA 依赖，以及按
  Python/Numba 版本隔离的 Codex worker cache。
- `.tmp/jshs/`：formal worktree、公共仓库 smoke 副本、comparison/replay scratch 等可丢弃工作区。
- `output/logs/`：Web 服务、后台进程等运维日志；`<run-output>/run_meta/backtest_<run_id>.log`
  （默认 `output/pipeline/run_meta/`）是单次回测日志，随对应 run 保存，保持可追溯性，不参与运维日志
  保留期清理。

缓存、临时和运维日志根可分别用 `JSHS_CACHE_ROOT`、`JSHS_TMP_ROOT`、`JSHS_LOG_ROOT` 覆盖。路径解析与版本命名由
`core.local_artifact_paths` 统一拥有。查看路径、盘点旧 `output` 内容和清理过期临时文件：

```powershell
python tools\output_gc.py paths
python tools\output_gc.py migrate --older-than-hours 24
python tools\output_gc.py prune --older-than-hours 168
python tools\output_gc.py logs --retention-days 30
```

`migrate` 和 `prune` 默认只输出 JSON 计划，只有显式 `--apply` 才移动或删除；`prune` 还覆盖仓库
白名单内的 pytest、build、Python 工具缓存和 `.tmp/` scratch；`PIN`/`ACTIVE`、
未过期路径、链接和目标冲突均受保护。默认迁移不进入 `output/paper_archive/`、
`output/paper_experiments/` 或 `output/paper_release/`，避免改变既有研究证据。`logs` 将旧 Web/进程日志集中到
`output/logs/<component>/`，并只把超过保留期的运维日志列为删除候选。

写盘模式把 V1 后端产物发布到 release 隔离目录：

```text
output/artifact_generations/v1-schema-v2/
  .staging/<run_id>/
  generations/<run_id>/
  current.json
```

- direct `run_backtest()` 在 reporting 文件全部完成后立即发布 `run_result_only` generation。
- application session 先暂存结果，等 run metadata、compiled plan、research audit、robustness 和 artifact manifest 完成后再发布 `session_complete` generation。
- reporting 和 protocol writer 在写入点返回显式 `ArtifactSource`；semantic `catalog_key` 不再从目录、
  文件名或后缀反推。仍需裸路径的调用方从同一结果投影 `.path`，不会二次执行 writer。
- frozen `ArtifactSpec` 固定 owner/schema/writer/reader、media type、exact/template path rule 和
  cardinality。staging 先校验 key/path/cardinality/catalog/schema/size/hash，再写 `manifest.json` 和
  `READY.json`，最后 rename generation 并用 `os.replace` 切换 `current.json`；失败时旧 current 保持不变。
- reader 拒绝路径穿越、非法 generation id、未登记或 key/path 不匹配的 catalog、错误 cardinality、
  版本/身份不一致及 size/hash 篡改。
- 账本型引擎还发布 `portfolio_rejections.csv`，其中保留所有未成交订单（`skipped` 或 `rejected`）及原因；
  `portfolio_orders.csv` 仍是完整订单账本，`portfolio_fills.csv` 仅包含成交。
- 为兼容固定输出文件名，写入、staging 和清理同一输出根的 V1 运行使用跨进程 `.backtest_output.lock` 串行化；
  每个 run 仍先复制进自己的 generation staging 目录，再原子发布 `current.json`，因此并发 CLI/API 运行不会把另一运行的文件复制进本轮 generation。
- `run_log` 与 `run_events` 完成后仍可能追加，catalog 将其标为 `external_append_only`，不纳入 immutable hash generation。
- manifest shape、generation protocol 1 和 `v1-schema-v2` release id 保持兼容；旧 READY generation
  继续可读和可回切。

只读检查和显式回切：

```powershell
python tools\inspect_run_artifacts.py --generation-root output current
python tools\inspect_run_artifacts.py --generation-root output <generation-id>
python tools\manage_artifact_generations.py --output-root output list
python tools\manage_artifact_generations.py --output-root output inspect current
python tools\manage_artifact_generations.py --output-root output activate <generation-id>
python tools\manage_artifact_generations.py --output-root output prune --keep-last 3
```

`activate` 只原子切换已验证的 READY generation，不提供旧 engine runtime 开关，也不等同于真实 release rollback drill。Web strategy cache 使用同一底层协议，但在每个策略自己的 `web_cache/artifact_generations/v1-schema-v2/` 下维护独立 current。

generation prune 同样默认 dry-run，并保护 current、generation 内的 `PIN`、`--pin` 指定 ID、最近
`--keep-last` 代、未过期 staging、`ACTIVE` staging，以及损坏或无法解析的 current/READY 状态。
确认计划后才可追加 `--apply`。Web cache 使用对应入口：

```powershell
python web\tools\manage_cache_generations.py prune --keep-last 3
```

## 9. Web 策略库与维护台

启动：

```powershell
python -m web
```

Web 的主产品面仍是策略库：

- 前端主信息架构为策略首页、回测详情、策略对比和受限维护台。
- 策略研究 API 的 canonical namespace 是 `/api/strategies`，enhanced compare 使用
  `/api/strategies/compare/enhanced`。旧 `/api/library*` 与 `/api/compare/enhanced` 已退役并返回 404。
- 策略回测通过 `POST /api/strategy-runs` 提交，响应返回不可变 task id；状态只能通过
  `GET /api/strategy-runs/<task_id>` 查询。旧全局 `/api/backtest/run` 和 `/api/backtest/status` 已退役。
- 首页负责策略搜索、来源/状态筛选、排序和结果概览，并通过轻量弹窗发起单策略或全部策略回测。
- 首页统一展示回测进度，任务运行期间禁用重复提交，完成后自动刷新结果。
- 详情页展示指标、净值、收益、持仓和成交明细，并提供单策略重跑与导出。
- `/strategies/compare?names=a,b` 是主前端路由，展示 2-4 个策略的净值、超额、热力图、相关性和核心指标。
- 读取 `web/strategy_library/<name>/config.ini` 和 `strategy.py`。
- 通过主项目 V1 session facade 执行回测。
- schema-v2 cache 先进入 staging，严格校验 payload、manifest、READY、大小和 SHA-256 后才原子切换 current；reader 不回退到旧平面缓存。

`/admin` 提供受限维护台，可安装经过校验的 `.py/.zip` 策略、执行可恢复删除，以及触发固定的
行情/panel 和 GitHub fast-forward 更新。策略源码必须通过路径、大小、静态风险筛查与合同校验；覆盖和
删除会先移入 `web/data/admin/deleted_strategies/`。静态筛查不是沙箱，上传代码必须来自可信管理员，
运行时拥有 Web 服务进程的文件、网络和凭据权限；`WEB_ADMIN_TOKEN` 等价于代码执行凭据。维护面不
提供通用命令或任意文件 API。未配置 `WEB_ADMIN_TOKEN` 时管理 API 只接受 loopback 绑定、调用方与请求 Host；本机
反向代理若对外服务也必须配置 token。策略 config、cache、日志、run-event、回测提交与 task 状态都使用同一
鉴权并返回 `no-store`。远程调用必须通过
`X-Web-Admin-Token` 提供已配置 token。

TLS 反代必须显式配置 `WEB_PUBLIC_ORIGIN=https://...`；授权不读取 `Forwarded`/`X-Forwarded-*` 推断
客户端或公开源。远程维护只支持经 TLS 或受控 VPN/可信反向代理的部署，必须使用高熵 token、请求限速和受保护审计
日志，禁止通过明文 HTTP 发送 token。不可信策略需要由部署层提供独立进程或容器，并隔离文件系统、
网络、凭据和资源；当前 Web 不提供该执行模式，也不在应用内伪造外部协调器或沙箱。Flask
development 模式只允许 loopback；远程部署必须设置 `WEB_SERVE_MODE=production`、关闭 debug、配置
至少 32 字符 token，并使用受控线程数的 Waitress。

Web 不包含生成终端、替代引擎接口或研究脚本入口。

Web 回测/维护进度、owner lease 和互斥记录持久化到本地 SQLite，默认路径为
`output/web/task_state.sqlite3`；它用于本地审计、异常恢复和阻止 stale owner 写入，不构成受支持的
跨主机协调或策略隔离合同。内置启动器使用单进程：development 启用 threaded Flask 并固定
`use_reloader=False`，production 的 Waitress 线程数由 `WEB_THREADS` 控制，默认 4、范围 1 至 64。
同机外部 WSGI worker 只有共享 `WEB_TASK_STATE_DB` 时才受 SQLite owner lease 和事务互斥协调；
`WEB_TASK_HEARTBEAT_SEC` 默认 5 秒，`WEB_TASK_LEASE_TIMEOUT_SEC` 默认 120 秒。线程/任务协调不隔离
策略全局状态；不可信策略和跨主机共享协调必须由部署层独立进程、容器或外部服务承担。

全部 27 个 checked-in Web 条目都由各自目录独立拥有 `config.ini` 和 `strategy.py`；
`strategy.module` 固定为目录内相对路径 `strategy.py`。catalog、源码 hash、策略描述、缓存身份和
实际执行都解析到该目录文件，不接受 `strategy_library.*` dotted module。`/admin` 安装策略沿用同一
目录所有权合同，重命名、覆盖或可恢复删除只作用于目标 Web 目录，不修改根策略库。

策略作者的唯一公共入口、完整合同和高级能力边界见 `strategies/API.md`。
`strategy_description.json` 由 Web 外部的 LLM 源码审阅流程生成；Web 只读取结构化描述并校验
目录内源码 SHA-256，不解释或从 AST 推导策略语义。full gate 直接校验 Web 配置、描述与本地
source 绑定，不存在快照发布器或 publication manifest。源码发生任何变化时，必须在同一变更中刷新
对应描述的 `source.sha256`；这只是描述合同更新，不得借机修改策略公式、阈值、排序或交易时点。

27 个活动 Web 策略使用与前端相同的 `_run_single -> execute_web_backtest -> V1 session` 链验证。
2026-08-07 在本地 Parquet 有效窗口 `2026-01-01..2026-07-22` 的隔离复测结果为
`21 completed / 0 failed / 0 config_failed`；`no_signal` 在该检查中是合法执行结果，但本次没有出现。

### 9.1 因子只读工作区与 S8 边界

因子 Web owner 位于 `web/factor_library/<name>/`，由目录内 `factor.py`、`config.ini`、描述文件和独立
generation root 共同组成。`config.ini` 是因子 RunContract 的权威输入；`factor_runtime.config` 负责
defaults、invalid 校验、canonical hash 和源码/config mismatch。catalog、detail、health 读取同一 loader
并在身份不一致时 fail closed。当前只提供因子 catalog/detail/compare 的只读面，evaluate、管理 activate、
PortfolioExperiment 和 `/api/factor-runs` 仍拒绝请求。

M5 是当前示例：股票池只接受 `300`、`301`、`688` 前缀，排除 `600` 等主板代码；generation
`m5-example-v5` 的状态为 `healthy`、classification 为 `Diagnostic`，不能解读为真实绩效证据。

S8 的 `tools/strategy_migration_digest.py` 只冻结和比较显式的 `features`、`market`、`raw_signal`、
`topn` JSON 快照；`tools/strategy_migration_matrix.py` 默认只枚举 `web/strategy_library` 下的 27 个
Web owner，并在矩阵写入 `scope=web_strategy_library`。根 `strategy_library` owner 明确不纳入本轮迁移。当前
Web-only 基础诊断为 `27 captured / 0 blocked / 0 pending`，并已通过 typed runtime pair 升级为
`27 equivalent / 0 blocked / 0 pending`；equivalent 结论绑定同一 source/config/data/run identity 和
四阶段、financial exact digest。
`strategy_migration_web_pair.py` 已对 retired root 与 Web canonical owner 完成 27 个真实四阶段/financial
paired comparison；这是源码归属迁移证据。`strategy_migration_web_runtime_pair.py` 进一步证明
descriptor-owned `FeaturePlan -> DecisionProgram` 与接线前 Web runtime 的 27-owner stage/financial
digest exact 一致；S9 engine-level `DecisionBatch` 接线仍单独审计。

使用 `strategy_migration_matrix.py audit --matrix <matrix.json>` 可查看缺失的 run identity、阶段 digest、
financial digest 和 pending owner；run identity 按 owner 逐条解析，不能用一个全局窗口或 engine 代替。
使用 `strategy_migration_matrix.py bind --inventory <inventory.json> --identity-map <map.json> --output <matrix.json>`
可绑定显式 resolved identity；identity map 必须与 owner 集合一一对应，工具不会自行推断策略合同。
可先用 `strategy_migration_identity_map.py --inventory <inventory.json> --output <map.json>` 生成空模板；空模板
不能通过 bind 或 complete audit，必须由外部冻结证据逐 owner 填写。
使用 `strategy_migration_evidence.py record` 可登记单个 owner 的四阶段 manifest 和 canonical financial
manifest；登记结果固定为 `captured`，不会自动宣称 `equivalent`。
`strategy_migration_capture.py --output-dir <dir> --module <stock-local-module>` 是范围外 embedded fixture
诊断工具，不进入 Web-only matrix；它不更新生产路径，也不产生新旧 runtime 等价结论。
capture 的重复运行必须比较 stage 和 financial manifest digest；临时输出路径、生成时间等 provenance
不能进入 data identity。
`strategy_migration_capture_batch.py --matrix <inventory.json> --output-dir <dir>` 是范围外 root
stock-local 诊断工具；Web-only S8 使用 `strategy_migration_local_capture_batch.py`，批量任务不会用合成
行情补齐。`blocked` 不等价于通过，只有完整 stage/financial/identity 证据才可能进入后续比较。
`strategy_migration_index_fixture.py` 可把真实 AkShare index bars 冻结到显式 auxiliary data dir；配合
`strategy_migration_local_capture_batch.py --allow-index` 可捕获 Web owner 中依赖 index timing 的策略。index
fixture 的 provider、窗口、代码和文件 hash 会写入 owner data identity。`--require-complete` 只在全部 Web
owner 都具备 equivalent 证据时返回成功；当前 27 个 owner 已完成 equivalent audit。`inventory_only`、
`captured` 仍只表示较早阶段，不能单独当作迁移等价。

Web cache 检查、回切、重建和严格健康检查：

```powershell
python web/tools/manage_cache_generations.py list
python web/tools/manage_cache_generations.py inspect <strategy-name>
python web/tools/manage_cache_generations.py activate <strategy-name> <generation-id>
python web/tools/rebuild_cache_generations.py --report output/tools/web_cache_rebuild/final.json
python web/tools/check_strategy_library_health.py --strict --json
```

## 10. Codex 策略生产

Codex 是仓库内唯一主动策略研究 agent：

- `.agents/skills/strategy-research/SKILL.md`：一个策略文件反复修改、回测和停止的默认操作合同。
- `strategies/templates/iterative_template.py`：唯一默认代码起点；rule/factor 完整 panel 公式通过
  batch helper 一次调用写入 panel-native 数组，panel profile 直接返回同一数组合同。
- `python tools/codex_strategy.py backtest ...`：在可信本地独立进程中执行目标窗口回测，并把
  compile、import、loader、config 和 backtest 阶段结果结构化落盘。
- `python tools/codex_strategy.py fields --configured`：按需查看字段目录和当前配置请求的行情列；
  这不保证底层数据每行都非空。
- `python tools/codex_strategy.py capabilities --runtime v1 --id ... --json`：只在策略需要可选市场、
  择时、板块、风控或专家 full-panel 路径时查询，并同时查看标准 runtime 可用状态；
  `--available-only` 可只列当前 runtime 可执行项。
- `python tools/codex_strategy.py scaffold --name ... --profile <rule|factor|panel> --runtime v1`：按需生成
  中性结构。rule/factor 是 grouped panel 作者公式 + batch helper，panel 是 direct array hooks；它不是
  普通循环前置步骤。`--allow-unavailable-runtime` 只服务 schema 或自备程序化 runtime 工作。
- 独立 draft check 可用于定向诊断，也不是普通循环前置步骤。
- `python tools/codex_strategy.py backtest ... --promotion`、`validate ... --promotion` 和
  `python tools/codex_campaign.py ...`：仅在用户明确要求正式验证时进入。

旧 Agent/OpenClaw/MCP 兼容入口已删除，不再维护第二套 CLI、HTTP 或协议 surface。普通策略生产只
使用 skill 和 `tools/codex_strategy.py backtest`；campaign、一次 sealed holdout 与 Bonferroni 原型
的命令和当前身份/统计限制见 `docs/agent/CODEX_ONLY_WORKFLOW.md`。现有 campaign 不等于完整候选假设
冻结，不得单独支撑正式确认。

## 11. 验证

本地默认验证入口：

```powershell
python tools/verify_changed.py
python tools/verify_changed.py --execute
```

`verify_changed.py` 读取 `config/change-impact.json`，合并 staged、工作树和可选 `--base` 差异，输出
定向测试、专项 gate、权威文档和 required CI 计划。默认只规划，不启动重型命令；`--execute` 只运行可
自动化的本地 gate，策略目标回测等手工项会明确列出。未映射路径 fail closed，要求本地
`python tools/full_quality_gate.py --profile quick --gate-set required`。

`full_quality_gate` 有两个显式集合：`required` 固定包含产品正确性、全量产品测试、覆盖率、类型和前端
发布检查，由 `.github/workflows/full-ci.yml` 在每次 push/PR 运行；`additional` 固定包含 canonical
perf/hotpath 与带 `external_evidence` marker 的论文、D4、迁移和外部验证合同，只由定时/手工工作流运行。
发布候选必须使用同 SHA 的 `full --gate-set all`、必要的 TopN 和 release/D4 协议；本地规划器不能替代 CI。

pytest 会在测试模块导入前清除继承的产品配置、Web、数据源、性能和本地 artifact 环境变量，并把
`WEB_TASK_STATE_DB` 强制绑定到本次 basetemp；测试必须用 `monkeypatch` 或
`tests_support.temporary_env` 显式声明所需值。会话结束后宿主环境原样恢复。

常用专项命令仍可直接调用：

```powershell
python tests/test_offline_smoke.py
python tools/perf_smoke.py --quick
python tools/hotpath_smoke.py --quick
```

`--quick` 是本地诊断协议：减少预热、采样轮次和 hot-path case，只确认命令、输入和测量链能完成；它不
读取或更新 canonical baseline，也不提供性能回退证明。CI/full 和 release 仍使用不带 `--quick` 的正式
协议并 fail closed。

修改模板、scaffold、capability、策略公共 API、静态检查、Codex 工具或作者文档时必须运行：

```powershell
python tools/llm_authoring_gate.py
python -m pytest tests/test_web_strategy_panel_migration.py tests/test_retired_panel_paths.py -q
```

该门禁固定检查 rule/factor/panel scaffold、活动模板、公共作者材料、六个 canonical
`codex_strategy` 命令、结构化 `summary.json` 工具链和真实 offline 回测。它是未来版本的能力
保持门禁，不得以单独 compile、某个策略回测成功或删除对应测试替代。

因子运行时和 S8 离线证据的本地专项检查：

```powershell
python tools/factor_research_gate.py
python -m pytest tests/test_strategy_migration_digest.py -q
python tools/strategy_migration_matrix.py audit --matrix <equivalent-matrix.json> --require-complete
```

前两个命令验证候选因子合同、字段入口、token-free benchmark 以及离线 digest 工具；最后一个命令验证
27 个 Web owner 的等价矩阵完整性。它们不替代 S9 engine-level audit 或 clean-worktree 正式性能证据。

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
python tools/run_curated_regression.py --group llm_authoring
```

完整工程门禁：

```powershell
python tools/audit_ci_constraints.py
python tools/audit_python_dependencies.py --json-out output/tools/python_dependency_audit.json
python -m mypy --config-file mypy-v1-progressive.ini
python -m mypy --config-file mypy-v1-contracts.ini
$fullGateSha = git rev-parse HEAD
python tools/full_quality_gate.py --profile ci --gate-set required --include-web-build --json-out "output/tools/full_quality_gate/local-ci-$fullGateSha.json"
python tools/validate_full_gate_report.py "output/tools/full_quality_gate/local-ci-$fullGateSha.json" --expected-profile ci --expected-gate-set required --expected-commit $fullGateSha --require-web-build
```

additional 诊断/外部证据可独立运行：

```powershell
python tools/full_quality_gate.py --profile ci --gate-set additional
```

需要把固定 `2025-05-16` TopN 与 required Web 构建纳入同 SHA 本地证据时，使用 `all`，执行端和
校验端开关必须成对启用：

```powershell
$fullGateSha = git rev-parse HEAD
python tools/full_quality_gate.py --profile ci --gate-set all --include-web-build --include-topn-slice --json-out "output/tools/full_quality_gate/local-ci-topn-$fullGateSha.json"
python tools/validate_full_gate_report.py "output/tools/full_quality_gate/local-ci-topn-$fullGateSha.json" --expected-profile ci --expected-gate-set all --expected-commit $fullGateSha --require-web-build --require-topn-slice
```

TopN 输入来自本地运行时数据，因此只属于 offline engineering smoke；它不替代真实数据 A/B、
配对 RSS 或资金生产认证。启用后，full-gate 父进程先对 resolved 输入执行 SHA256、大小和 canonical
结果复算，再在 step summary 中绑定目标日期/TopN、`repo://` 仓库相对引用、输入 SHA256/大小、
行数和 preview。完整性要求是目标日期 `rows >= top`：`rows == 0` 为 `topn_slice_missing`，
`0 < rows < top` 为 `topn_slice_incomplete`，两者均非零退出且不能进入 promotion/full-gate 合格证据；
只有 `topn_slice_ok` 可以通过。clean checkout 缺少该输入时不在 CI 强制启用。

`--include-web-build` 会在 `web/frontend` 依次运行 `npm run test:unit`、
`npm run test:coverage:all`、`npm run build`，再从仓库根执行 bundle audit；四项均为 required
step。稳定白名单启用逐文件 statements `90%`、branches `80%` 门槛；全源门禁纳入全部可执行
TypeScript/Vue 源码并要求 statements `60%`、branches `50%`、functions `55%`、lines `60%`。
两份 coverage 报告分别写入 `output/tools/frontend_coverage/` 和
`output/tools/frontend_coverage_all/`，不写入受版本控制的源码目录。

裸 `python -m pytest` 的默认收集范围就是 `tests` 与 `web/tests`，与显式传入两棵测试树
等价。未传 `--basetemp` 时，每个 session 使用仓库 `_pytest_tmp/run_<id>` 下的唯一临时根，
并发 session 相互隔离并在结束时受控清理；显式 `--basetemp` 完全由调用方拥有，不套用
默认 run 生命周期，也不会回退到用户 Home。删除失败在本地发出 warning，在 CI 中使
session 失败。

CI/full 模式对主 V1 执行不低于 75% 的全局语句/分支联合覆盖率门槛，并复用同一 coverage JSON
执行 `config/coverage-groups-v1.json` 的六组精确 floor。tracked 产品 Python 文件必须唯一归组或
具名排除；缺报告、缺文件、重复归组、陈旧 pattern、未跟踪产品文件或 floor 回退都会 fail closed。
2026-08-07 完整 Python 套件为 `2429 passed / 2 skipped`，实测 overall
statement/branch/combined 为 `85.48 / 70.52 / 81.68`，活动 floor 为
`84.70 / 70.30 / 81.05`；六组 floor 依次为 contracts `84.91 / 72.50 / 81.90`、data/cache
`86.30 / 76.10 / 83.65`、execution `87.80 / 70.70 / 83.50`、orchestration
`87.50 / 70.90 / 83.30`、strategies `83.80 / 65.10 / 79.10`、Web
`81.90 / 69.10 / 78.50`。类型门禁依次执行 14 文件渐进 Mypy和 15 文件严格 V1 contract Mypy。
所有 profile 都直接校验 Web 配置、描述与目录内 source 绑定；CI/full 报告把分组 coverage 和
渐进 Mypy 作为 required steps。

portable schema-v2 报告记录运行前后 Git 身份，以 Python 可执行文件 SHA256/大小 token 绑定解释器，
并把 gate 临时路径和 TopN 输入分别序列化为 `gate-tmp://` 与 `repo://`。工作树未提交时仍记录 dirty
内容 hash，前后身份不一致会由 `worktree_stability` 步骤硬失败。validator 直接核对 canonical step
顺序、命令参数、cwd 和严格整数返回码，不信任报告自报的命令 fingerprint，并递归拒绝宿主绝对路径。
只有 SHA 绑定、起止 clean、identity stable 且 required steps 完整通过的报告可成为 release evidence；
dirty 报告只用于诊断。

默认策略验真协议中的两个 half case 是可重复 diagnostic，不是 sealed OOS。一次性 holdout claim
必须在 campaign shortlist 和入口策略文件冻结后，用未查看的 `sealed_holdout` protocol 执行；当前
campaign 尚未冻结依赖闭包和完整运行身份，统计检验也未做时间序列校准，因此不能据此直接声称
正式确认。详见 `docs/validation/strategy_validation.md`。
