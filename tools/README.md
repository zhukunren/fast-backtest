# Tools

`tools/` 只保留主项目 V1 回测、性能、数据和策略校验相关脚本。

大多数脚本支持：

```powershell
python tools/<script>.py --help
```

## 必跑验证

```powershell
python tests/test_offline_smoke.py
python tools/perf_smoke.py
python tools/hotpath_smoke.py
python tools/check_topn_slice.py --date 2025-05-16 --top 10
```

## 回归

- `tools/quality_gate.py`：统一质量门禁。
- `tools/ci_smoke.py`：本地轻量 CI。
- `tools/run_curated_regression.py`：固定分组回归。

```powershell
python tools/quality_gate.py --dry-run
python tools/ci_smoke.py
python tools/run_curated_regression.py --group unit
python tools/run_curated_regression.py --group integration
python tools/run_curated_regression.py --group e2e
python tools/run_curated_regression.py --group gate --dry-run
```

## 公开包发布校验

- `tools/audit_open_source.py`：检查公开包源码、文档、manifest 和依赖边界。
- `tools/audit_public_hygiene.py`：检查公开候选文件中的秘钥、本机路径、带凭据连接串和过大文件。
- `tools/audit_sample_data.py`：检查公开 sample data 的字段、排序、OHLCV 关系和 synthetic 声明。
- `tools/check_release_version.py`：检查 `pyproject.toml`、`jshs.__version__`、`CHANGELOG.md` 和发布 tag 的版本一致性。
- `tools/check_release_artifacts.py`：检查构建后的 wheel/sdist 内容边界。
- `tools/export_public_repo.py`：导出不含内部顶层目录的公开仓库 snapshot。
- `tools/smoke_installed_wheel.py`：安装构建后的 wheel 并运行公开示例。
- `tools/smoke_public_snapshot.py`：导出公开 snapshot 后在 snapshot 内独立安装、测试、构建和运行示例。

```powershell
python tools/audit_open_source.py
python tools/audit_public_hygiene.py
python tools/audit_sample_data.py
python tools/check_release_version.py
python tools/export_public_repo.py --target output/public_repo_check --clean
python tools/smoke_public_snapshot.py --target output/public_repo_smoke
python -m build --outdir dist_public
python tools/check_release_artifacts.py dist_public
python tools/smoke_installed_wheel.py
```

## 性能

- `tools/perf_smoke.py`：offline smoke 性能基线。
- `tools/hotpath_smoke.py`：价格切片、缓存、Parquet L2 等局部热路径。
- `tools/profile_backtest.py`：结构化 profile JSON。
- `tools/performance_budget.py`：对比 baseline 或预算。
- `tools/benchmark_panel_fastpath.py`：真实回测 panel fast path 对比。

```powershell
python tools/perf_smoke.py --repeat-runs 3
python tools/hotpath_smoke.py
python tools/profile_backtest.py --case offline_smoke --json-out output/tools/profile/offline_smoke.json
python tools/performance_budget.py --report output/tools/profile/offline_smoke.json --budget docs/validation/performance_budget.example.json
python tools/benchmark_panel_fastpath.py --repeats 3 --stock-limit 500
```

## 数据

- `tools/build_panel_parquet.py`：默认从 TuShare 在线行情构建本地 Parquet panel；显式 `--source summary_table` 时才读 MySQL 总表。
- `tools/update_panel_cache.py`：日常增量刷新本地 panel，默认走 TuShare。
- `tools/check_summary_table_indexes.py`：检查 MySQL 总表索引。
- `tools/prewarm_price_l2_cache.py`：预热 Parquet L2 行情缓存。
- `tools/data_quality_audit.py`：数据质量审计。
- `tools/builde_summary_table.py`：构建 `stock_daily_all` 总表。

```powershell
python tools/update_panel_cache.py
python tools/build_panel_parquet.py --start-date 20240101 --end-date 20260609 --output data/panel_cache/stock_daily --tushare-workers auto --verify
python tools/build_panel_parquet.py --source summary_table --source-table stock_daily_all --output data/panel_cache/stock_daily --partition-by-year --replace --verify
python tools/data_quality_audit.py --target local-source
```

数据更新脚本不内置 TuShare token 或 MySQL 密码。运行需要通过环境变量提供凭据：

```powershell
$env:TS_TOKENS="token1,token2"    # 或 $env:TS_TOKEN="token"
$env:MYSQL_PASSWORD="..."
```

`--tushare-workers auto` 为默认值，自动线程上限默认 4；如需调整可设置 `TUSHARE_AUTO_WORKERS_MAX` 或显式传入线程数。

## 策略

- `tools/strategy_static_check.py`：策略源码静态检查；读取 `STRATEGY_LIMITS` 并对复杂度超预算生成 warning。
- `tools/strategy_backtest_smoke.py`：离线 fixture 回测策略库，验证策略能否加载并跑完整 V1 回测链路。
- `tools/validate_strategy.py`：策略验真。
- `tools/multi_strategy_backtest.py`：多策略顺序回测。
- `tools/check_topn_slice.py`：检查指定交易日 TopN 切片。

```powershell
python tools/strategy_static_check.py strategies/templates/template.py
python tools/strategy_backtest_smoke.py --no-web --limit 3
python tools/validate_strategy.py --module strategy_library.builtin.offline_smoke
python tools/multi_strategy_backtest.py --dir strategy_library/custom --keep-artifacts
python tools/check_topn_slice.py --date 2025-05-16 --top 10
```
