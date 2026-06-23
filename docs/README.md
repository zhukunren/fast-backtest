# Docs Index

当前文档只描述主项目的 V1 小系统事实。历史计划、旧审计和已废弃方向只从 `docs/archive/README.md` 或对应独立项目目录进入。

## Active Entry Points

- `docs/ACTIVE_ENTRYPOINTS.md` - 日常最短入口和验证命令。
- `docs/internal_workspace.md` - 内部主仓入口、V1 语义、性能路径和验证命令。
- `docs/handbook.md` - 主项目使用手册：运行、配置、目录、策略、验证。
- `docs/architecture/CURRENT_ARCHITECTURE.md` - 当前真实架构。
- `docs/architecture/PANEL_REAL_TRADING_STATE_FIX_2026-06-15.md` - panel 快路径真实交易状态修复记录。
- `docs/architecture/PROJECT_9_SCORE_READINESS.md` - 9 分目标边界、性能预算和剩余风险。
- `docs/architecture/OPEN_SOURCE_REFACTOR_PLAN_2026-06-04.md` - 高质量开源重构目标、公开 API、目录、门禁和发布路线。
- `docs/public/README.md` - `jshs` 公开包 alpha 用户文档入口。
- `docs/public/why_jshs.md` - 公开包差异化、当前证据和不适用场景。
- `docs/architecture/REPOSITORY_SLIM_BOUNDARY_2026-05-26.md` - 仓库瘦身边界与防回潮规则。
- `docs/validation/README.md` - 校验文档索引。
- `docs/validation/long_window.md` - 真实数据长窗口 profile、预算和夜间验证说明。
- `docs/validation/pydantic.md` - Pydantic 数据校验与配置级语义校验说明。
- `docs/validation/performance_budget.example.json` - 性能预算示例。
- `docs/agent/README.md` - agent 策略生成、验证和晋级边界入口。
- `docs/strategy_field_dictionary.md` - 策略字段、单位、多横截面 rank 契约、策略语义声明和 AI 生成策略注意事项。
- `strategies/templates/README.md` - AI 策略模板、运行时边界、功能选择和自检清单。
- `tools/README.md` - 工具脚本速查。
- `web/README.md` - Web 策略库说明。
- `docs/archive/README.md` - 历史文档入口。

## 独立项目

- `projects/engine_v2/README.md` - V2 独立项目入口。V2 不参与主项目 CLI、Web、配置或策略加载链。

## 固定快速回归入口

```powershell
python tools/run_curated_regression.py --group unit
python tools/run_curated_regression.py --group integration
python tools/run_curated_regression.py --group e2e
```

`tools/run_curated_regression.py` 是固定快速回归入口的单点来源；需要查看底层 pytest 命令时使用 `--dry-run`。

## 性能和 smoke

```powershell
python tests/test_offline_smoke.py
python tools/perf_smoke.py
python tools/hotpath_smoke.py
python tools/check_topn_slice.py --date 2025-05-16 --top 10
```

`tools/perf_smoke.py` 默认包含 warmup，降低 Windows 冷启动噪声。触及热路径时不要跳过 `hotpath_smoke`。
