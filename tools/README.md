# Tools 工具总览

`tools/` 放的是面向日常开发、验证、研究与运维的小型 CLI 工具。
大多数脚本都支持：

```powershell
python tools/<script>.py --help
```

这样可以直接查看参数说明和示例用法。

## 常用入口

### 回归 / 冒烟

- `tools/quality_gate.py`
  - 用途：统一质量门禁入口，串起编译、结构边界测试、离线 smoke、策略静态检查、数据质量 audit，并可在 `--profile full` 时追加真实回测矩阵；性能检查由 `perf_smoke` / `hotpath_smoke` 作为显式步骤接入。
  - 常用：
    ```powershell
    python tools/quality_gate.py --dry-run
    python tools/quality_gate.py --profile quick --skip-perf
    python tools/quality_gate.py --profile full --json-out output/tools/quality_gate/full.json
    ```
- `tools/ci_smoke.py`
  - 用途：本地轻量 CI 冒烟，顺序执行 `compileall`、离线 smoke、curated gate、`pytest -q`
  - 常用：
    ```powershell
    python tools/ci_smoke.py
    python tools/ci_smoke.py --skip-gate
    ```
- `tools/run_curated_regression.py`
  - 用途：按固定分组跑快速回归；`gate` 组合会顺序跑债务边界、Pydantic audit smoke、perf smoke 和 hotpath smoke
  - 常用：
    ```powershell
    python tools/run_curated_regression.py --group all
    python tools/run_curated_regression.py --group gate --dry-run
    python tools/run_curated_regression.py --group integration --dry-run
    python tools/run_curated_regression.py --group integration --dry-run --json-out output/agent_evidence/curated_regression_integration_dry_run.json
    ```
- `tools/data_quality_audit.py`
  - 用途：显式打开 Pydantic 记录级校验并运行离线 smoke 或数据源边界审计
  - 常用：
    ```powershell
    python tools/data_quality_audit.py --target offline-smoke
    python tools/data_quality_audit.py --target local-source --json-out output/agent_evidence/data_quality_audit_local_source.json
    python tools/data_quality_audit.py --target price-frame-quality --input tests_support/fixtures/offline_smoke --json-out output/agent_evidence/price_frame_quality.json
    python tools/data_quality_audit.py --target trade-calendar
    python tools/data_quality_audit.py --target mysql-boundary-dry-run
    python tools/data_quality_audit.py --target price-cache-normalization
    ```
- `tools/perf_smoke.py`
  - 用途：跑性能 smoke 并和基线比较；`--repeat-runs` 可用中位数降低单次抖动
  - 常用：
    ```powershell
    python tools/perf_smoke.py
    python tools/perf_smoke.py --repeat-runs 3
    python tools/perf_smoke.py --update-baseline
    ```
- `tools/performance_budget.py`
  - 用途：读取 `perf_smoke.py` / `profile_backtest.py` 的 JSON 输出，与耗时预算或 baseline 比较；适合在 PR evidence 中固定性能预算。
  - 常用：
    ```powershell
    python tools/performance_budget.py --report output/tools/perf_smoke/perf_smoke_latest.json --baseline tools/perf_baseline.json
    python tools/performance_budget.py --report output/tools/profile/offline_smoke.json --budget docs/validation/performance_budget.example.json
    ```
- `tools/hotpath_smoke.py`
  - 用途：无 DB 的核心局部热路径计时，覆盖价格规范化、日期切片、共享缓存切片、Parquet L2 读取，并与 `tools/hotpath_baseline.json` 比较
  - 常用：
    ```powershell
    python tools/hotpath_smoke.py
    python tools/hotpath_smoke.py --case price_slice,shared_slice --rows 10000 --repeat 5
    python tools/hotpath_smoke.py --case parquet_l2_roundtrip --rows 10000 --repeat 5
    python tools/hotpath_smoke.py --update-baseline
    ```
