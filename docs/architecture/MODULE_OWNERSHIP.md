# 模块所有权

Status: active
Last verified: 2026-09-08

按实际入口和消费者划分产品主体与三个业务子系统。目录名不等于服务边界：
`app/__init__.py::run_application` 是日线 CLI 入口，而 `app/backtest_session_service.py`
是 CLI 与 Web 共同消费的会话服务。主体不得导入任何具体业务 owner；业务之间不直接导入实现。

| 所属 | 实际入口 / 实现 | 对外合同与消费者 |
| --- | --- | --- |
| A 股日线业务 | `main.py → app.run_application`；`strategy_library/` | 具体策略源码、参数、信号属于各自 owner；通过共享会话运行 |
| Web 业务 | `python -m web → web.server`；`web/frontend` | 目录、详情、比较、任务、导出、管理 API；消费会话结果、配置和 generation 合同 |
| Web 策略公式 | `web/strategy_library/*/strategy.py`；`web/strategy_features/` | 信号策略与动态目标仓位参考各自保留源码、配置与绑定描述；owner 数量和模式分布由 `tools/audit_module_inventory.py` 实时统计 |
| 因子业务 | `tools/codex_factor.py`；`factor_runtime/`、`quant_runtime/`、`factor_library/` | 因子公式、标签与评估约束由因子所有；`web/factor_library/` 中的因子源码也归因子业务 |
| 主体数据 | `data.market_panel`、`data.market_data`；`core.panel_native` | 显式 cfg、PricePanel / PanelView / QuoteStore、键与 OHLCV 合同；供回测和因子使用 |
| 主体数值 | `core.array_ops` | 稳定分组/偏移、shift、有限样本 rolling、平均并列排名、拓扑排序；策略与因子消费 |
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

前三种已共用 `VectorizedPreset`。本轮合并两个风险账本相同的成交构造、可负担数量搜索、
费用汇总，以及 broker/分段评估的加权统计；broker 的 close 估值与 slot 的 mark_price
约束仍由各自账本维护。费用只记一次，slippage 已计入执行价。

## 保留的独立语义

- strategy ColumnStore 接受数组所有权；factor stores 复制并隔离 BaseRef、FeatureRef、LabelRef。
- strategy EMA 跳过非有限值并保留状态；factor EMA 在非有限值处重置。不能混用。
- strategy plan 的信号阶段与 factor plan 的标签因果/精确 horizon 约束独立，只共享拓扑算法。
- 稳定 Numba rolling、特征/信号缓存阶段、日期索引和按需特征计算仍保留。
- 前端详情页面负责状态与交互，各 section 呈现已有计算结果；shell 直接使用实际页面组件，
  不再穿过三个仅转发 props 的包装页面。

## 迁移与验证

原 `strategies.api` 中的 18 个具体 Web 家族导出已移至
`web.strategy_features.profiles`。外部策略若使用这些公式，应迁移导入或自行拥有公式；
BaseStrategy、FeatureGraph、通用计算与策略 owner 的源码/配置位置不变。具体映射见
`strategies/API.md`。这是归属迁移，不计作产品源码删减。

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
