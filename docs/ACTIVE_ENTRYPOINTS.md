# Active Entrypoints

## Read First

- `docs/handbook.md` - 主项目运行和配置手册。
- `docs/architecture/CURRENT_ARCHITECTURE.md` - 当前代码结构。
- `docs/architecture/PROJECT_9_SCORE_READINESS.md` - 9 分目标和验收边界。
- `docs/architecture/REPOSITORY_SLIM_BOUNDARY_2026-05-26.md` - 瘦身边界与防回潮规则。

## Run

```powershell
python main.py
python -m web
```

## Verify

```powershell
python tests/test_offline_smoke.py
python tools/perf_smoke.py
python tools/hotpath_smoke.py
python tools/check_topn_slice.py --date 2025-05-16 --top 10
```

## Common Tasks

- 改交易、净值、缓存、行情切片或批量调度：跑 `perf_smoke.py` 和 `hotpath_smoke.py`。
- `hotpath_smoke.py` 不会自动创建缺失 baseline；只有明确重冻结完整四项基线时才使用 `--update-baseline`。
- 改策略契约：跑 `tools/strategy_static_check.py` 和 `tools/validate_strategy.py`。
- 刷新本地 panel：跑 `tools/update_panel_cache.py`。
- 使用 Web 策略库：读 `web/README.md`。