- `tools/profile_backtest.py`
  - 用途：输出结构化回测 profile JSON
  - 常用：
    ```powershell
    python tools/profile_backtest.py --case offline_smoke
    python tools/profile_backtest.py --case offline_smoke --json-out output/tools/profile/offline_smoke.json
    python tools/profile_backtest.py --case mysql_real --stock-limit 200 --start-date 20240101 --end-date 20251231
    ```
  - `mysql_real` 会从 MySQL `stock_db` 的真实行情表枚举股票代码；也可用 `--stock-codes 300001.SZ,300002.SZ` 显式指定。`--stock-limit 0` 表示不限数量。
- `tools/benchmark_panel_fastpath.py`
  - 用途：基于真实回测，多轮对比 `PRICE_PANEL_SOURCE=off`、`summary_table`、`parquet` 的一致性和性能。
  - 现在通过 `profile_backtest.py` 的显式 `--panel-source/--panel-path/...` 参数传递 panel 配置，不再依赖子进程环境变量。
  - 常用：
    ```powershell
    python tools/benchmark_panel_fastpath.py --repeats 3 --stock-limit 500 --start-date 20260401 --end-date 20260429 --n-jobs 1
    python tools/benchmark_panel_fastpath.py --strategies strategies/generated/codex_cross_sectional_momentum_rank.py --offset-days 80 --repeats 3
    ```
  - 输出位于 `output/tools/panel_benchmark/`，包含每轮 profile JSON、汇总 JSON、median/p95 和 `final_net_value`/`signal_stock_count` 一致性检查。
  - MySQL 总表大股票池读取可配合：
    ```powershell
    $env:PRICE_PANEL_BATCH_CODES="250"
    $env:PRICE_PANEL_READ_WORKERS="8"
    ```
- `tools/build_panel_parquet.py`
  - 用途：从 MySQL `stock_daily_all` 迁移生成本地 Parquet panel 数据集，作为后续回测主数据源。
  - 常用：
    ```powershell
    python tools/build_panel_parquet.py --source-table stock_daily_all --output data/panel_cache/stock_daily --partition-by-year --replace --verify
    python tools/build_panel_parquet.py --source-table stock_daily_all --output data/panel_cache/stock_daily --partition-by-year --incremental-days 10 --verify
    python tools/build_panel_parquet.py --source-table stock_daily_all --output data/panel_cache/stock_daily.parquet --replace --verify
    ```
  - 每次写出会在数据集旁生成 `*.manifest.json`，记录 schema、行数、股票数、日期范围和刷新窗口；`data/panel_cache/` 是本地生成数据，默认不提交。
- `tools/update_panel_cache.py`
  - 用途：日常刷新本地 Parquet panel 的薄入口，默认等价于从 `stock_daily_all` 刷新最近 10 个自然日、按年分区并校验。
  - 常用：
    ```powershell
    python tools/update_panel_cache.py
    python tools/update_panel_cache.py --end-date 20260429 --dry-run
    python tools/update_panel_cache.py --incremental-days 30
    ```
  - 需要全量重建时仍使用 `tools/build_panel_parquet.py --replace`，避免日常命令误覆盖完整数据集。
- `tools/prewarm_price_l2_cache.py`
  - 用途：从本地 `*_data.csv` 预热并验证 Parquet L2 行情缓存
  - 常用：
    ```powershell
    python tools/prewarm_price_l2_cache.py --stock-data-dir output/pipeline/stock_data --limit 100
    python tools/prewarm_price_l2_cache.py --stock-data-dir _pytest_tmp/test_basic_sample --json-out output/agent_evidence/prewarm_l2.json
    ```
  - 启用 `PRICE_L2_CACHE=1` 后，主行情读取链路会在本地 CSV 前优先尝试新鲜 Parquet L2；MySQL OHLCV 需额外设置 `PRICE_L2_MYSQL_MODE=write_through|read_stale` 才接入 L2，`read_stale` 只在缓存覆盖请求窗口时跳过 MySQL；可用 `PRICE_L2_CACHE_WRITE=0` 临时关闭回写。
