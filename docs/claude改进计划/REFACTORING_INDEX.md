# JSHS 改进计划文档索引

Status: proposed  
Last updated: 2026-08-24

## 推荐执行入口

- [可执行改进计划](./PRACTICAL_IMPROVEMENT_PLAN_2026-08-24.md)：四周 V1 保守演进计划，
  以可复现基线、首次使用者测试、现有配置覆盖机制和 `verify_changed` 门禁为核心。

该计划当前为 `PROPOSED_FOR_REVIEW`。获批前不得把其中阶段状态标为已开始；实施时仍以
`docs/handbook.md`、`docs/architecture/CURRENT_ARCHITECTURE.md`、`docs/PRODUCT_BOUNDARY.md`、
`strategies/API.md` 和 `config/change-impact.json` 为权威合同。

## 清理记录

2026-08-24 已删除未采纳的早期草案及旧进度文件。当前目录只保留本索引和上述可执行改进计划，
避免旧的 V2/V3 删除、engine 切换、配置 schema 替换及进程内“沙箱”方案被误当作现行任务。

## 状态维护

实施获批后，每个阶段使用独立 PR，并在 PR 中记录结构化验证报告和未运行项。核心计划完成或取消后，
本索引从主活动文档入口撤下；历史和决策证据由 Git 与对应 PR 保留。
