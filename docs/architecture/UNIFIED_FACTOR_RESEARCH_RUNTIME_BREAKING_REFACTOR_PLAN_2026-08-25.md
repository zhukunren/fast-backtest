# 统一因子研究运行时破坏性重构计划

Status: DONE
Document ID: UFRR-BRP-2026-08-25
Opened: 2026-08-25
Depends-On: `docs/architecture/CURRENT_ARCHITECTURE.md`
Related: `docs/architecture/V1_PANEL_NATIVE_PERFORMANCE_BREAKING_REFACTOR_PLAN_2026-08-05.md`
Scope: 日线因子研究、共享特征计算、Codex 因子迭代、策略决策接线、执行引擎输入合同、Web 双研究
工作区、因子库 catalog/detail/compare/run、结果与性能协议
Authority: 拟议破坏性重构实施计划；当前运行事实仍只以 `CURRENT_ARCHITECTURE.md` 为准

本文定义尚未实施的目标架构和迁移协议。它允许破坏当前策略作者 API、panel 派生列合同、内部结果类型、
Codex 作者工具和模块边界，但不允许改变既有策略的金融语义、交易语义或当前数据事实。实施期间不提供
旧/新 runtime 配置开关、生产 shadow、兼容 fallback 或长期 adapter。候选代码在原子切换前只能由专项
测试和 benchmark 调用。

## 0. 决策摘要

本计划固定以下方向：

1. 因子研究留在主项目，不建立第二套数据、panel、交易日历或回测项目；
2. 当前回测内核下方重建一个共享 Quant Runtime，因子评价和策略决策成为并列消费者；
3. 因果特征与未来标签使用不同引用类型、不同 store 和不同执行阶段；
4. 标准计算使用可编译 Feature Graph，复杂算法通过显式声明依赖和时间语义的 CustomKernel 扩展；
5. 当前只有静态股票快照，不宣称具备逐日 PIT 股票池或已控制幸存者偏差；
6. 因子理论评价不调用成交引擎；只有显式 Portfolio Experiment 才进入交易执行；
7. Codex 始终修改同一个因子模块、运行同一个固定命令，并按 Invalid / Unmet / Passed 停止；
8. 全部活动策略迁移和金融 digest 精确等价后一次切换，随后删除旧合同和旧实现；
9. 性能阈值、数据身份和参考结果在 S0 冻结，候选代码无权修改或放宽；
10. 同一 Web 应用提供策略研究和因子研究两个独立工作区，共享壳、鉴权、任务协调和 generation 基础设施；
11. 策略与因子使用独立 catalog、route、API、result schema 和 cache root，不使用可选字段大联合；
12. 当前已撤销的增量 `factors/`、`factor_library/` 和 `codex_factor` 原型不构成本计划实现基础。

## 1. 目标与完成定义

目标不是在现有 backtest 后追加 IC 函数，而是建立一个共享、确定性、位置对齐的量化计算运行时，使同一
因果特征只计算一次，并能同时被因子评价与策略决策消费。

完成必须同时满足：

- 一个 `RunContract` 固定数据、股票池、决策时点、窗口、标签、预处理、指标和阈值；
- 一个 `RowSpace` 统一拥有每行的资产、日期和位置身份；
- Feature Compiler 在类型和依赖图层面拒绝任何 LabelRef；
- 未来收益只在因果特征全部完成后由 Label Compiler 生成；
- IC、RankIC、分层和中性化与独立 pandas 参考实现逐日一致；
- 当前全部活动策略的 feature、signal、TopN、成交、费用、现金、持仓和净值 digest 精确一致；
- 单次 run 只读取和 seal 一次 panel，多因子、多 horizon 共享基础列、公共节点和标签；
- 用户可以在同一 Web 应用中切换策略研究和因子研究，并进入互不污染状态的独立 catalog/detail/compare；
- Web 因子库只读取已发布的 FactorRunResult generation，运行状态通过带 task id 的 typed task API 查询；
- 策略和因子的 Web cache schema、current pointer 和健康检查独立，不能相互解析或激活；
- 热路径不做逐股 DataFrame、split/concat、键 merge 或作者回调中的隐式全局配置读取；
- 生产导入图只有一条新路径，旧符号、adapter、配置和文档引用为零；
- 正式 clean-worktree 正确性和性能协议全部通过；
- `Passed` 明确限定在固定静态股票池证据等级，不被描述为 PIT 或未来有效性证明。

## 2. 当前约束与非目标

### 2.1 已知数据约束

当前数据只支持固定 `stock_basic.csv` 快照、固定 panel 和交易日历。没有可靠的逐日历史股票池、逐日 ST
状态或完整退市历史，因此：

- S0-S12 不要求实现 `PointInTimeUniverseProvider`；
- 唯一生产 provider 是 `StaticSnapshotUniverseProvider`；
- 若现有字段包含可靠上市/退市日期，可以提供 `listing_window_filtered` 附加 mask，但不得标记为完整 PIT；
- 所有结果必须记录 `point_in_time_universe=false` 和 `survivorship_bias_controlled=false`；
- promotion 或外部验证若要求 PIT 股票池，应返回明确的 `unsupported_evidence_tier`，不能静默降级。

### 2.2 非目标

本轮不实现：

- 分钟、Tick 或订单簿数据；
- 分布式集群、GPU 调度或跨机器 Feature Store；
- 通用机器学习训练平台、模型注册中心或在线推理服务；
- 实时因子监控、自动交易执行服务或浏览器内 Codex 终端；
- 把策略和因子塞进同一种 catalog item、detail payload 或 compare result；
- 自动参数搜索、遗传搜索、贝叶斯优化或无上限候选池；
- 逐日 PIT 股票池数据采购或历史数据重建；
- 用研究分层收益替代可成交组合回测；
- 在切换后保留旧策略 runtime 供配置选择。