- `tools/builde_summary_table.py`
  - 用途：从 MySQL 单股表（如 `000001_sz`）聚合生成全市场列式总表，默认目标表为 `stock_daily_all`，默认 dry-run。
  - 常用：
    ```powershell
    python tools/builde_summary_table.py --limit 20 --dry-run
    python tools/builde_summary_table.py --target-table stock_daily_all --execute --replace --verify
    python tools/builde_summary_table.py --target-table stock_daily_all --workers 4 --execute --verify
    ```
- `tools/check_summary_table_indexes.py`
  - 用途：检查 `stock_daily_all` 是否具备 panel 快路径需要的 `stock_code,trade_date` 与 `trade_date,stock_code` 复合索引；默认只读检查。
  - 常用：
    ```powershell
    python tools/check_summary_table_indexes.py --table stock_daily_all --json-out output/tools/panel_benchmark/summary_table_indexes.json
    python tools/check_summary_table_indexes.py --table stock_daily_all --apply
    ```
- `tools/v2_rule_acceptance_matrix.py`
  - 用途：对 Engine V2 rule DSL 运行 deterministic runtime smoke；可追加校验一个已有 `RuleProfileSpec` 规则模块。
  - 常用：
    ```powershell
    python tools/v2_rule_acceptance_matrix.py
    python tools/v2_rule_acceptance_matrix.py --rule-module strategies.templates.v2_rule_template --json-out output/tools/v2_rule_acceptance_matrix_with_template.json
    ```
- `tools/v2_real_acceptance_matrix.py`
  - 用途：通过 root session 入口运行真实数据 V1/V2 或 V2-only 验收矩阵；`--engines v2` 成功时分类为 `v2_only_completed`，可用 `--v2-rule-module` 给 V2 run 注入交易规则模块，V1 控制组不受影响。
  - 常用：
    ```powershell
    python tools/v2_real_acceptance_matrix.py --engines v2 --window 20250401:20250430 --v2-rule-module strategies.templates.v2_rule_template --json-out output/tools/v2_real_acceptance_rule_template.json
    python tools/v2_real_acceptance_matrix.py --engines v2,v1 --v2-rule-module strategies.templates.v2_rule_template --output-dir output/tools/v2_real_acceptance_rule_template
    ```
- `tools/real_backtest_acceptance_matrix.py`
  - 用途：项目级真实回测验收矩阵，在 `v2_real_acceptance_matrix.py` 之上增加 strategy set 与 `PRICE_PANEL_SOURCE` 维度，用于固定真实策略、真实窗口、panel on/off 的质量门禁。
  - 常用：
    ```powershell
    python tools/real_backtest_acceptance_matrix.py --engines v2 --window 20250401:20250430 --panel-sources off --json-out output/tools/real_backtest_acceptance/matrix.json
    python tools/real_backtest_acceptance_matrix.py --engines v2,v1 --panel-sources off,parquet --strategy strategies/generated/codex_2024_2026_qualified_reclaim_chase.py
    ```
- `tools/v2_rule_validation_pipeline.py`
  - 用途：一键验收 V2 规则模块，串起 `RuleProfileSpec` 加载/生成、synthetic runtime smoke 和真实 V2 acceptance。
  - 常用：
    ```powershell
    python tools/v2_rule_validation_pipeline.py --rule-module strategies.templates.v2_rule_template --window 20250401:20250430 --json-out output/tools/v2_rule_validation/template_pipeline.json
    python tools/v2_rule_validation_pipeline.py --request "按分数加权买入Top4，持仓10天或止盈15%或止损8%卖出。" --name score_weighted_exit --window 20250401:20250430
    python tools/v2_rule_validation_pipeline.py --rule-module strategies.templates.v2_rule_template --skip-real
    ```
