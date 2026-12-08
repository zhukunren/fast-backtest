# Docs Index

Status: active
Last verified: 2026-12-08

本页是主项目文档的总入口。使用方式、实现边界和验收证据由对应文档维护。
不在索引重复测试数量、覆盖率、依赖版本和运行合同。

## 从这里开始

- [项目首页](../README.md#快速开始)提供离线试跑、真实行情回测和 Web 启动命令。在仓库根目录运行 `python main.py` 或 `python -m web`。
- [快速开始指南](QUICKSTART.md)说明本地行情准备与配置。
- [项目手册 `docs/handbook.md`](handbook.md)覆盖日常操作、配置、交易语义和验证进度。
- [故障排查](TROUBLESHOOTING.md)和[贡献指南](CONTRIBUTING.md)提供诊断与开发入口。

## 权威文档与维护入口

- [产品边界 `docs/PRODUCT_BOUNDARY.md`](PRODUCT_BOUNDARY.md)说明产品能力和执行信任边界。
- [当前架构 `docs/architecture/CURRENT_ARCHITECTURE.md`](architecture/CURRENT_ARCHITECTURE.md)说明会话、准备、执行、发布和数据所有权。
- [架构图 `docs/architecture/DIAGRAMS.md`](architecture/DIAGRAMS.md)追踪 CLI 入口到回测执行。
- [模块所有权](architecture/MODULE_OWNERSHIP.md)和[机器清单](../config/module_inventory.json)定位执行标识、交易输入规则、隔离执行与 Web 结果的维护职责。
- [架构目录](architecture/README.md)汇总当前合同、实施与验收状态、历史证据。
- [维护性债务登记](architecture/MAINTAINABILITY_DEBT_REGISTER.md)和[清债证据合同 `docs/architecture/V1_DEBT_ARCHITECTURE_CLOSEOUT_2026-07-25.md`](architecture/V1_DEBT_ARCHITECTURE_CLOSEOUT_2026-07-25.md)说明告警、恢复与重开规则。
- [工具说明 `tools/README.md`](../tools/README.md)、[工具索引](../tools/INDEX.md)和[依赖图工具](../tools/generate_dependency_diagram.py)定位常用命令和依赖诊断。

## 当前维护与待验收事项

- [实施中与待验收计划](architecture/README.md#实施中与待验收计划)列出主执行链、Codex Web 策略隔离和动态目标仓位的待验项。
- [已收口与历史证据](architecture/README.md#已收口与历史证据)记录常驻增量运行时的验收范围和取回方式。
- [六引擎装配扩展收尾记录](validation/ENGINE_COMPOSITION_CLOSEOUT_2026-11-17.md)和[架构收口验证](validation/pydantic.md#架构收口验证)提供具名验证证据。
- [Panel 重建与更新](../tools/README.md#panel-重建与更新)说明日行情采集、断点恢复、内存预算和行情异常检查。
- [本地策略发布到服务器](../tools/README.md#本地策略发布到服务器)说明打包校验、上传和任务查询。

## 策略与因子研究

- [策略作者入口](../strategies/templates/README.md)提供默认工作流、模板选择和停止条件。
- [作者合同](../strategies/templates/CONTRACT.md)、[能力目录](../strategies/templates/CAPABILITIES.md)和[专题参考](../strategies/templates/reference/)覆盖接口、数据与金融不变量。
- [完整复杂策略闭环](../strategies/templates/reference/complex_iteration.md)、[能力示例](../strategies/templates/capability_showcase.py)和[回测反馈](../strategies/templates/reference/feedback.md)覆盖模板、迭代和结构化产物。
- [作者验收](../strategies/templates/reference/validation.md)、[作者回测 worker](agent/AGENT_STRATEGY_BACKTEST_RUNNER.md)和 [Agent 文档索引](agent/README.md)汇总策略生产、插件和验证入口。
- [统一策略库](../web/README.md#策略目录)说明共享源码、Web 发布范围、迁移和回切。
- [固定配置回测](../README.md#固定配置回测)与[目标权重风控合同](../strategies/templates/reference/target_weight.md#实际账户-navdd-风控)说明账户政策和成交时点。
- [动态目标仓位验证边界](validation/pydantic.md#动态目标仓位计划的验证边界)说明 CLI 与 Web 适用范围。
- [因子研究子项目](../projects/factor_research/README.md)、[因子快速入门](FACTOR_RESEARCH_QUICKSTART.md)和[因子模板](../projects/factor_research/src/factor_library/templates/README.md)提供定义、脚手架和 M5 复跑入口。
- [因子库](../factor_library/README.md)、[因子运行时](../factor_runtime/README.md)和[图表导出实现](../projects/factor_research/src/factor_runtime/visualization.py)覆盖评价合同与报告。

### Strategy Lab

- [批量研究入口](../projects/strategy_lab/README.md)、[批量作者合同](../projects/strategy_lab/AUTHORING.md)和 [Codex 任务提示](../projects/strategy_lab/docs/codex_task_template.md)提供生成、验证和执行入口。
- [多阶段策略任务](../projects/strategy_lab/docs/codex_task_template.md#多阶段策略任务)、[结构策略生成](../projects/strategy_lab/docs/composition.md)和[自包含模块方案](../projects/strategy_lab/proposals/native_module/README.md)说明候选构造与复跑。
- [原生作者指南](../projects/strategy_lab/docs/native_authoring.md)和[批量账户有效性](../projects/strategy_lab/docs/candidate_execution.md)说明候选合同、回执、筛选和恢复。
- [原生缓存与测量](../projects/strategy_lab/docs/native_cache.md)包含[前缀因果性检查](../projects/strategy_lab/docs/native_cache.md#前缀因果性检查)和[批次计时和行情复用](../projects/strategy_lab/docs/native_cache.md#批次计时和行情复用)。
- [研究数据目录隔离](../projects/strategy_lab/docs/validation.md#研究数据目录隔离)说明同进程多配置与二级缓存边界。
- [子项目验证与证据](../projects/strategy_lab/docs/validation.md)汇总真实行情回测、候选身份校验及范围确认。

## Web 与前端

- [Web 操作与维护 `web/README.md`](../web/README.md)覆盖策略库、缓存、行情维护和服务器运行。
- [前端说明](../web/frontend/README.md)与[前端架构](../web/frontend/ARCHITECTURE.md)覆盖构建发布、页面与任务入口、视觉验证。
- [Web 安全模型](../web/SECURITY.md)与[Web 子系统索引](../web/docs/README.md)说明部署、认证和发布证据。
- [主线与服务器集成](architecture/SERVER_MAIN_INTEGRATION_2026-11-09.md)说明部署模式和服务器能力。

## 验证与数据

- [变更验证路由 `docs/CHANGE_RECIPES.md`](CHANGE_RECIPES.md)、[验证指南](guides/VERIFICATION_GUIDE.md)和[测试指南](TESTING.md)说明规划、执行及结果判读。[Windows 测试环境](TESTING.md#windows-测试环境)记录符号链接权限要求。
- [验证索引 `docs/validation/README.md`](validation/README.md)和[验证合同](validation/pydantic.md)定位数据、策略、性能与发布证据。
- [配置参考](configuration/README.md)、[数据接入](full/data_onboarding.md)和[策略字段字典](strategy_field_dictionary.md)提供行情、配置和字段定义。
- [复权行情](configuration/README.md#复权行情)与[槽位资金均分](configuration/README.md#全空仓后的槽位资金均分)说明开关和适用范围。
- [槽位重分配验证](validation/pydantic.md#全空仓后的槽位现金重分配2026-11-13)说明资金守恒和本机性能验证。
- [执行报价验证](validation/pydantic.md#执行报价参考价与研究缓冲2026-11-16)、[成交量参与率](validation/pydantic.md#成交量参与率)与[日线 ST 买入资格](validation/pydantic.md#日线-st-买入资格)覆盖成交和因果性合同。
- [交易评估统计口径](handbook.md#交易评估统计口径)、[评估统计回归](validation/pydantic.md#交易评估统计回归)与[策略入库验证](validation/pydantic.md#对照实验策略入库2026-11-16)提供统计和入库依据。
- [Panel 快照工具](../tools/manage_panel_snapshots.py)和[时点数据质量审计](../tools/data_quality_audit.py)提供数据验证入口。
- [并行化指南](parallelization.md)和[存储治理](STORAGE_GOVERNANCE.md)说明 worker、续跑、内存预算和证据保留。

## 论文与发布

- [论文材料索引](paper_submission/README.md)、[当前论文](paper_submission/current_q2/README.md)与[历史 SoftwareX 快照](paper_submission/README.md#历史-softwarex-快照材料)提供试验设计、复算和投稿入口。
- [中文期刊投稿包](chinese_journal_submission/README.md)记录中文稿、图表与历史 release。
- [完整工作区说明](full/README.md)、[发行候选](full/release_candidate.md)与[公共源码发布合同](full/public_release.md)说明交付证据、导出审计和冒烟入口。
- [开源发布说明](OPEN_SOURCE_RELEASE.md)、[安全政策](SECURITY.md)、[引用元数据](CITATION.cff)与[行为准则](CODE_OF_CONDUCT.md)提供发布资料。
- [变更记录](../CHANGELOG.md)列出用户可见变化。

## 历史与独立项目

- [历史材料取回说明 `docs/archive/README.md`](archive/README.md)提供已关闭计划、替代设计和退役工具的恢复方法。
- V2 与 V3 在各自项目内维护，入口分别为 `D:\项目\engine_v2\README.md` 和 `D:\项目\engine_v3\README.md`。