## 3. 目标架构

```text
RunContract
  dataset / static universe / decision time / window / labels / metrics / objectives
        |
        v
Application Composition Root
        |
        +--> data readers --> DatasetSnapshot + TradingCalendar + UniverseMask
        |                                      |
        |                                      v
        +-------------------------------> Panel Runtime
                                               |
                                               v
                                      Research Plan Compiler
                                               |
                         +---------------------+---------------------+
                         |                                           |
                         v                                           v
                  Feature ExecutionPlan                       Label ExecutionPlan
                         |                                           |
                         v                                           v
                    FeatureStore                                LabelStore
                         |                                           |
             +-----------+----------------+                          |
             |                            |                          |
             v                            v                          |
      FactorDefinition             DecisionProgram                  |
             |                            |                          |
             v                            v                          |
      Factor Evaluator              DecisionBatch                   |
             ^                            |                          |
             |                            v                          |
             +----------------       Execution Engine               |
                                   fills / cash / NAV                |
```

LabelStore 只对 Factor Evaluator 可见。DecisionProgram 和 Execution Engine 的类型签名不能接收 LabelRef
或 LabelStore。需要评估可交易因子组合时，由显式 `PortfolioExperimentSpec` 把 FeatureRef 转为
DecisionProgram，再进入现有交易执行语义；该结果与理论分层收益分开保存。

## 4. 目标模块边界

拟议目录如下，名称在 S0 结束时冻结：

```text
core/                         通用异常、身份、hash、原子产物和基础设施
data/                         snapshot、panel、calendar、stock_basic 的 IO 与规范化
quant_runtime/
  contracts.py               RunContract / typed refs / result envelope
  row_space.py               asset/date row identity and permutations
  stores.py                  BaseColumnStore / FeatureStore / LabelStore
  universe.py                UniverseProvider / masks / evidence tier
  time_semantics.py          observation and decision timestamps
  planning/
    compiler.py              dependency validation and phase separation
    execution_plan.py        immutable compiled plans
    memory_plan.py           lifetimes, buffer reuse and release points
  features/
    graph.py                 FeatureNode / FeatureRef / output definitions
    kernels.py               standard stock-local kernels
    custom_kernel.py         constrained extension contract
  cross_section/
    kernels.py               rank, winsorize, zscore, buckets, neutralization
  labels/
    graph.py                 LabelNode / LabelRef
    horizons.py              calendar-exact HorizonMap and return labels
factor_runtime/
  contracts.py               FactorDefinition / FactorRunResult
  authoring.py               scaffold and static checks
  evaluator.py               IC, RankIC, layers, exposure and decay
  objective.py               fixed qualification contract
  reporting.py               structured artifacts
strategies/                   StrategyDefinition / DecisionProgram authoring surface
backtest/                     selection, execution, fills, portfolio, metrics and NAV
app/                          composition root and session lifecycle
web/
  shared/
    task_coordinator.py       typed factor/backtest tasks and resource leases
    generations.py           shared immutable generation primitives
    security.py              auth, path confinement and response policy
  domains/
    strategies/              strategy catalog, cache, runtime, routes and exports
    factors/                 factor catalog, cache, runtime, routes and exports
  strategy_library/          Web-owned strategy source/config/result directories
  factor_library/            Web-owned factor source/config/result directories
  frontend/src/
    app/                     workspace shell and route ownership
    features/strategies/    strategy catalog/detail/compare/admin UI
    features/factors/       factor catalog/detail/compare/admin UI
    shared/                  common controls, tables, charts and task status
tools/codex_factor.py         factor authoring facade
tools/codex_strategy.py       strategy authoring facade
```

导入方向固定为：

- `quant_runtime` 只依赖 `core`、NumPy 和明确允许的数值依赖，不导入 app/backtest/web/tools；
- `data` 只负责 IO 和规范化，不计算研究指标或交易决策；
- `factor_runtime` 依赖 `quant_runtime`，不导入 backtest engine；
- `strategies` 依赖 `quant_runtime` 公共 API，不导入 factor evaluator 或 engine 实现；
- `backtest` 消费 Quant Runtime 发布的只读行情和 DecisionBatch，不调用作者源码；
- `app` 是唯一可以同时组合 data、quant_runtime、factor_runtime、strategies 和 backtest 的层；
- `web.domains.factors` 只消费 factor_runtime facade 和 FactorRunResult read model，不导入 strategy catalog；
- `web.domains.strategies` 只消费 app/backtest facade 和 BacktestRunResult read model，不导入 factor evaluator；
- `web.shared` 只提供无领域指标的鉴权、任务、generation、响应和前端通用组件；
- `tools` 只调用 app/factor_runtime 的稳定 facade，领域层不得反向导入工具。

## 5. 核心合同

### 5.1 RunContract

`RunContract` 是每轮研究唯一身份，至少包含：

- dataset id、content hash、semantic fingerprint 和 manifest hash；
- 静态股票快照 hash、代码清单 hash、过滤规则和 evidence tier；
- start/end、读取 lookback、最大 label tail 和交易日历 identity；
- observation time、decision time 和价格调整口径；
- Feature Graph hash、CustomKernel source hash 和参数；
- factor direction、预处理、中性化、grouping 和缺失值规则；
- label price、horizons、benchmark 和 exact/missing horizon policy；
- quantiles、tie policy、权重、minimum breadth 和指标定义；
- qualification horizon、阈值和严格/非严格比较符；
- runtime/compiler/kernel schema version。

首个有效 run 之前必须解决所有会改变结果的歧义。迭代期间 `RunContract` hash 不得变化；变化意味着新研究
任务，而不是当前候选的下一轮。

