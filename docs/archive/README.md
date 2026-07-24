# Archive

历史计划、审查、评分和已完成修复记录不复制到活动工作树中。当前事实以
`docs/handbook.md`、`docs/PRODUCT_BOUNDARY.md` 和
`docs/architecture/CURRENT_ARCHITECTURE.md` 为准。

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
| `docs/architecture/COMPOSABLE_BACKTEST_ENGINE_REFACTOR_2026-07-14.md` | `docs/architecture/CURRENT_ARCHITECTURE.md`、当前 V1 清债计划 |
| `docs/architecture/PROJECT_9_SCORE_READINESS.md` | 同 SHA full-gate 报告、当前架构和债务登记 |
| `web/docs/WEB_CACHE_GENERATION_PLAN_2026-07-16.md` | `web/README.md`、`CURRENT_ARCHITECTURE.md`、2026-07-24 Web release 证据 |
| `docs/agent/archive/README.md` | `docs/agent/README.md` |
| `web/frontend/UI_IMPROVEMENTS.md` | `web/frontend/` 当前实现和 `web/README.md` |
