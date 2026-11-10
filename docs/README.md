# Docs Index

Status: active
Last verified: 2026-11-10

项目已移除 MySQL 驱动、连接配置和写库工具。数据维护统一使用在线日行情采集器，单股与批量读取
本地 CSV/Parquet；附加字段迁移到 `panel.daily_fields` / `PRICE_PANEL_DAILY_FIELDS`。
使用方式见[配置说明](configuration/README.md)与[数据接入说明](full/data_onboarding.md)。
行情复权开关、因子校验及适用引擎见[复权行情配置](configuration/README.md#复权行情)。

本页是主项目文档的唯一总入口。子系统细节由各自索引维护，当前实现以源码和对应合同为准。
不在索引重复测试数量、覆盖率、依赖版本和运行合同。

## 从这里开始

- [快速开始](QUICKSTART.md)：安装、数据准备和首次回测。
- [项目手册](handbook.md)（`docs/handbook.md`）：日常操作、交易语义、配置、验证与长任务进度。
- [故障排查](TROUBLESHOOTING.md)：常见错误与诊断入口。
- [贡献指南](CONTRIBUTING.md)：开发流程和提交要求。

在项目根目录启动 CLI 或 Web：

```powershell
python main.py
python -m web
```

## 权威文档与维护入口

- [产品边界](PRODUCT_BOUNDARY.md)（`docs/PRODUCT_BOUNDARY.md`）：保留能力、排除能力与执行信任边界。
- [当前架构](architecture/CURRENT_ARCHITECTURE.md)（`docs/architecture/CURRENT_ARCHITECTURE.md`）：会话、准备、执行、发布、账户政策与数据所有权。
- [架构图与调用图](architecture/DIAGRAMS.md)（`docs/architecture/DIAGRAMS.md`）。
- [模块所有权](architecture/MODULE_OWNERSHIP.md)：各模块职责、消费者与公共入口；机器清单为 `config/module_inventory.json`。
- [变更验证路由](CHANGE_RECIPES.md)（`docs/CHANGE_RECIPES.md`）：以 `config/change-impact.json` 和规划器输出为准。
- [工具说明](../tools/README.md)（`tools/README.md`）与[工具索引](../tools/INDEX.md)：常用 CLI、真实内部调用与研究复算入口；一次性及无消费者工具按 Git 历史取回。
- [架构目录](architecture/README.md)：当前事实、实施中的计划、未完成验收与长期证据合同。
- [维护性债务登记](architecture/MAINTAINABILITY_DEBT_REGISTER.md)：现行红线、告警和重开规则。
- [清债证据合同](architecture/V1_DEBT_ARCHITECTURE_CLOSEOUT_2026-07-25.md)
  （`docs/architecture/V1_DEBT_ARCHITECTURE_CLOSEOUT_2026-07-25.md`）：持久证据标签与恢复协议。

## 当前维护与待验收事项

- [本地策略发布到服务器](../tools/README.md#本地策略发布到服务器)：离线打包校验、管理员上传、可选回测及按任务编号查询。

- [Panel 重建与更新](../tools/README.md#panel-重建与更新)：按日采集原始字段，保留断点及低内存分片合并。
  全量追加较大的有界分桶段，增量单遍读取旧历史并有序归并；共享写缓冲默认 64 MiB。
  原始 OHLC 高低价关系异常告警保留，字段、主键及必需数值检查继续执行。
  Web 维护台分页显示异常总数与原始价格明细，最近一次采集记录在任务结束后保留，CLI 采集同样支持。
  用户自行清空旧数据后全量重建，交付阶段不执行真实行情验证或迁移比对；项目已移除 MySQL 依赖，单股与批量回测共用本地行情读取。
- [V1 主执行链重构](architecture/V1_EXECUTION_CORE_REFACTOR_PLAN_2026-10-20.md)：E00–E07 已完成，E08 集成与外部验证尚未收口。
- [Codex Web 策略隔离](architecture/CODEX_WEB_STRATEGY_ISOLATION_EXECUTION_PLAN_2026-10-12.md)：本地闭环与资源、平台、认证验收分别记录，未开放普通用户。
- [动态目标仓位](architecture/DYNAMIC_TARGET_WEIGHT_REFACTOR_PLAN_2026-09-15.md)：CLI 支持 curve/assess，Web reference 仍仅 curve，风险覆盖与完整资源验收待完成。
- [常驻运行时执行与验收记录](architecture/V1_RESIDENT_RUNTIME_LUNA_EXECUTION_PLAN_2026-09-09.md)：代码与本地完整门禁已收口，正式 Web27 exact/performance 仍待资源证据。

这些计划保留各自未完成事项；已关闭计划按[历史取回说明](archive/README.md)查询。

## 策略与因子研究

- [策略作者入口](../strategies/templates/README.md)：默认工作流、停止条件与模板选择。
- [唯一作者合同](../strategies/templates/CONTRACT.md)、[完整能力目录](../strategies/templates/CAPABILITIES.md)
  与[按需专题参考](../strategies/templates/reference/)：接口、金融不变量、数据、横截面、风控、参数和反馈。
- [Agent 文档索引](agent/README.md)：companion plugin、底层 runner 与用户显式要求的正式研究工作流。
- [因子研究快速入门](FACTOR_RESEARCH_QUICKSTART.md)：模板、配置绑定、CLI 评价与报告。
- [因子库](../factor_library/README.md)、[因子模板](../factor_library/templates/README.md)
  与[因子运行时](../factor_runtime/README.md)：公式、参数、统计、产物和只读 Web 边界。
- [策略字段字典](strategy_field_dictionary.md)：字段、单位与加载声明。

## Web 与前端

- [Web 操作与维护](../web/README.md)（`web/README.md`）：策略库、生产面板、研究工作区、维护台和交易日自动更新。
- [前端说明](../web/frontend/README.md)与[前端架构](../web/frontend/ARCHITECTURE.md)：页面行为、构建、发布与修改落点。
- [Web 安全模型](../web/SECURITY.md)与[Web 子系统索引](../web/docs/README.md)。
- [主线与服务器集成](architecture/SERVER_MAIN_INTEGRATION_2026-11-09.md)：部署模式与服务器能力保留。

## 验证与数据

- [验证索引](validation/README.md)（`docs/validation/README.md`）：数据、策略、性能预算与长窗口协议。
- [验证合同](validation/pydantic.md)：因果性、行序、OHLCV、账户、发布与正式证据边界。
- [验证指南](guides/VERIFICATION_GUIDE.md)与[测试指南](TESTING.md)：规划与执行边界、真实测试入口、Windows 环境与结果判读。
- [并行化指南](parallelization.md)：大批量独立策略的自动批次目录、常驻 worker、行情映射、增量账本、恢复与内存预算，以及真实性能验收。
- [配置参考](configuration/README.md)与[数据接入](full/data_onboarding.md)：配置优先级、统一行情、更新与恢复。
- [存储治理](STORAGE_GOVERNANCE.md)：output 清理、证据保留和工作树维护。

## 论文与发布

- [论文材料索引](paper_submission/README.md)：当前研究、保留的实验协议与历史稿件边界。
- [当前版本二区论文](paper_submission/current_q2/README.md)：已完成研究、冻结实验设计、英文正文、修订回复与复算入口。
  当前交付包括 PDF、可编译源码和精简统计复算材料；共享授权文件待补，完整审计账本保留在本地。
- [中文期刊投稿包](chinese_journal_submission/README.md)：中文稿、图表与历史 release 复现说明。
- [完整工作区说明](full/README.md)、[发行候选](full/release_candidate.md)
  与[公共源码发布合同](full/public_release.md)：完整 V1 的交付和证据要求。
- [开源发布说明](OPEN_SOURCE_RELEASE.md)、[安全政策](SECURITY.md)、[引用元数据](CITATION.cff)
  与[行为准则](CODE_OF_CONDUCT.md)。
- [变更记录](../CHANGELOG.md)：用户可见变化。

## 历史与独立项目

已完成、已替代的计划及重复完成报告从工作树移除，取回方法见 `docs/archive/README.md`。
仍承担冻结实验设计、复算输入或持久证据合同的文档保留，并明确其用途。

V2/V3 是独立 sibling 项目：`D:\项目\engine_v2\README.md` 与 `D:\项目\engine_v3\README.md`；
测试和发布在各自项目内维护。