### 5.2 RowSpace 与 stores

`RowSpace` 是一次 run 内不可变的行身份，拥有：

- stock-major `asset_id_by_row` 和 `asset_offsets`；
- date-major `rows_by_date`、`date_id_by_row` 和 `date_offsets`；
- normalized stock codes 和 trading dates；
- 每个 horizon 的 calendar-exact target row map；
- 静态 UniverseMask、字段 AvailabilityMask 和可选 EligibilityMask。

`BaseColumnStore` 只保存 seal 后输入列；`FeatureStore` 只保存因果派生列；`LabelStore` 只保存未来标签。
三者禁止覆盖、别名写共享、可写 view 和跨 owner 注册。所有输出都与同一 RowSpace 等长。

### 5.3 Feature Graph

每个 `FeatureNodeSpec` 声明：

- node id、operation id 和参数；
- typed FeatureRef 输入；
- required raw fields；
- lookback 和 warmup；
- `stock` 或 `cross_section` scope；
- observation/availability semantics；
- output dtype、null policy 和 deterministic flag；
- kernel schema/version。

Compiler 负责拓扑排序、公共子表达式消除、lookback 合并、字段投影、dtype 检查、列所有权、prefix
causality 路由和内存生命周期。标准图不允许 Python closure、隐式配置、文件 IO、网络或运行期全局状态。

### 5.4 CustomKernel

DSL 不覆盖所有研究算法。`CustomKernel` 允许 NumPy/Numba/Python 数值实现，但必须显式声明与标准节点相同
的输入、输出、scope、lookback 和时间语义，并满足：

- 输入只能是只读 BaseRef 或 FeatureRef；
- 返回定长、确定 dtype 的位置数组；
- 无文件、网络、子进程和环境读取；
- stock scope 通过单股隔离检查；
- stock/cross-section scope 都通过重复性、输入顺序和 prefix causality；
- source hash 进入 RunContract 和缓存 key。

### 5.5 Label Graph

Label Compiler 在 FeaturePlan 执行完成后独立运行。`LabelNodeSpec` 可以读取 BaseColumnStore、TradingCalendar
和 HorizonMap，但其 LabelRef 不能转换成 FeatureRef。未来收益必须定义：

- signal date 和 target date；
- current/target price fields；
- adjusted/unadjusted policy；
- exact trading-day horizon；
- suspension、缺目标行情、非正价格和 terminal row 处理；
- benchmark excess-return policy。

简单使用同股下一条记录不构成 horizon 语义；目标日期必须由交易日历确定，并验证目标行确实属于该日期。

### 5.6 FactorDefinition 与 DecisionProgram

`FactorDefinition` 引用一个 primary FeatureRef 和可选 exposure FeatureRefs，声明方向、预处理、中性化和评价
合同。它不拥有标签计算。

`DecisionProgram` 只消费 FeatureStore、UniverseMask 和当前时点行情，返回候选、退出意图、排序或目标
权重。它不拥有成交、T+1、涨跌停、停牌、费用、现金、持仓或 NAV。

## 6. 静态股票池证据合同

`UniverseProvider` 保留可扩展接口，但本轮只实现：

```text
StaticSnapshotUniverseProvider -> aligned UniverseMask
```

每个结果必须写入：

```json
{
  "universe_mode": "static_snapshot",
  "point_in_time_universe": false,
  "survivorship_bias_controlled": false,
  "evidence_tier": "static_universe",
  "stock_snapshot_sha256": "...",
  "stock_code_list_sha256": "..."
}
```

若存在上市/退市日期过滤，额外写 `listing_window_filtered=true` 和字段来源，但 evidence tier 仍为
`static_universe`。普通 `Passed` 只能解释为“在固定静态股票池和数据快照下通过固定研究目标”。文档、CLI
和 Web 不得省略该限定。

## 7. 因子指标语义

### 7.1 IC 与 RankIC

- 每个 signal date 在 UniverseMask、AvailabilityMask 和有效 label 的交集上计算横截面指标；
- IC 是因子与 forward return 的 Pearson correlation；
- RankIC 是平均 tie rank 后的 Spearman correlation；
- 因子方向在评价前统一为“数值越高，预期收益越高”；
- 少于 `minimum_breadth`、任一侧零方差或数值非法时，该日指标为 missing，不补零；
- `ic_ir` 固定定义为 `mean(daily_ic) / sample_std(daily_ic)`；
- annualized ICIR 单独命名并记录 annualization 公式，不能覆盖 `ic_ir`；
- valid dates、coverage、正 IC 比例和缺失原因必须同时输出。

### 7.2 分层收益

- 每日只使用当日因子排序，不读取 label 决定分组；
- 默认按有效样本等数量分层，稳定 tie 由 normalized stock code 决定；
- 每层输出 count、equal-weight return 和可选显式权重版本；
- long-short 固定为最高方向层减最低方向层；
- horizon 大于 1 时，重叠 forward returns 不直接复利成可交易净值；
- 可交易分层组合必须通过 PortfolioExperiment 进入执行引擎并生成独立 BacktestRunResult。

### 7.3 中性化

- 中性化是 signal date 截面回归残差，不允许全样本回归；
- exposure 的标准化、截距、权重、行业 dummy、缺失值和 rank-deficiency policy 必须进入合同；
- 每日输出样本数、矩阵秩、condition diagnostics 和失败原因；
- 中性化前后都可评价，但必须使用不同 FactorDefinition hash；
- 当前没有可靠历史行业或规模暴露时，不得虚构 exposure；该能力明确返回 unavailable。

## 8. Codex 因子迭代工作流

用户入口与策略入口分开，内部共享 worker、RunContract、artifact 和状态机：

