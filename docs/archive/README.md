# Archive

历史计划、审查、评分和已完成修复记录从工作树移除，本目录维护取回方法和替代入口。当前事实以
`docs/handbook.md`、`docs/PRODUCT_BOUNDARY.md` 和
`docs/architecture/CURRENT_ARCHITECTURE.md` 为准。

[历史架构证据](ARCHITECTURE_EVIDENCE.md)按日期保存从现状说明中移出的 Web 发布、隔离专项、依赖升级与覆盖率记录。

## 取回方法

先查原路径历史，再读取仍包含该文件的提交：

```powershell
git log --all -- <original-path>
git show <commit>:<original-path>
```

如果 `<commit>` 是删除提交，使用其父提交：

```powershell
git show <commit>^:<original-path>
```

## 已替代入口

| 历史路径 | 当前替代入口 |
| --- | --- |
| `docs/ACTIVE_ENTRYPOINTS.md` | `docs/README.md`、`docs/handbook.md` |
| `docs/internal_workspace.md` | `docs/handbook.md` |
| `docs/architecture/REPOSITORY_SLIM_BOUNDARY_2026-05-26.md` | `docs/PRODUCT_BOUNDARY.md` |
| `docs/architecture/COMPOSABLE_BACKTEST_ENGINE_REFACTOR_2026-07-14.md` | `docs/architecture/CURRENT_ARCHITECTURE.md`、`docs/architecture/V1_DEBT_ARCHITECTURE_CLOSEOUT_2026-07-25.md` |
| `docs/architecture/PROJECT_9_SCORE_READINESS.md` | 同 SHA full-gate 报告、当前架构和债务登记 |
| `web/docs/WEB_CACHE_GENERATION_PLAN_2026-07-16.md` | `web/README.md`、`CURRENT_ARCHITECTURE.md`、2026-07-24 Web release 证据 |
| `docs/agent/archive/README.md` | `docs/agent/README.md` |
| `docs/agent/CODEX_STRATEGY_ITERATION_REDESIGN_PROPOSAL.md` | `.agents/skills/strategy-research/SKILL.md`、`strategies/templates/README.md`、`strategies/templates/CONTRACT.md` |
| `docs/architecture/PANEL_HYBRID_EXECUTION_IMPLEMENTATION_PLAN_2026-08-05.md` | `docs/architecture/CURRENT_ARCHITECTURE.md` |
| `docs/architecture/V1_UNIFIED_BREAKING_CUTOVER_PLAN_2026-07-28.md` | `docs/architecture/CURRENT_ARCHITECTURE.md` |
| `docs/architecture/UNIFIED_FACTOR_RESEARCH_RUNTIME_BREAKING_REFACTOR_PLAN_2026-08-25.md` | `docs/architecture/CURRENT_ARCHITECTURE.md`、`docs/handbook.md` |
| `docs/architecture/S8_DECISION_PROGRAM_MIGRATION_BOUNDARY_2026-08-25.md` | `docs/architecture/CURRENT_ARCHITECTURE.md`、`docs/validation/pydantic.md` |
| `docs/claude改进计划/PRACTICAL_IMPROVEMENT_PLAN_2026-08-24.md` | `docs/README.md`、`docs/CHANGE_RECIPES.md`、`docs/handbook.md` |
| `docs/claude改进计划/REFACTORING_INDEX.md` | `docs/README.md` |
| `CLEANUP_GUIDE.md` | `tools/output_gc.py`、`docs/handbook.md` |
| `research/papers/chinese_journal_submission/cas_zone3_manuscript.md` | `research/papers/chinese_journal_submission/chinese_journal_manuscript.md` |
| `research/papers/chinese_journal_submission/DELIVERY_CHECKLIST.md` | `research/papers/chinese_journal_submission/submission_checklist.md` |
| `.cleanup_plan.md` | `tools/output_gc.py`、`docs/handbook.md` |
| `docs/architecture/V2_V3_ISOLATION_POLICY_2026-04-12.md` | `docs/PRODUCT_BOUNDARY.md`、sibling `engine_v2`/`engine_v3` 项目 |
| `research/papers/chinese_journal_submission/systematic_publication_plan.md` | `research/papers/chinese_journal_submission/submission_guide.md` |
| `docs/architecture/V1_PANEL_NATIVE_PERFORMANCE_BREAKING_REFACTOR_PLAN_2026-08-05.md` | `docs/architecture/CURRENT_ARCHITECTURE.md` |
| `docs/paper_llm_agent_strategy_engine_draft.md` | `research/papers/paper_submission/softwarex_manuscript.md`、`research/papers/chinese_journal_submission/chinese_journal_manuscript.md` |
| `web/frontend/UI_IMPROVEMENTS.md` | `web/frontend/` 当前实现和 `web/README.md` |