- `tools/v2_signal_acceptance_matrix.py`
  - 用途：对 V2-native `build_v2_signals(panel)` 策略做 synthetic panel smoke，验证模块加载、静态约束、事件列、side、score 与 `SignalIntent` 转换。
  - 常用：
    ```powershell
    python tools/v2_signal_acceptance_matrix.py --strategy strategies.templates.v2_panel_strategy_template --json-out output/tools/v2_signal_acceptance_matrix.json
    ```
- `tools/v2_native_rule_combo_matrix.py`
  - 用途：一键验收 V2-native `build_v2_signals(panel)` 信号模板与多个 V2 rule template 的组合链路；默认跑 `v2_panel_strategy_template` 搭配七条 tracked production-family 规则模板。
  - 常用：
    ```powershell
    python tools/v2_native_rule_combo_matrix.py --json-out output/tools/v2_native_rule_combo_matrix/matrix.json --output-dir output/tools/v2_native_rule_combo_matrix/runs
    python tools/v2_native_rule_combo_matrix.py --rule-module strategies.templates.v2_rule_pyramid_add_template --window 20250401:20250430
    ```
- `tools/v2_strategy_rule_validation_pipeline.py`
  - 用途：一键验收 V2 signal strategy + RuleProfile 组合；可接收已有模块，也可用自然语言分别生成 signal/rule 后跑 synthetic smoke 和可选真实组合验收。
  - 常用：
    ```powershell
    python tools/v2_strategy_rule_validation_pipeline.py --signal-strategy strategies.templates.v2_panel_strategy_template --rule-module strategies.templates.v2_rule_topn_equal_weight_template --skip-real
    python tools/v2_strategy_rule_validation_pipeline.py --signal-request "MA5大于MA10且成交量排名前20%买入。" --rule-request "最多持仓4只，按TopN等权买入。" --name ma_volume_topn --skip-real
    ```
- `tools/v2_llm_generation_acceptance.py`
  - 用途：批量读取 `docs/validation/v2_llm_generation_cases.json`，逐条调用 signal+rule 联合 pipeline，形成 LLM 生成成功率和质量门槛报告；`expected` 会校验生成规则的 portfolio 字段以及横截面 signal 代码特征；默认只跑 synthetic smoke，显式加 `--real` 后才跑真实 V2 combo acceptance。
  - 常用：
    ```powershell
    python tools/v2_llm_generation_acceptance.py --cases docs/validation/v2_llm_generation_cases.json --case-id ma_volume_topn_equal_weight
    python tools/v2_llm_generation_acceptance.py --cases docs/validation/v2_llm_generation_cases.json --real --case-id ma_volume_topn_equal_weight
    ```
- `tools/v2_stage_perf_report.py`
  - 用途：读取 `v2_real_acceptance_matrix.py` 或组合矩阵内的真实验收报告，汇总 V2 stage timings、intent/order/fill/rejection 和行情加载诊断。
  - 常用：
    ```powershell
    python tools/v2_stage_perf_report.py output/tools/v2_real_acceptance_rule_template.json --json-out output/tools/v2_stage_perf_report.json
    ```

### 策略 / 信号

- `tools/multi_strategy_backtest.py`
  - 用途：批量顺序回测多个策略并汇总 `summary.csv`
  - 常用：
    ```powershell
    python tools/multi_strategy_backtest.py
    python tools/multi_strategy_backtest.py --dir strategies/custom --keep-artifacts
    ```
- `tools/validate_strategy.py`
  - 用途：对策略模块执行结构化验证协议
  - 常用：
    ```powershell
    python tools/validate_strategy.py
    python tools/validate_strategy.py --module strategies.generated.demo
    ```
- `tools/strategy_static_check.py`
  - 用途：对 LLM/template 生成策略做无执行 AST 静态检查，覆盖必需函数、禁止 `get_config()`、rolling/shift 前排序、`direction` 常量合法性等模板红线。
  - 常用：
    ```powershell
    python tools/strategy_static_check.py strategies/templates/v2_panel_strategy_template.py strategies/templates/factor_driven_template.py
    python tools/strategy_static_check.py strategies/generated/demo.py --json-out output/tools/strategy_static/demo.json
    python tools/strategy_static_check.py strategies/generated/legacy_demo.py --allow-get-config
    ```