```powershell
python tools/codex_factor.py fields [--configured]
python tools/codex_factor.py scaffold --name <name>
python tools/codex_factor.py check --module factor_library.generated.<name>
python tools/codex_factor.py evaluate `
  --module factor_library.generated.<name> `
  --start-time <yyyymmdd> --end-time <yyyymmdd> `
  --horizons 1,5,10,20 --objective-horizon 5 `
  --min-mean-rank-ic <threshold> --min-rank-ic-ir <threshold>
```

普通循环固定为：

1. 把用户请求编译成一个固定 RunContract 和一条精确 evaluate 命令；
2. 新任务只创建一个 `factor_library/generated/<name>.py`；
3. Codex 自由重写同一模块中的 FactorDefinition、Feature Graph 或 CustomKernel；
4. 每次修改后直接运行同一个 evaluate 命令；
5. 先读本轮 `summary.json`，其余产物按下一次修改需要读取；
6. Invalid 修复同一文件；Unmet 修改表达式后重跑；Passed 立即停止；
7. 不在普通循环中创建候选池、campaign、自动 rollback、promotion 或 sealed holdout；
8. 用户明确要求正式验证时才进入冻结源码和独立窗口协议。

结构化产物至少包括：

- `summary.json`；
- `run_contract.json`；
- `execution_stages.json`；
- `factor_definition.json`；
- `causality.json`；
- `factor_metrics.json`；
- `daily_ic.parquet`；
- `layer_returns.parquet`；
- `exposure_report.json`；
- `source.py` 和 source hash；
- 数据、股票池、日历和 runtime identity。

分类语义：

- **Invalid**：compile、import、schema、dependency、PIT/availability、causality、RowSpace、label、numeric 或
  invariant 失败；指标不计入目标；
- **Unmet**：所有有效性检查通过，但任一固定目标未达标；
- **Passed**：所有固定目标通过，且 evidence tier 明确为 `static_universe`；
- **Diagnostic**：没有提供资格阈值，只生成报告，不能保存为合格结果。

## 9. 策略与执行接线

因子研究通过后，不自动成为策略。显式 `PortfolioExperimentSpec` 固定：

- FactorDefinition hash；
- rebalance frequency、TopN、候选扩展和权重；
- entry/exit timing；
- 可成交性、费用、滑点、风险和组合参数；
- 与因子评价相同的数据、股票池和窗口身份。

它生成 DecisionProgram 并进入现有执行语义。理论 FactorRunResult 与可交易 BacktestRunResult 使用共同
RunEnvelope，但 payload 类型完全分离。因子评价不得从交易配置隐式读取费用或 TopN，执行引擎也不得读取
IC 或未来标签。

## 10. Web 双研究工作区与因子库

### 10.1 产品壳与路由

Web 保持一个 Flask 服务和一个 Vue 应用，不启动第二套因子服务器。应用壳提供明确的一级工作区切换：

```text
急速回测
  [策略研究] [因子研究]                         [管理后台]
```

两个入口是工作型导航，不是营销首页。路由固定为：

```text
/strategies                    策略 catalog
/strategies/:name              策略详情
/strategies/compare            策略对比
/factors                       因子 catalog
/factors/:name                 因子详情
/factors/compare               因子对比
/admin                         受限管理后台
```

`/` 在切换发布后跳转到 `/strategies`。策略和因子分别拥有筛选、排序、选择、scroll restore 和 compare
状态；切换工作区不能携带另一领域的选中项或 query 参数。detail 返回地址只允许同 origin 且属于对应工作区。
旧 `/strategy/:name`、`/compare` 和 `/api/library` 只在迁移工具中识别，不保留长期运行时兼容路由。

### 10.2 Web 因子目录所有权

CLI 工作候选位于 `factor_library/generated/`。进入 Web 因子库是显式 publish 动作，每个 Web 因子目录
独立拥有源码、配置、描述和 immutable generations：

```text
web/factor_library/<name>/
  factor.py
  config.ini
  factor_description.json
  web_cache/
    current.json
    latest_attempt.json
    artifact_generations/<release-id>/generations/<generation-id>/
```

`factor_description.json` 必须绑定 `factor.py` source hash；`config.ini` 固定 RunContract 的可配置输入，不能
引用目录外源码。上传、publish、覆盖、重命名和可恢复删除沿用可信管理员模型，但实现归
`web.domains.factors`，不得调用策略管理私有函数。

策略继续使用 `web/strategy_library/<name>/`。两个 library root 使用不同 release id、artifact catalog、
current pointer validator 和 health check。共享 generation primitive 只处理原子 stage/publish/activate 和
manifest 完整性，不解释领域 payload。

Factor Web generation 至少包含：

- `meta.json`；
- `factor_summary.json`；
- `run_contract.json`；
- `factor_metrics.json`；
- `daily_ic.json` 或有界 Web projection；
- `layer_returns.json`；
- `horizon_decay.json`；
- `exposure_report.json`；
- `causality.json`；
- source/config/description identity。

完整逐行 factor values 默认不进入 Web cache，避免把千万行研究中间数据复制到每个目录。需要因子相关性时，
由 compare worker 读取受控内部 artifact 或发布预计算 compact correlation，不通过 catalog API 暴露全量
行值。

### 10.3 API 与 read model

切换后的领域 API 对称但不共用 payload：

```text
GET  /api/strategies
GET  /api/strategies/<name>
GET  /api/strategies/<name>/net-value
GET  /api/strategies/<name>/trades
GET  /api/strategies/<name>/holdings
GET  /api/strategies/compare?names=...
POST /api/strategy-runs

GET  /api/factors
GET  /api/factors/<name>
GET  /api/factors/<name>/ic
GET  /api/factors/<name>/layers
GET  /api/factors/<name>/exposures
GET  /api/factors/compare?names=...
POST /api/factor-runs

GET  /api/tasks/<task-id>
POST /api/tasks/<task-id>/cancel
```

