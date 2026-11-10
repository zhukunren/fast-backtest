# 模块所有权

Status: active
Last verified: 2026-11-10

按实际入口和消费者划分产品主体与三个业务子系统。目录名不等于服务边界：
`app/__init__.py::run_application` 是日线 CLI 入口，而 `app/backtest_session_service.py`
是 CLI 与 Web 共同消费的会话服务。主体不得导入任何具体业务 owner；业务之间不直接导入实现。

| 所属 | 实际入口 / 实现 | 对外合同与消费者 |
| --- | --- | --- |
| A 股日线业务 | `main.py → app.run_application`；`strategy_library/` | 具体策略源码、参数、信号属于各自 owner；通过共享会话运行 |
| Web 业务 | `python -m web → web.server`；`web/frontend` | 目录、详情、比较、任务、导出、管理 API；消费会话结果、配置和 generation 合同 |
| Web 策略公式 | `web/strategy_library/*/strategy.py` | 信号策略与动态目标仓位参考各自保留源码、配置与绑定描述；owner 数量和模式分布由 `tools/audit_module_inventory.py` 实时统计 |
| 因子业务 | `tools/codex_factor.py`；`factor_runtime/`、`factor_library/` | 因子公式、标签与评估约束由因子所有；`web/factor_library/` 中的因子源码也归因子业务 |
| 主体数据 | `data.market_panel`、`data.market_data`；`core.panel_native` | 显式 cfg、PricePanel / PanelView / QuoteStore、键与 OHLCV 合同；供回测和因子使用 |
| 主体数值 | `core.array_ops` | 稳定分组/偏移、shift、有限样本 rolling、平均并列排名、拓扑排序；策略与因子消费 |
| 主体计算计划 | `quant_runtime/` | 共享 RowSpace、typed stores、图计划与节点执行；策略与因子消费，独立于因子业务实现 |
| 主体策略执行合同 | `strategies.api`、`strategies.native_feature_runtime` | BaseStrategy、FeatureGraph、批量信号、通用 native kernel 构建与计算；不含具体业务公式 |
| 主体执行 | `backtest.engines.registry`、`backtest.orchestration` | 冻结的六种内置 preset，EngineRequest / EngineResult；无运行期注册平台 |
| 主体费用与风险执行 | `backtest.costs`、`backtest.risk_execution` | 规范费用、可负担数量、风险成交行及费用汇总；broker 与 slot ledger 消费 |
| 主体结果 | `backtest.result`、`backtest.evaluation`、`backtest.artifacts` | RunResult、金融账本投影、generation 与只读产物目录；CLI / Web 使用 |
| 主体运行服务 | `app.backtest_session_service`、`app.session_metadata`、`runtime_lifecycle` | 会话初始化/清理、结果/失败状态、缓存和 CoW 生命周期；CLI / Web 使用 |
| 主体因子读合同 | `core.factor_config` | 配置解析、规范哈希、结果可比较字段；因子与 Web 因子目录共同使用，公式和评估对象仍在因子业务 |
| 主体因子作者服务合同 | `core.factor_authoring.FactorAuthoring` | 模板列表、脚手架与定义比较的三个既有签名；因子 CLI 与可选 Web host 消费，实现仍归因子业务 |

共享服务均为同进程 Python API。配置 / DTO / artifact 不负责调用业务实现。
`backtest/artifacts/catalog.py` 中的 Web writer/reader 名称是声明性产物归属记录，不执行 Web 导入。
会话各阶段由 `app.backtest_session_service` 直接编排，不再维护仅为文件拆分而存在的 workflow 回调表。

## 六种执行模式

| preset | 保留的行为差异 |
| --- | --- |
| legacy | TopN 分段与收盘比值净值 |
| slot | 相同分段，逐槽现金与持仓所有权 |
| slot_broker | slot 现金行为，加显式订单/成交/风险账本产物 |
| broker | 组合级现金、约束、成交与部分成交，不套用 slot 估值约束 |
| fixed_rebalance | 目标权重、开盘冻结目标数量与执行阶段；仅 curve，无普通信号选股链 |
| target_weight | 策略目标权重、实际账户反馈与下一开盘执行；标准 session/CLI 支持受限 `curve/assess`，Web reference 仅 curve |

前三种共用 `VectorizedPreset`；风险成交、可负担数量、卖后账户投影与目标数量规划归属
`backtest.risk_execution`。broker/slot 分别提供估值、成交及卖出费用投影，买入 guard 与
close/mark_price 政策独立；broker/分段评估共用加权统计。费用只记一次，slippage 已计入执行价。
每种账户的风险目标适配和成交提交辅助归入各自 `risk_fills` 模块；状态结构、公共算法与日终会计投影保持独立。
`backtest.netvalue.positions` 直接拥有收盘、下一开盘、现金计算及 `NetValueRuntime`；入口不再向实现分片写回全局钩子。