- `tools/check_topn_slice.py`
  - 用途：查看 `merged_signals.csv` 在指定交易日的 TopN 切片
  - 常用：
    ```powershell
    python tools/check_topn_slice.py --date 2025-05-16 --top 10
    python tools/check_topn_slice.py --date 2025-05-16 --top 10 --json-out output/agent_evidence/topn_slice_2025-05-16.json
    ```

### AI / 研究

- `tools/benchmark_ai_models.py`
  - 用途：横向比较不同 AI 模型在策略生成任务上的成功率、耗时和指标
  - 常用：
    ```powershell
    python tools/benchmark_ai_models.py --max-iters 2 --candidate-count 3
    ```
- `python -m ai.cli --v2-rule`
  - 用途：按自然语言生成 Engine V2 规则模块。AI 只生成 JSON overrides，本地会编译为 `RuleProfileSpec`，写出 `.py` 后默认执行 runtime smoke。
  - 常用：
    ```powershell
    python -m ai.cli --v2-rule --name score_weighted_exit --request "按分数加权买入Top4，持仓10天或止盈15%或止损8%卖出。" --v2-rule-validation-json-out output/tools/score_weighted_exit_rule_smoke.json
    python -m ai.cli --v2-rule --name draft_rule --request "保持默认A股TopN规则。" --skip-v2-rule-validation
    ```
- 因子工具已迁入独立项目：`projects/factor_research/tools/evaluate_factor.py`
  - 用途：评估单个因子模块并输出结果 JSON
  - 常用：
    ```powershell
    python -m projects.factor_research.factorlab.tools.evaluate_factor projects.factor_research.factors.builtin.price_volume_trend
    ```
- `tools/research_limitup_gene_pullback_board_top2.py`
  - 用途：针对 `limitup_gene_pullback_board_top2` 的定向参数研究
  - 常用：
    ```powershell
    python tools/research_limitup_gene_pullback_board_top2.py --mode sweep
    ```

### 运维 / 辅助

- `tools/add_trade_date_indexes.py`
  - 用途：为 MySQL 表补 `trade_date` 索引
  - 常用：
    ```powershell
    python tools/add_trade_date_indexes.py --db both
    python tools/add_trade_date_indexes.py --db stock --apply
    ```
- `tools/render_graphs.py`
  - 用途：把 `docs/graphs/*.dot` 渲染成 PNG
  - 常用：
    ```powershell
    python tools/render_graphs.py
    ```
- `tools/git_path_guard.py`
  - 用途：限制 V2/V3/integration 轨道的 staged 路径边界
  - 常用：
    ```powershell
    python tools/git_path_guard.py --track v2
    ```
- `tools/install_track_isolation.py`
  - 用途：安装 `.githooks` 并打印推荐的独立 worktree 命令
  - 常用：
    ```powershell
    python tools/install_track_isolation.py
    ```

## 附属数据文件

- `tools/perf_baseline.json`
  - `tools/perf_smoke.py` 的默认性能基线文件
- `tools/hotpath_baseline.json`
  - `tools/hotpath_smoke.py` 的默认局部热路径基线文件
- `tools/benchmark_cases.sample.jsonl`
  - `tools/benchmark_ai_models.py` 的示例 benchmark case 集

## 使用建议

- 改了交易/合并/执行链后，优先跑 `python tools/run_curated_regression.py --group unit`
- 改了性能敏感路径后，跑 `python tools/perf_smoke.py`；改了核心局部热路径时再加 `python tools/hotpath_smoke.py`
- 接入新数据源或排查脏数据时，跑 `python tools/data_quality_audit.py --target local-source`
- 改了策略协议或策略模块后，跑 `python tools/validate_strategy.py`
- 需要排查 TopN 排序或切片结果时，用 `python tools/check_topn_slice.py --date ...`