`StrategyCatalogItem`、`StrategyDetail`、`FactorCatalogItem` 和 `FactorDetail` 是不同 schema。可以组合一个只含
name/title/source version/current generation/status 的通用 identity，但不能建立包含几十个可选指标的
`LibraryItem` union。TypeScript 类型、Python response model 和 schema tests 同样分离。

Factor catalog item 至少提供：

- name、title、family、hypothesis 和 source version；
- generation/status/classification；
- evidence tier 和静态股票池限制；
- objective horizon、mean IC、mean RankIC、ICIR、RankIC IR；
- mean long-short return、valid dates、coverage；
- neutralization state、evaluation window 和 last run time；
- RunContract comparability digest。

Catalog API 只返回首屏摘要，不嵌入每日 IC、全部分层记录或完整 diagnostics。详情子资源按需加载，延续当前
策略详情首屏摘要与重明细分离原则。

### 10.4 因子页面

因子 catalog 是独立密集工作面，提供：

- 搜索 name/title/hypothesis；
- family、status、evidence tier、horizon、neutralization 和 evaluation window 筛选；
- mean RankIC、RankIC IR、long-short、coverage 和更新时间排序；
- 单个、选中或全部因子的 evaluate 操作；
- 2-4 个可比因子的 compare selection；
- Invalid、Unmet、Passed、Diagnostic 和 stale generation 的明确状态。

因子详情至少包含：

- 概览：hypothesis、方向、字段、lookback、scope、静态股票池限制和目标检查；
- IC：每日 IC/RankIC、滚动均值、正值比例、coverage 和缺失原因；
- 衰减：各 horizon 的 mean IC、RankIC、IR 和 long-short；
- 分层：各层收益、样本数、单调性和最高减最低层；
- 暴露：中性化前后指标、exposure、rank/condition diagnostics；
- 合同：RunContract、数据/股票池/日历/source hashes；
- 有效性：causality、schema、numeric 和 stage diagnostics；
- generations：当前版本、历史 ready generations、失败 attempt 和管理员 activate；
- 明确的“创建可交易组合实验”命令入口，不把理论因子结果伪装成净值回测。

因子对比只接受 2-4 个名称。比较层先校验 dataset、静态股票池、窗口、决策时点、label、horizons、
quantiles、neutralization 和 metric schema；不一致时返回结构化 comparability diagnostics，不在同一图表中
直接比较。首版对比包括核心指标、horizon decay、layer spread 和每日 IC/RankIC 曲线；factor-value
correlation 只有在受控 artifact 可用时展示。

### 10.5 任务协调

当前单一 backtest progress 状态升级为 typed task：

```text
ResearchTask
  task_id
  kind = strategy_backtest | factor_evaluation
  target_names
  run_contract_hash
  status / stage / progress / error
  submitted_at / started_at / finished_at
  owner / lease / cancellation
```

策略和因子提交 API 返回 task id，前端只轮询该任务。默认同一 Web 进程只允许一个占用
`panel_cpu_memory` lease 的重任务，避免策略与多因子同时物化 panel 导致 RSS 失控；catalog、detail 和历史
generation 读取不受影响。未来只有在正式内存 profile 证明安全后才能提高并发度。

任务完成后，各领域 runtime 只向自己的 library root 发布 generation。失败只更新 `latest_attempt.json`，
不能移动 current pointer；取消、超时和进程树清理必须产生结构化终态。共享 coordinator 不解析 IC、成交或
净值，只管理状态与资源租约。

### 10.6 鉴权、管理和健康检查

浏览 catalog/detail/compare 可以沿用当前只读访问策略。运行、上传、覆盖、重命名、删除、activate、缓存
重建和源码查看继续属于 sensitive API，使用现有 session token、CORS、body limit、path confinement 和
审计日志。Factor source 仍是可信 Python，不把 Web worker 描述为恶意代码 sandbox。

管理后台在同一 `/admin` 下提供独立的“策略管理”和“因子管理”视图。因子管理支持 publish/upload、健康
检查、运行、重命名、可恢复删除、generation inspect/activate；不复用策略配置 parser 或把 factor source
写进 `web/strategy_library`。

健康检查分别验证：

- 目录命名和 source/config/description 所有权；
- source hash 与描述绑定；
- RunContract 和 result schema version；
- current pointer、manifest、required artifacts 和 payload；
- evidence tier 和静态股票池 limitation 字段；
- stale source/config identity；
- 目录外模块、路径穿越、未知 artifact 和跨领域 release id。

## 11. 性能设计

### 11.1 数据布局

- canonical 存储保持稀疏长 panel，不默认展开完整 asset x date dense 矩阵；
- 基础列按 stock-major 连续布局，rolling 使用 asset offsets；
- 横截面通过 rows_by_date/date_offsets 间接访问，不复制整份 panel；
- 所有派生列保持 RowSpace 顺序，禁止按键 merge；
- dense block 只能是单个 kernel 的有界临时 view，由 MemoryPlan 负责释放；
- dtype 由节点合同声明，不自动把现有金融计算降为 float32。

### 11.2 编译与内存

- Compiler 做公共子表达式消除，同一 rolling/return/rank 节点只执行一次；
- MemoryPlan 依据引用计数复用临时 buffer，并在最后消费者完成后释放；
- 命名 Feature outputs、Factor outputs 和明确 cache nodes 才跨阶段保留；
- LabelStore 按请求 horizons 生成，不物化未请求标签；
- 多 FactorDefinition 可以在一个 run 中共享 FeatureStore 和 LabelStore；
- 跨 run 内容缓存只在冷路径正确性完成后实施，key 必须绑定完整 RunContract identity。