## 保留的独立语义

- strategy ColumnStore 接受数组所有权；factor stores 复制并隔离 BaseRef、FeatureRef、LabelRef。
- strategy EMA 跳过非有限值并保留状态；factor EMA 在非有限值处重置。不能混用。
- strategy plan 的信号阶段与 factor plan 的标签因果/精确 horizon 约束独立，只共享拓扑算法。
- 稳定 Numba rolling、特征/信号缓存阶段、日期索引和按需特征计算仍保留。
- 前端详情页面负责状态与交互，各 section 呈现已有计算结果；shell 直接使用实际页面组件，
  不再穿过三个仅转发 props 的包装页面。

## 行情维护

`tools.update_panel_online` 拥有逐交易日更新的 CLI、模式选择、并发与发布编排。
`tools/_support/` 内的 `panel_daily_sources`、`panel_daily_checkpoint`、`panel_daily_catalog`、`panel_daily_sink`
分别拥有分页、接口断点、主表/日历和有界排序合并；历史名称归属 `panel_name_history`，manifest 写出复用 `panel_online_io`。
产物沿用可变 Parquet、manifest 和两个 CSV sidecar；最新主表不承担历史 PIT 资格证明。
行情维护统一归 `tools.update_panel_online`；单股与批量行情均从本地 CSV/Parquet 读取。
详细命令见 [工具说明](../../tools/README.md#panel-重建与更新)。

## 迁移与验证

Web 市场状态分析直接消费 `backtest.reporting.market_state`，收益状态统计和最大回撤使用同一实现；
`web.library_analysis` 拥有目录指标、周期、交易分布与评分组合，并复用 `library_metadata` 的日期规范化。
旧 catalog metrics 模块已合入该实现；缓存尝试记录直接由 `web.cache_generation` 发布。
CLI/Web 的基准对齐和超额净值共用 `backtest.reporting.benchmark`，各入口保留自己的基准配置与输入校验；
快照 JSON 对象由 `web.library_cache` 读取，各业务 reader 继续检查 current、schema 和 generation 归属。
策略路由的响应逻辑由 `web.strategy_routes` 直接拥有，缓存身份与日期窗口规则同属 `web.library_cache_identity`。
缓存签名用于记录及展示版本变化；历史结果按 generation 和运行状态读取。未接入读取链的旧配置失效判定已退役。
输出事务直接使用 `core.output_lock`；`backtest.artifacts` 的惰性公共导出保留，内部 output_lock
转发模块已移除。引擎名称归一化由 `core.enums` 所有，PanelView 由 `core.panel_contracts` 所有；
无消费者的 `core.portfolio_engine` 和 `core.panel_view` 旧模块已删除。`core.panel_native` 的公共聚合入口保留。
`core.enums` 只保留实际使用的运行模式和引擎枚举；状态值由各业务合同所有，未接入的状态枚举和迁移计划已退役。
Web 批量调度统一由 `web.library_queue_runtime` 与独立 worker 所有，旧顺序线程实现已删除；
单策略结果直接由 `web.library_runtime` 构建，无消费者的批量结果构建器与生成策略安装入口已移除。
配置入口继续由 `core.config_validator` 校验期末估值，无生产调用方的 `backtest.force_close` 已移除。
旧逐股字典评估汇总、无引用的去重/断言/异常和缓存转发已删除；行情快照与回测产物复用
`core.output_utils` 的原子 JSON 写入，保留原编码、替换及失败清理行为。Web 领域 generation 复用其 canonical 编码器，
保留 manifest 字节写入与 READY/指针文本写入的原有换行协议。
旧 P5 字符串审计命令已退役；有效的旧符号与净值 owner 约束进入现有边界回归，TopN 由数值、
因果性及内存边界测试验证，不再把算法固定到某个文件中的关键词。

无生产调用方的 `web/strategy_features/` 迁移层已退役，每个策略继续拥有自己的公式。
通用算子、FeatureGraph、缓存和并行能力保留在共享运行时，数值与执行合同直接在这些实现上验证。

可选的因子模板 HTTP 工厂通过 `FactorAuthoring` 合同接受 host 显式传入的服务，
Web 不导入因子实现。`create_template_blueprint` 和 `create_combined_factor_blueprint`
的调用方必须提供 `authoring=`；实现三个方法的模块或对象均可，无注册器或自动发现。
外部 host 可传入 `factor_runtime.authoring_tools`；默认主站保持只读因子入口。
组合工厂以 `web_root.parent` 作为因子仓库根，通过 Flask `register_blueprint` 挂载模板路由。
模板 HTTP 路径、输入校验、授权和返回 schema 保持现有合同。

边界检查运行：

```powershell
python -m pytest tests/test_dependency_graph.py tests/test_import_boundaries.py tests/test_layer_ownership_boundaries.py -q
```

`tests/test_dependency_graph.py` 检查真实 relative import、主体到业务的反向依赖、
CLI/Web 共享会话入口和三个业务之间的实现隔离；策略 lazy exports 同样受检。
验证路由、金融不变量和性能协议见 `docs/CHANGE_RECIPES.md`、
`docs/validation/pydantic.md`、`docs/handbook.md`。工具职责清单见 `tools/INDEX.md`。

## 维护范围与功能保留

`tools/` 根层拥有 CLI 及其专用命令与编排，复用的私有实现保留在 `tools/_support/`，不保留旧路径转发模块。
研究工作线仍在各自目录；日常操作入口和合并命令见 `tools/README.md`。

工具索引按公共命令、自动化、内部实现和独立研究分组，保留原路径、验证要求及冻结研究来源。
模块、依赖、维护性、默认语法检查和工具索引共用 `tools._support.module_inventory.workspace_python_paths`，
各自保留原有职责范围及策略生产豁免；Git 发现失败时保留完整文件系统扫描。
六种 preset 的账户差异见上表；现有配置和专项测试支持保留，不能据静态配置分布推断真实使用频率。
因子保留计算/评估与 Web 只读能力；Codex 保留作者合同、隔离执行、租约和清理，论文工具不进入其调用链。
清理针对无消费者模块、重复实现与内部转发；退役功能须有消费者迁移和可重放结果依据。
公开 `extract_trade_segment` 保留签名与原始段落行为，归入现有 `allocation.trade_extraction`；
无生产消费者的旧 DataFrame 交易窗适配链已退役，金融回归直接覆盖当前 TradePlan 和面板边界。
会话的计算、诊断与摘要顺序在同一工作流内表达，日期筛选保留公开 `select_time`，不再维护多层单调用转发。
单股缺行情分类归属 `engine_one_stock_data`，末仓估值映射归属 `orchestration.assessment_projection`；
板块与指数择时共用 `core.market_timing` 的窗口转换，缓存和键身份分别保留。
临时策略重建包与一次性文档渲染副本已移出源码树，原始字节归档保留；当前策略库和论文材料不变。
摘要、现金订单准备与拒单、影子账本回放、评估仓位规则及产物路径映射，分别归并到现有
`run_summary_service`、`cash_execution`、`shadow_costs`、`assess` 和 `generation` owner。
协议 manifest 的 hash、行数和必需产物检查归属 `run_protocol_artifacts`；摘要、验证与实验记录
保留各自的数值转换、字段及缺失值政策。
原有公开调用入口及金融语义保留；无引用且未公开导出的 `quant_runtime.time_semantics` 已移除。
依赖测试按 inventory 将 quant_runtime 归为共享层，禁止反向业务依赖；仅 codex_contract 和
codex_result_projection 消费 app.authoring_inputs。生成策略中三个未引用的旧私有共享助手已移除。
验证 case 的执行、配置覆盖与结果序列化归入 `app.strategy_validation_service`，不再经过私有 runner 转发。
行情列清洗、日期窗口与 L2 读取复用既有实现；保留 local CSV 新鲜度与来源对应的 L2 缓存校验。
`backtest.reporting.fills_ledger` 拥有成交原始帧准备与遍历，ledger/Web 各自保留日期处理、字段精度、股数和费用政策。
daily holdings 共用日汇总尾部与导出流水线；资产来源、初始资产、显式 None 覆盖和动态目标检查时点分别保留。
批量策略回测共用结果持久化与完成管理；单 worker 仍同步执行，多 worker 仍受内存预算与子进程线程限制。
Web catalog 在同一 generation snapshot 内复用已读取的 metadata，字段白名单与缓存状态判断保持。
数据更新的 CLI 配置与逐标的编排归属 `tools.update_data`，扩展接口声明与 SQL 日期读取分别归入
既有 client/storage；已移除 runner/runtime 模块及其双向字段同步桥。
离线 smoke 与 owner 捕获共用现有 smoke owner 的策略加载、配置及准备上下文，各自保留重载、
动态目标政策、reset 边界、执行控制、产物发布和报告口径。
Codex 任务列表、取消、追问与隔离恢复由现有 task store/state 公共操作承接，预算、幂等及终态变更
经租约的 owner 事务。既有写操作共用显式回滚的事务上下文，外部追问与恢复保留原来的关闭/隐式回滚政策。
进度状态统一由 `SharedProgressState`、SQLite 和租约拥有；`progress_state` 只保留共用的进度字段构造与更新函数。
验收比较器在 `rewrite_acceptance_compare` 内拥有报告解析、差异定位和性能结论；汇总表的结构发现、
DDL 生成与目标结构校验由 `summary_table_schema` 所有，不再分别维护单调用 support/target 模块。
