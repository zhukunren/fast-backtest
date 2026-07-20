# Architecture Docs

Status: active
Last verified: 2026-07-17

本目录只保留当前主项目仍需要的架构事实源、长期边界和活动架构项目。活动项目必须准确标注已落地阶段与剩余验收；已完成计划、代码审查和修复记录从 `docs/archive/README.md` 进入。

## 当前入口

- `docs/architecture/CURRENT_ARCHITECTURE.md` - 当前真实架构。
- `docs/architecture/MAINTAINABILITY_DEBT_REGISTER.md` - 大文件和历史工程痕迹的拆分优先级。
- `docs/architecture/PROJECT_9_SCORE_READINESS.md` - 9 分目标、验收边界和剩余风险。
- `docs/architecture/REPOSITORY_SLIM_BOUNDARY_2026-05-26.md` - 仓库瘦身边界与防回潮规则。
- `docs/architecture/V2_V3_ISOLATION_POLICY_2026-04-12.md` - 独立项目/轨道隔离规则。

## 活动项目

- `docs/architecture/COMPOSABLE_BACKTEST_ENGINE_REFACTOR_2026-07-14.md` - V1 装配式回测核心破坏式重构立项与验收合同；D0-D3、Web 14/14 与 rollback 已通过，Attempt 3 因三引擎 wall/decision CI inconclusive 返回 failed；本地 calendar、CPU affinity/有效性 guard 已冻结并有单 engine smoke，D4 in progress；D5 not started。

活动项目不能覆盖 `CURRENT_ARCHITECTURE.md` 的事实源地位；当前运行形态与剩余发布风险均以该事实文档为准。

## 公开包边界

- `docs/public/README.md` - `jshs` 公开包 alpha 用户文档入口。
- `docs/public/public_repository.md` - 公开仓库固定导出形态与发布边界。

## 历史记录

- `docs/archive/README.md` - 历史材料的 Git 取回方式；归档正文不再复制保存在活动树中。

## 独立项目

- `projects/engine_v2/README.md`
- `projects/engine_v2/docs/README.md`

## 快速回归

```powershell
python tools/run_curated_regression.py --group unit
python tools/run_curated_regression.py --group integration
python tools/run_curated_regression.py --group e2e
```

性能和 smoke：

```powershell
python tests/test_offline_smoke.py
python tools/perf_smoke.py
python tools/hotpath_smoke.py
python tools/check_topn_slice.py --date 2025-05-16 --top 10
```