### 11.3 并发

- 单个 run 默认单进程，标准 NumPy/Numba kernel 可在固定线程协议下并行；
- 不创建逐股 Python worker 或逐因子 panel 副本；
- 多任务并行位于 run 外层，Windows 使用只读 mmap 或可验证共享内存减少 panel 复制；
- CustomKernel 的并发、随机数和线程数必须显式声明；默认 deterministic single-thread；
- 未经 profile 证明，不引入 GPU、Dask、Ray 或进程池。

## 12. S0 正确性与性能冻结

任何生产接线前必须完成 S0。冻结输入和结果至少包括：

- 当前活动策略的真实 loader 清单、合同、源码 owner 和 Web snapshot 关系；
- 固定 panel snapshot、stock_basic、trade_calendar、配置和全部文件 hash；
- 现有 feature、market columns、signals、TopN、trades、ledger、equity 和 metrics digests；
- vectorized、broker 和 fixed-rebalance 的代表场景；
- 已知解析答案的 synthetic factor oracle：完美正/负 IC、ties、NaN、零方差、缺日、停牌和短历史；
- 中性化 oracle：满秩、共线、缺 exposure、行业分组和最小样本；
- horizon oracle：1/5/10/20 日、缺目标日、terminal row 和非连续资产记录；
- pandas reference evaluator 的逐日输出和 canonical digest；
- 当前策略 Web catalog/detail/compare/API schema、cache generation、任务状态和关键前端路由 fixture；
- 冷启动、单因子、多因子、多 horizon、中性化和策略回测的 wall/CPU/peak RSS；
- Python、依赖、CPU、内存、线程和 NumPy/BLAS identity。

S0 结束时冻结性能阈值。现有 backtest 继续使用当前 canonical 回退预算；新 factor workload 的最低改善目标
根据同一机器上的 reference profile 固定。S0 后不得用候选结果修改 workload、阈值或样本。

## 13. 实施阶段

### S0：冻结身份、金标准和迁移清单

代码动作：只增加 freeze/benchmark 工具和测试 fixture，不接生产。

退出条件：两个 clean baseline worktree 重复运行产生相同 digest；全部活动策略和 Web owner 已枚举；性能
阈值、factor oracle 和 reference evaluator 已冻结。

### S1：RunContract、RowSpace 和 typed stores

代码动作：建立 `quant_runtime` 最小合同、StaticSnapshotUniverseProvider、时间语义、RowSpace、三个 store
和 typed refs；只由聚焦测试调用。

退出条件：键、排序、缺日、horizon map、只读、ownership 和静态股票池 identity 测试通过；LabelRef 无法
注册到 FeatureStore。

### S2：Feature Compiler 与 MemoryPlan

代码动作：实现 Feature Graph、标准 stock-local kernels、CustomKernel 合同、拓扑排序、CSE、lookback
推导、dtype 和临时 buffer 生命周期。

退出条件：rolling/shift/return 与 pandas reference 精确一致；重复性、单股隔离、顺序不变和 prefix
causality 通过；profile 中无逐股 DataFrame。

### S3：Cross-section kernels

代码动作：迁移 rank、pct-rank、winsorize、zscore、buckets、aggregate 和 neutralize；保留独立 reference
实现仅供测试。

退出条件：ties、NaN、分组、共线和最小样本逐日一致；生产代码不导入旧 market feature 实现。

### S4：Label Compiler 与 Factor Evaluator

代码动作：实现 HorizonMap、forward/excess returns、IC、RankIC、ICIR、layers、decay、exposure diagnostics 和
FactorRunResult。

退出条件：所有 synthetic oracle、future-label 隔离和 pandas reference digest 通过；重叠 horizon 不被
错误复利。

### S5：Codex 因子作者能力

代码动作：实现模板、scaffold、字段查询、静态检查、隔离 worker、evaluate CLI、结构化 artifacts 和
`factor-research` skill；扩展 `llm_authoring_gate`。

退出条件：中性 scaffold 可 compile/check；真实 token-free factor fixture 能完成 Invalid、Unmet、Passed 三条
路径；同一命令和 RunContract hash 在迭代中保持不变。

### S6：Web 因子库后端与 generation

代码动作：建立 `web.domains.factors`、Web factor library owner、独立 cache release/schema、catalog/detail/
compare read models、typed factor task API、admin operations 和 health check；把共享任务/generation/security
primitive 提取到 `web.shared`，但不接当前生产路由。

退出条件：目录外源码、跨领域 release id、未知 artifact 和坏 pointer 被拒绝；成功只发布 ready generation，
失败只更新 latest attempt；factor task id、取消、超时和资源 lease 终态确定；API contract tests 通过。

### S7：Web 双工作区前端

代码动作：建立 Research Workspace Shell、`/strategies` 与 `/factors` 路由、独立 TypeScript schemas、因子
catalog/detail/compare/admin 页面、factor task polling 和 shared UI primitives；当前策略页面迁入
`features/strategies`，候选仍只由前端专项测试调用。

退出条件：策略/因子选择和 query state 不串扰；所有目标路由、返回地址、loading/empty/error/stale/running
状态通过组件和浏览器测试；桌面与移动 viewport 无文本溢出或控件重叠；敏感操作保持鉴权。

### S8：策略作者合同迁移

代码动作：本轮范围收窄为 Web canonical owner：把 27 个 `web/strategy_library/**/strategy.py` 的 feature
公式绑定到 descriptor-owned `FeaturePlan`，把 raw signal/priority 绑定到 `DecisionProgram`，并保留根
`strategy_library` owner 不参与本轮迁移。Web typed runtime 已接入 panel batch composition root。

