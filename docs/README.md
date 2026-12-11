# 项目文档

## 从这里开始

在仓库根目录运行 `python main.py` 启动回测，运行 `python -m web` 打开 Web 工作台。[快速开始](QUICKSTART.md)说明依赖、数据准备和首次回测。
交易语义、配置和故障处理见[项目手册 `docs/handbook.md`](handbook.md)与[故障排查](TROUBLESHOOTING.md)。

## 权威文档与维护入口

- [产品边界 `docs/PRODUCT_BOUNDARY.md`](PRODUCT_BOUNDARY.md)说明日线 V1 的支持范围。
- [当前源码布局与架构 `docs/architecture/CURRENT_ARCHITECTURE.md`](architecture/CURRENT_ARCHITECTURE.md)与[架构图 `docs/architecture/DIAGRAMS.md`](architecture/DIAGRAMS.md)说明一次请求怎样进入引擎并产出结果。
- [引擎与账户政策](architecture/SESSION_AND_ENGINES.md#引擎与账户政策)说明新增预设时如何绑定工厂，以及如何在独立会话中验证同名预设。
- [模块所有权](architecture/MODULE_OWNERSHIP.md)定位交易日历、股票池、枚举及因子的维护位置，并列出[冻结策略仍使用的三个导入](architecture/MODULE_OWNERSHIP.md#冻结策略与历史来源)。[工具说明 `tools/README.md`](../tools/README.md)与[命令索引](../tools/INDEX.md)列出维护入口。

## 策略与因子研究

- 编写策略从[作者入口](../strategies/templates/README.md)开始，接口与能力分别见[作者合同](../strategies/templates/CONTRACT.md)和[能力目录](../strategies/templates/CAPABILITIES.md)。[本地草稿](../strategies/templates/README.md#本地工作区草稿)提供可选的独立输出目录。动态目标仓位见[实际账户 NAV/DD 风控](../strategies/templates/reference/target_weight.md#实际账户-navdd-风控)。
- 批量研究见[Strategy Lab](../projects/strategy_lab/README.md)。因子公式、评价和模板见[因子研究快速入门](FACTOR_RESEARCH_QUICKSTART.md)与[因子研究子项目](../projects/factor_research/README.md)。
- [收益标签口径](../projects/factor_research/README.md#收益标签口径)说明交易时点、复权输入和结果身份。
- [Codex 桌面插件](agent/CODEX_PLUGIN.md)说明中文选股、查询策略胜率、TuShare 行情更新、公开 V1 运行包及安装验收。[Agent 文档索引](agent/README.md)收录 runner 和正式研究工作流。

## Web 与前端

[Web 使用与维护 `web/README.md`](../web/README.md)涵盖目录、报告、固定回测版本的策略对比和后台任务。[前端架构](../web/frontend/ARCHITECTURE.md)与[Web 安全模型](../web/SECURITY.md)说明界面和权限边界。
[Web 安全模型](../web/SECURITY.md#认证和公开数据)列出任务、服务凭据和公开结果的边界。
带命令能力的[策略助手](../web/README.md#ai-助手)及 Codex 操作员使用管理凭据。

## 验证与数据

- [变更到验证命令 `docs/CHANGE_RECIPES.md`](CHANGE_RECIPES.md)与[测试指南](TESTING.md)说明如何按改动范围运行检查。
- [验证索引 `docs/validation/README.md`](validation/README.md)汇集金融、运行时和发布合同。不在索引重复测试数量、覆盖率或单次运行结果。
- [配置参考](configuration/README.md)、[行情接入与历史 ST 口径](full/data_onboarding.md#build-and-update-the-tushare-panel)和[数据字段字典](strategy_field_dictionary.md)提供字段与输入要求。[存储治理](STORAGE_GOVERNANCE.md)说明运行产物和验证证据的保留位置。

## 论文与发布

[研究工作区](../research/README.md)集中保存活动草稿、[按实验归组的策略](../research/strategies/README.md)、批量负载和论文复算工具。[公开源码发布](OPEN_SOURCE_RELEASE.md)说明产品导出边界，[发行合同](full/public_release.md)列出交付验证。

## 当前维护与待验收事项

[架构目录](architecture/README.md)维护现行合同和待验收计划。[维护性债务登记](architecture/MAINTAINABILITY_DEBT_REGISTER.md)记录长期约束。

## 历史与独立项目

[历史取回说明 `docs/archive/README.md`](archive/README.md)与[清债证据合同 `docs/architecture/V1_DEBT_ARCHITECTURE_CLOSEOUT_2026-07-25.md`](architecture/V1_DEBT_ARCHITECTURE_CLOSEOUT_2026-07-25.md)提供验收记录和归档依据。V2、V3 分别在独立仓库 `../engine_v2/` 和 `../engine_v3/` 维护。