## 2026-11-10 清理的历史材料

以下材料已从工作树移除，原路径及其内容仍可通过上述 Git 命令查询：

- `docs/architecture/` 中已标为 `DONE` 的 mark-to-market、统一 LLM-native 和单次并行 DAG 重构计划，
  以及被常驻运行时执行方案替代的 Luna Reserve 设计备份。当前合同见
  [当前架构](../architecture/CURRENT_ARCHITECTURE.md)，未完成事项见 [架构索引](../architecture/README.md)。
- 本目录中的旧清理计划、2026-09-04 文档整理记录、中文系统投稿规划、V2/V3 隔离说明、
  panel-native 已完成计划和旧论文草稿。当前入口见 [项目索引](../README.md)。
- 因子研究的增强总结、两份任务完成报告、旧新功能速查与完整演示。当前操作集中于
  [因子研究快速入门](../FACTOR_RESEARCH_QUICKSTART.md)、[模板说明](../../projects/factor_research/src/factor_library/templates/README.md)
  和[运行时说明](../../projects/factor_research/src/factor_runtime/README.md)。根目录历史 CHANGELOG 中的旧文档路径按 Git 历史查询。
- `research/papers/paper_submission/` 中旧 ESWA V1/V3 投稿计划、旧启动指南和执行清单、V2 实验蓝图、
  SoftwareX Current-Version V2 设计与待补证据草稿，以及被当前论文路线替代的 CAS Q2 V2/V3 计划和交接。
  已发布快照的正文、图表、复现协议与声明继续保留；当前入口见 [论文索引](../../research/papers/paper_submission/README.md)。
- `current_q2` 中已完成的写作大纲与大修任务计划。结果和补充分析边界由
  [主稿](../../research/papers/paper_submission/current_q2/manuscript.tex)、[修订回复](../../research/papers/paper_submission/current_q2/revision_response.md)
  与[冻结实验设计](../../research/papers/paper_submission/current_q2/experiment_plan.md)维护。

仍在实施或待正式验收的计划，以及冻结实验设计、复算包输入、持久证据合同不按完成报告清理。
文档清理不改变原始记录、正式报告、证据标签、金融不变量或 required CI。

## 2026-11-10 工具退役

- 删除已完成实验的 pilot 准备、无调用方的单候选 worker、数据预热补正和特定 Backtrader 次序/随机重复诊断脚本；
  正式重放、数值分析、稿件渲染和统计复算工具继续保留。
- 删除旧数据库 client/gap、旧 SQLite 补列器及其原始字段传输、旧日期缓存和无引用命名包。
  当前行情入口为 `tools/update_panel_online.py`，查询断点归 `tools/_support/panel_daily_checkpoint.py`。
- 删除绑定历史工作树与固定空间估计的一次性清理脚本。日常存储维护使用
  `tools/output_gc.py` 或 `tools/cleanup_cache.ps1`，保留已有清理保护。
- 旧实现专用测试随实现退役；当前数据与作者合同、正式证据以及冻结论文记录继续保留。

原工具路径可按本页开头的 Git 命令查询；自动工具清单以 `tools/INDEX.md` 和模块登记为准。