退出条件：27 个 Web owner 的 feature、market、raw signal、TopN、成交、费用、现金、持仓、ledger、equity
和 metrics digest 与接线前 Web V1 runtime 精确一致；已由 `strategy_migration_web_runtime_pair.py` 和
`strategy_migration_equivalence.py` 完成。迁移不得改变公式、阈值、metadata、费用或交易时点。独立
clean-worktree 性能协议和全局 S9 engine audit 仍按下一阶段执行。

### S9：执行引擎接线

代码动作：让 SignalDecisionPipeline 替换为编译后的 DecisionProgram 执行；engine 只接收 DecisionBatch、
QuoteStore 和 run services；fixed-rebalance 共享同一 RowSpace/QuoteStore。

退出条件：成交、费用、现金、持仓、风险、ledger 和 equity digest 精确一致；FactorRunResult 永不进入 engine。

### S10：原子切换与删除

代码动作：一次切换 app/Web/CLI 到新 composition root；启用 `/strategies` 与 `/factors` 双工作区及 typed
task API；删除旧 FeatureBatch/SignalBatch 作者合同、旧 compute hooks、market feature 装配、runtime
adapter、`/api/library`、旧根路由、单一 backtest progress 状态、配置和兼容测试；增加退役扫描。

退出条件：从任何支持配置都无法进入旧路径；生产 import graph 只有新 runtime；旧 token 扫描为零。

### S11：按 profile 优化并正式 A/B

代码动作：只优化正式 profile 证明占时或占内存显著的 kernel，优先减少分配和转换，其次 NumPy segmented
kernel，最后 Numba；不改变数值语义。

退出条件：全部正确性 digest 不变；S0 冻结的 factor/backtest wall、CPU、peak RSS 和 Web API/payload
预算通过；任一金融或因子 digest 变化必须回退优化。

### S12：当前事实、发布和关闭

代码动作：更新 CURRENT_ARCHITECTURE、handbook、API、技能、验证协议、变更路由、Web README/API 文档、
公共发布清单和工具索引；正式 release 从同一 clean commit 生成。

退出条件：代码、删除扫描、作者门禁、offline smoke、完整测试、类型、覆盖率、正式 A/B 和发布审计全部
通过后，本文才可改为 `DONE`。

## 14. 删除清单

原子切换必须删除或迁移后删除：

- 当前以 `compute_features(PanelView)` / `compute_signals(PanelView)` 为唯一作者入口的合同；
- 旧 `FeatureBatch` / `SignalBatch` 在作者侧的装配职责；
- `strategies.market_features` 中被 Quant Runtime kernels 替代的生产实现；
- strategy metadata 中被 FeaturePlan/FactorDefinition/DecisionProgram 替代的 rank/aggregate/cross-section
  wiring；
- `backtest.engine_batch` 中直接调用策略 hooks 的阶段；
- 因子 profile 伪装成普通交易策略的默认 scaffold 路径；
- 旧能力 registry、静态检查、模板和文档中的相关教学；
- 为迁移建立的临时 adapter、shadow 比较器和 feature flags；
- 任何允许 FeatureRef 读取 LabelStore 的调试后门。
- Web 根 App 中只认识 catalog/detail/compare 的单领域 route union；
- 旧 `/api/library`、`/api/backtest/status` 和无 task id 的全局进度合同；
- 迁移后仍留在 `web/` 根目录的策略专用 `library_*` 代码副本；
- 策略与因子共用同一 release id、artifact catalog 或 payload validator 的临时实现；
- 把因子指标添加到策略 LibraryItem 的可选字段兼容类型。

参考实现、baseline reader 和 digest 工具可以保留在 tests/tools，但不得进入生产 import graph。

## 15. 测试与门禁

至少新增：

- `tests/test_quant_row_space.py`；
- `tests/test_quant_stores.py`；
- `tests/test_quant_feature_compiler.py`；
- `tests/test_quant_memory_plan.py`；
- `tests/test_quant_stock_kernels.py`；
- `tests/test_quant_cross_section_kernels.py`；
- `tests/test_quant_horizon_labels.py`；
- `tests/test_factor_evaluator_reference.py`；
- `tests/test_factor_neutralization.py`；
- `tests/test_factor_causality_faults.py`；
- `tests/test_factor_static_universe_contract.py`；
- `tests/test_codex_factor_runtime.py`；
- `tests/test_factor_authoring_llm_gate.py`；
- `tests/test_strategy_decision_migration.py`；
- `tests/test_quant_runtime_import_boundaries.py`；
- `tests/test_retired_quant_paths.py`；
- `web/tests/test_factor_library_catalog.py`；
- `web/tests/test_factor_cache_generation.py`；
- `web/tests/test_factor_routes.py`；
- `web/tests/test_research_task_coordinator.py`；
- `web/tests/test_web_domain_import_boundaries.py`；
- `web/frontend/src/app/ResearchWorkspaceShell.test.ts`；
- `web/frontend/src/features/factors/FactorLibraryPage.test.ts`；
- `web/frontend/src/features/factors/FactorDetailPage.test.ts`；
- `web/frontend/src/features/factors/FactorComparePage.test.ts`。

故障注入必须覆盖 negative shift、centered rolling、backfill、全样本标准化、LabelRef 注入、错 horizon、乱序、
重复键、OHLCV 覆盖、可写共享、静态股票池 hash 变化、共线 exposure、零方差、NaN/inf 和 terminal labels。

长期门禁至少包括：

