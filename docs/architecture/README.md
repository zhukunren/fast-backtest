# Architecture Docs

Status: active
Last verified: 2026-07-25

本目录只保留当前事实、长期约束和一个活动实施计划。

## 当前文档

- `docs/architecture/CURRENT_ARCHITECTURE.md` - 当前运行结构和调用链的唯一事实源。
- `docs/architecture/MAINTAINABILITY_DEBT_REGISTER.md` - 当前硬红线、精确棘轮、优先级和重开规则。
- `docs/architecture/V1_DEBT_ARCHITECTURE_IMPLEMENTATION_PLAN_2026-07-24.md` - V1/Web/`src/jshs` 当前唯一活动清债计划；`WP-00`、`WP-01`、`WP-02`、`WP-10`、`WP-11`、`WP-12`、`WP-13`、`WP-14`、`WP-20`、`WP-21`、`WP-22` 已完成，下一项为 `WP-23`。
- `docs/architecture/V2_V3_ISOLATION_POLICY_2026-04-12.md` - 独立项目隔离治理；V2 位于 `projects/engine_v2/`，V2/V3 均不属于当前实施范围。

产品保留面和仓库防回潮规则见 `docs/PRODUCT_BOUNDARY.md`。使用和验证命令见
`docs/handbook.md`，不在架构索引中重复。

## 维护规则

- 当前代码事实变化时更新 `CURRENT_ARCHITECTURE.md`。
- 债务指标改善时在同一变更中下调 `MAINTAINABILITY_DEBT_REGISTER.md` 的精确棘轮。
- 活动计划完成后从工作树删除，使用 Git 保存历史，不再复制到 `docs/archive/`。
- 历史材料取回方法见 `docs/archive/README.md`。
