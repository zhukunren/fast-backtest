# 当前架构

JSHS V1 在一个工作区中提供日线回测、策略与因子研究，以及读取已发布结果的 Web 服务。产品边界见[产品合同](../PRODUCT_BOUNDARY.md)，修改入口见[模块所有权](MODULE_OWNERSHIP.md)，调用关系见[架构图](DIAGRAMS.md)。V2、V3 分别在独立仓库 `../engine_v2/` 和 `../engine_v3/` 维护。

## 1. 边界

CLI、Web、作者工具和验证入口共用 V1 会话服务。策略拥有自己的公式，因子计算归因子子项目，宿主依据输入协议选择可信或隔离执行。发布配置只绑定产品库中的实际源码。研究草稿、批量负载和投稿材料在[研究工作区](../../research/README.md)维护。

## 2. 分层

共享框架采用 `src/` 源码布局；Python 导入名由可编辑安装和 wheel 一致提供。测试基础设施在 `tests/support/`，因子子项目的运行时、模板与候选在 `projects/factor_research/src/`。

- `src/app/` 解析配置、会话请求和运行政策。`src/backtest/` 装配策略、执行引擎和账户。`src/trading/` 提供交易规则。
- `data/` 读取行情、交易日历、股票资料和 PIT 输入。`src/core/` 保存共享合同、面板数据结构及基础服务。`src/quant_runtime/` 提供图计划、行空间和数组计算。
- `strategies/` 提供作者 API 与策略加载器。`strategy_library/` 拥有产品策略和发布配置。`projects/factor_research/src/` 提供因子运行时与模板。
- `web/` 提供目录、任务、报告和管理服务。测试从 `tests/` 收集。各层的依赖方向和共享合同见[运行时分层](RUNTIME_LAYERS.md)。

<a id="session-execution-contract"></a>

## 3. 主调用链

`run_backtest_session(SessionRequest, ...)` 接收请求，准备行情、股票范围、策略描述符和执行政策。运行时将准备好的输入交给引擎，收集结果、诊断和摘要，再提交本次产物。取消、失败或清理期间的状态由会话服务管理。[会话与引擎详解](SESSION_AND_ENGINES.md)

### 3.1 会话状态

`RuntimeHost` 管理同进程账户会话、执行缓存及资源预留。策略持有的数组和账户状态有明确的会话寿命。阶段转换和输出提交见[会话内的状态与资源](SESSION_AND_ENGINES.md#会话内的状态与资源)。

<a id="execution-policies"></a>

## 4. 决策与 Engine 合同

引擎注册表声明可用模式、决策来源及账户政策。会话在资源准入前解析 `ResolvedExecution`，将同一执行值传给策略、账户和结果发布。信号、固定调仓和动态目标权重各有成交合同。动态权重的净值与回撤取自实际账户。[引擎与账户政策](SESSION_AND_ENGINES.md#引擎与账户政策) · [实际账户 NAV/DD 风控](../../strategies/templates/reference/target_weight.md#实际账户-navdd-风控)

## 5. 结果合同

引擎返回 schema version 2 的 `RunResult`。请求身份、计时、诊断和数据来源属于本次运行，金融结果由匹配的账户及结果类型提供。CLI 和 Web 读取同一结果合同。[回测结果](WEB_AND_RESULTS.md#回测结果)

<a id="panel-ownership"></a>

## 6. 热路径与缓存

行情面板固定证券和交易日键、行序与 OHLCV。策略只读输入，在自身作用域输出特征和信号。冻结快照、节点缓存和并行调度以明确的数据身份及内存预算工作。[数据所有权与缓存](PANEL_AND_CACHE.md)

### 6.1 Panel 数据身份与冻结快照

快照在构建完成后发布。读取者绑定同一代 manifest 与 READY 状态，路径和创建时间用于溯源。[快照合同](PANEL_AND_CACHE.md#panel-数据身份与冻结快照)

### 6.2 可选运行时导入边界

执行预设按需加载其依赖。可选 broker、槽位、报告和图计算模块的导入范围见[运行时导入边界](PANEL_AND_CACHE.md#可选运行时导入边界)。

## 7. Web 与输出

Web 按发布配置定位策略，从固定结果快照读取目录、详情及报告。后台回测和维护任务按任务编号记录进度、归属和租约。候选的隔离准入和正式结果发布分别执行其合同。[Web 任务与产物发布](WEB_AND_RESULTS.md)

### 7.1 Web maintenance and artifact publication

写入者先准备并验证完整 generation，再发布 current 指针。读者在一次逻辑读取内绑定同一 generation。[维护与发布](WEB_AND_RESULTS.md#维护与发布)

## 8. 验证边界

日常验证按[变更路由](../CHANGE_RECIPES.md)选择测试。作者门禁覆盖脚手架、命令、结构化回测产物与离线执行链。金融不变量、覆盖范围、正式性能协议和发布验证分别有对应证据。[架构验证边界](VALIDATION_BOUNDARY.md) · [验证索引](../validation/README.md)

## 业务边界与共享能力

同名概念的分工见[跨包概念的修改入口](MODULE_OWNERSHIP.md#跨包概念的修改入口)。[运行时分层](RUNTIME_LAYERS.md)列出实现和实际消费者。

## 作者与工具维护边界

策略作者以[唯一作者合同](../../strategies/templates/CONTRACT.md)为准。工具和模块的维护归属由[机器清单](../../config/module_inventory.json)登记，历史验收可从[归档索引](../archive/README.md)和[历史架构证据](../archive/ARCHITECTURE_EVIDENCE.md)取回。