```powershell
python tools/factor_research_gate.py
python tools/llm_authoring_gate.py
python tests/test_offline_smoke.py
python tools/perf_smoke.py --quick
python tools/hotpath_smoke.py --quick
python tools/benchmark_quant_runtime.py paired ...
python -m pytest web/tests -q
npm --prefix web/frontend run test:unit
npm --prefix web/frontend run build
```

`full_quality_gate` 必须接入 factor authoring、reference parity、strategy migration、factor/strategy Web
schemas、frontend unit/build、offline engine 和正式性能协议。单个因子 evaluate 或单个策略 backtest 不能
替代这些门禁。

## 16. 性能 workload

S0 至少冻结：

- P0：现有代表策略端到端 curve/assess；
- P1：单个 stock-local 因子、1 horizon；
- P2：单个因子、4 horizons、IC/RankIC/5 层；
- P3：50 个因子共享 20 个公共节点和 4 horizons；
- P4：rank + winsorized zscore + 3 exposures neutralization；
- P5：冷 cache 与内容命中 cache；
- P6：静态 UniverseMask 下 5,000+ 股票、完整长窗口；
- P7：PortfolioExperiment 进入 vectorized 和 broker engine；
- P8：invalid fault 在最早 owner 阶段失败的耗时和 RSS；
- P9：1,000 个 factor catalog entries 的冷/热 API、压缩大小和 peak RSS；
- P10：factor detail/compare 的 bounded first-paint payload 和按需明细请求；
- P11：strategy/factor typed task 串行 lease、取消、超时和 generation publish。

每个 workload 固定输入 hash、warmup、采样次数、线程、artifact policy、wall、process CPU、完整子进程树
peak RSS 和 canonical output digest。比较使用独立 clean worktree，不能在同一解释器顺序运行 baseline 和
candidate 后声称正式结论。

## 17. 风险与控制

| 风险 | 控制 |
| --- | --- |
| 静态股票池产生幸存者偏差 | evidence tier 强制标注；不宣称 PIT；同一快照内比较 |
| 因子迭代过拟合固定窗口 | 普通 Passed 仅表示开发目标；formal validation 需用户明确请求独立协议 |
| DSL 扩张为难维护语言 | 标准节点保持小而稳定；复杂逻辑使用显式 CustomKernel |
| DAG 保存过多中间数组 | 编译期 MemoryPlan、引用计数和 buffer reuse |
| 缓存污染或跨合同复用 | 完整 RunContract key、immutable artifacts 和 hash 校验 |
| 标签泄漏 | typed refs、separate store、phase compiler、prefix probes 和 fault tests |
| 74 个活动策略迁移改变语义 | S0 全量清单和逐策略 exact digest；禁止借迁移改公式 |
| 长分支与主线漂移 | 定期只重放基线，不提前接生产；切换前重新冻结 current baseline |
| 两套 runtime 长期共存 | 无生产 flag；S10 原子切换；旧路径删除扫描 |
| Web 因子功能复制策略私有代码 | domains/shared import gate；只共享无领域 primitive |
| 策略与因子 payload 逐渐合并 | 独立 Python/TypeScript schema、route 和 cache release id |
| 两类重任务并发导致内存峰值 | typed resource lease 默认串行；提高并发必须重新 profile |
| 因子详情首屏产物过大 | catalog/summary 有界；每日 IC、层级和暴露按需加载 |
| factor source 与 cache 失配 | source/config/description/RunContract hash 绑定 generation |
| 大规模重构难以回滚 | 切换前分支可整体放弃；切换后按 release commit 回滚，不保留 runtime fallback |

## 18. 实施纪律

- S0 未完成前不得开始 S1 生产设计；
- S1-S9 新代码不得由当前 app/Web/CLI 配置进入；
- 每阶段只在前一阶段退出条件满足后继续；
- 任一金融或 factor oracle digest 差异先修正确性，不能进入性能优化；
- 不把 dirty worktree smoke 当作正式性能或发布证据；
- 不自动修改用户给定研究窗口、股票池、horizon、预处理或阈值以获得 Passed；
- 不为修复一个候选失败放宽公共合同；
- 不提交本地 panel、stock list、credentials、output 或私有研究结果；
- 实施进度由 Git 历史保存，本文不维护 commit 清单或逐日状态台账。

## 19. 最终验收清单

- [ ] S0 数据、策略、factor oracle 和性能身份冻结；
- [ ] StaticSnapshotUniverseProvider 和证据限定完整；
- [ ] FeatureRef / LabelRef 编译期隔离；
- [ ] RowSpace、stores、HorizonMap 和 AvailabilityMask 正确；
- [ ] 标准与 CustomKernel 因果门禁通过；
- [ ] IC/RankIC/layers/neutralization 与 reference 精确一致；
- [ ] Codex factor Invalid/Unmet/Passed/Diagnostic 工作流完整；
- [ ] Web 策略/因子两个工作区、对称路由和独立页面状态完整；
- [ ] Factor catalog/detail/compare/run/admin 和 generation 健康检查完整；
- [ ] Strategy/Factor Web API、schema、cache release 和 current pointer 完全隔离；
- [ ] typed task id、资源 lease、取消、超时和失败 attempt 语义完整；
- [ ] 全部活动策略和 Web owner 迁移；
- [ ] 全部金融 digest 精确一致；
- [ ] FactorRunResult 与 BacktestRunResult payload 隔离；
- [ ] 生产旧路径、adapter、flag、文档和测试引用为零；
- [ ] factor/backtest/Web 正式 paired A/B 与 payload 预算达标；
- [ ] LLM authoring、offline、Web/backend/frontend、full CI、coverage、type、security 和 release gate 通过；
- [ ] CURRENT_ARCHITECTURE 与 handbook 更新为实际事实；
- [ ] 本文状态改为 `DONE`。
