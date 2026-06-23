# Architecture Docs

本目录只保留当前主项目仍需要的架构入口和少量运行记录。主项目目标是 V1 日线回测小系统；V2 位于 `projects/engine_v2/`，不侵入主项目。

## 当前入口

- `docs/architecture/CURRENT_ARCHITECTURE.md` - 当前真实架构。
- `docs/architecture/PANEL_REAL_TRADING_STATE_FIX_2026-06-15.md` - panel 快路径真实交易状态修复记录。
- `docs/architecture/PROJECT_9_SCORE_READINESS.md` - 9 分目标、验收边界和剩余风险。
- `docs/architecture/MAINTAINABILITY_DEBT_REGISTER.md` - 大文件和历史工程痕迹的拆分优先级。
- `docs/architecture/OPEN_SOURCE_REFACTOR_PLAN_2026-06-04.md` - 高质量开源重构方案、公开 API、目录收口和发布门禁。
- `docs/architecture/REPOSITORY_SLIM_BOUNDARY_2026-05-26.md` - 仓库瘦身边界与防回潮规则。
- `docs/architecture/PARQUET_PANEL_DATA_LAYER_PLAN_2026-05-29.md` - 本地 Parquet panel 数据层记录。
- `docs/architecture/PANEL_SUMMARY_TABLE_FASTPATH_PLAN_2026-05-28.md` - summary table fast path 记录。
- `docs/architecture/SLOT_BROKER_IMPLEMENTATION_PLAN_2026-04-16.md` - slot broker 运行语义记录。
- `docs/architecture/WEB_DAILY_HOLDINGS_REVIEW_PLAN_2026-04-17.md` - Web 策略库持仓回看记录。
- `docs/architecture/V1_CLI_EXIT_CODE_PLAN_2026-04-08.md` - V1 CLI 退出码记录。
- `docs/architecture/V2_V3_ISOLATION_POLICY_2026-04-12.md` - 独立项目/轨道隔离规则。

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
