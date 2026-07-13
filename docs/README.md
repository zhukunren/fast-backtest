# Docs Index

Status: active
Last verified: 2026-06-24

本索引只列当前导航入口。历史计划、旧审计、已完成修复记录和 superseded 方案统一从 `docs/archive/README.md` 进入。

## Read First

- `docs/ACTIVE_ENTRYPOINTS.md` - 日常最短入口和验证命令。
- `docs/handbook.md` - 主项目使用手册：运行、配置、目录、策略、验证。
- `docs/internal_workspace.md` - 内部主仓入口、V1 语义、性能路径和验证命令。

## Current Indexes

- `docs/architecture/README.md` - 当前架构事实、边界和架构归档入口。
- `docs/architecture/CURRENT_ARCHITECTURE.md` - 当前真实架构。
- `docs/architecture/MAINTAINABILITY_DEBT_REGISTER.md` - 大文件和历史工程痕迹的拆分优先级。
- `docs/architecture/PROJECT_9_SCORE_READINESS.md` - 9 分目标边界、性能预算和剩余风险。
- `docs/public/README.md` - `jshs` 公开包 alpha 用户文档入口。
- `docs/public/public_repository.md` - 公开仓库固定导出形态与发布边界。
- `docs/strategy_field_dictionary.md` - 策略字段、单位、多横截面 rank/市场宽度聚合契约、策略语义声明和 AI 生成策略注意事项。
- `docs/validation/README.md` - 校验文档索引。
- `docs/validation/performance_budget.example.json` - 性能预算示例。
- `tools/build_validation_protocol.py` - rolling OOS / walk-forward 策略验真协议生成器。

## Specialized Indexes

- `docs/agent/README.md` - agent 策略生成、验证和晋级边界入口。
- `docs/agent/AI_STRATEGY_FACTORY.md` - AI 策略生成闭环、真实回测性能入口、advisory JSON 索引和可审计证据协议说明。
- `docs/agent/AGENT_STRATEGY_BACKTEST_RUNNER.md` - agent 单候选策略回测 runner 合约、结构化产物和建议字段语义说明。
- `docs/full/README.md` - 完整工作区交付入口：V1 CLI、Web、数据、策略库和 full gate。
- `strategies/templates/README.md` - rule-first AI 策略模板、运行时边界、功能选择和自检清单。
- `tools/README.md` - 工具脚本速查。
- `web/README.md` - Web 策略库说明。

## Historical Records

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

`tools/perf_smoke.py` 默认包含 warmup，并正式采样 3 次取中位数；比较 profile 中的回测内核耗时 `backtest_elapsed_sec`，降低 Windows 冷启动和 fixture 读盘噪声；端到端耗时仍会写入报告。触及热路径时不要跳过 `hotpath_smoke`。
