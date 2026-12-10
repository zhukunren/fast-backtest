# 工具索引

Status: active

本页由 `python tools/audit_module_inventory.py --write-index` 自动生成，请勿手工编辑。
入口类别、验证归属和维护性范围以 `config/module_inventory.json` 为准；用途取自模块 docstring。
常用命令和完整协议见 [工具使用说明](README.md)。内部模块和 worker 由上层入口调用。
日常从公共命令开始；自动化、内部实现和独立研究按需展开。分组不改变任何入口或验证要求。
研究归属取自同一清单的 module_families；冻结源码、协议和产物仍由各研究目录维护。

## 公共命令（32 个模块）

| 模块 | 类别 | 用途 |
| --- | --- | --- |
| [authoring_capability_eval.py](authoring_capability_eval.py) | public | Opt-in real-model authoring evaluation, separate from strategy production. |
| [benchmark_parallel.py](benchmark_parallel.py) | public | Measure stock partition requests using the real CLI in fresh processes. |
| [benchmark_quant_runtime.py](benchmark_quant_runtime.py) | public | Small token-free benchmark for the candidate quantitative runtime. |
| [build_factor_research.py](build_factor_research.py) | public | Build an isolated factor-research distribution from the current source snapshot. |
| [build_native_stock_shift.py](build_native_stock_shift.py) | public | Build and verify Windows x64 shift, rolling mean, and returns kernels. |
| [build_panel_parquet.py](build_panel_parquet.py) | public | Canonical CLI entry point for building the distributable Panel. |
| [build_validation_protocol.py](build_validation_protocol.py) | public | Generate strategy validation protocols with rolling walk-forward cases. |
| [build_web27_protocol.py](build_web27_protocol.py) | public | Build the frozen identity protocol for all 29 current Web strategy owners. |
| [check_topn_slice.py](check_topn_slice.py) | public | 查看 `merged_signals.csv` 在指定 `trade_date` 的 TopN 切片，快速核对信号合并与排序结果。 |
| [codex_campaign.py](codex_campaign.py) | public | 管理正式研究活动的预算、候选登记、状态与封存。 |
| [codex_factor.py](codex_factor.py) | public | Candidate Codex factor authoring facade. |
| [codex_strategy.py](codex_strategy.py) | public | 策略作者统一入口：能力查询、脚手架、描述、检查、回测与验证。 |
| [collect_plugin_market_data.py](collect_plugin_market_data.py) | public | Run the existing V1 TuShare collector from the user's own terminal. |
| [compare_web_result_digest.py](compare_web_result_digest.py) | public | Capture and compare semantic Web strategy result digests. |
| [experiments.py](experiments.py) | public | List or compare standardized experiment registry records. |
| [export_full_repo.py](export_full_repo.py) | public | Export a curated, installable V1 full-workspace public repository. |
| [inspect_run_artifacts.py](inspect_run_artifacts.py) | public | Inspect protocol artifacts for one completed backtest run. |
| [manage_artifact_generations.py](manage_artifact_generations.py) | public | Inspect and atomically activate immutable V1 artifact generations. |
| [manage_panel_snapshots.py](manage_panel_snapshots.py) | public | Freeze, inspect, and atomically activate immutable panel snapshots. |
| [multi_strategy_backtest.py](multi_strategy_backtest.py) | public | 使用常驻 worker 批量回测独立策略，复用只读行情，算子与账户状态逐策略独立。 |
| [output_gc.py](output_gc.py) | public | Inspect and clean disposable local storage. |
| [performance_budget.py](performance_budget.py) | public | Compare structured performance reports against a small JSON budget. |
| [profile_backtest.py](profile_backtest.py) | public | 对结构化回测 case 做定时剖析，输出总耗时、回测内核耗时与阶段耗时 JSON。 |
| [publish_strategy.py](publish_strategy.py) | public | Validate and publish a local strategy package, then optionally run and monitor it remotely. |
| [rewrite_acceptance.py](rewrite_acceptance.py) | public | Capture and compare paired reports for the destructive runtime rewrite. |
| [run_long_window_validation.py](run_long_window_validation.py) | public | 按固定历史窗口执行策略验证并汇总结果。 |
| [run_static_allocation_backtest.py](run_static_allocation_backtest.py) | public | Run a target-weight monthly ETF allocation backtest. |
| [stage_strategy_migration.py](stage_strategy_migration.py) | public | Stage portable published strategies and their original bindings for offline verification. |
| [update_panel_online.py](update_panel_online.py) | public | Update the local stock Panel by trading date with bounded-memory merging. |
| [validate_strategy.py](validate_strategy.py) | public | 对指定策略模块执行结构化验证协议，生成 JSON 和 Markdown 报告。 |
| [validate_strategy_spec.py](validate_strategy_spec.py) | public | CLI for the canonical strategy contract validator. |
| [verify_changed.py](verify_changed.py) | public | Plan and optionally run validation for the current change surface. |

<details>
<summary>自动化与验收（30 个模块）</summary>

| 模块 | 类别 | 用途 |
| --- | --- | --- |
| [audit_ci_constraints.py](audit_ci_constraints.py) | automation | — |
| [audit_complexity.py](audit_complexity.py) | automation | — |
| [audit_dependency_graph.py](audit_dependency_graph.py) | automation | Audit local import dependencies for cycles in the active product surface. |
| [audit_frontend_bundle.py](audit_frontend_bundle.py) | automation | — |
| [audit_frontend_dependencies.py](audit_frontend_dependencies.py) | automation | — |
| [audit_full_public_surface.py](audit_full_public_surface.py) | automation | Audit a curated V1 full-edition public repository candidate. |
| [audit_full_release.py](audit_full_release.py) | automation | — |
| [audit_grouped_coverage.py](audit_grouped_coverage.py) | automation | — |
| [audit_maintainability.py](audit_maintainability.py) | automation | — |
| [audit_module_inventory.py](audit_module_inventory.py) | automation | Validate declared ownership and report automatically measured workspace counts. |
| [audit_python_dependencies.py](audit_python_dependencies.py) | automation | — |
| [audit_web_strategy_drift.py](audit_web_strategy_drift.py) | automation | Verify published source bindings, or compare sources in a historical dual-library checkout. |
| [build_codex_plugin.py](build_codex_plugin.py) | automation | Build the desktop plugin, standalone V1 workspace kit and terminal collector. |
| [change_surface_metrics.py](change_surface_metrics.py) | automation | Build structured metrics for one or more validation change surfaces. |
| [data_quality_audit.py](data_quality_audit.py) | automation | Run explicit data-quality audit checks with validation enabled. |
| [factor_research_gate.py](factor_research_gate.py) | automation | Focused gate for the candidate factor authoring and evaluation surface. |
| [full_quality_gate.py](full_quality_gate.py) | automation | — |
| [generate_dependency_diagram.py](generate_dependency_diagram.py) | automation | Generate deterministic dependency graph artifacts from the local import graph. |
| [hotpath_smoke.py](hotpath_smoke.py) | automation | Small local hot-path timing checks for core price-frame operations. |
| [llm_authoring_gate.py](llm_authoring_gate.py) | automation | Durable gate for Codex strategy and candidate factor authoring workflows. |
| [perf_smoke.py](perf_smoke.py) | automation | 运行轻量性能 smoke case，并与基线文件比较，判断是否出现明显性能回退。 |
| [retired_panel_path_gate.py](retired_panel_path_gate.py) | automation | Static gate for retired per-stock panel compatibility paths. |
| [run_curated_regression.py](run_curated_regression.py) | automation | 按预先整理好的分组运行回归测试，减少每次手写长串 `pytest` 命令的成本。 |
| [smoke_full_public_repo.py](smoke_full_public_repo.py) | automation | Run the clean-checkout smoke required by the V1 full public edition. |
| [strategy_backtest_smoke.py](strategy_backtest_smoke.py) | automation | Local-price smoke backtest for project strategy libraries. |
| [strategy_static_check.py](strategy_static_check.py) | automation | CLI entry point for strategy static analysis. |
| [syntax_check.py](syntax_check.py) | automation | Parse managed Python sources or explicit paths without writing bytecode. |
| [test_run_metrics.py](test_run_metrics.py) | automation | Extract deterministic test-run and flakiness metrics from JUnit XML. |
| [validate_external_validation_report.py](validate_external_validation_report.py) | automation | — |
| [validate_full_gate_report.py](validate_full_gate_report.py) | automation | — |

</details>

<details>
<summary>内部实现与 worker（52 个模块）</summary>

| 模块 | 类别 | 用途 |
| --- | --- | --- |
| [_support/__init__.py](_support/__init__.py) | internal | Private implementations used by the tool command entrypoints. |
| [_support/data/__init__.py](_support/data/__init__.py) | internal | Internal market-data acquisition and panel maintenance. |
| [_support/data/panel_build_outputs.py](_support/data/panel_build_outputs.py) | internal | Validation, manifest and sidecar output for Panel builds. |
| [_support/data/panel_build_sources.py](_support/data/panel_build_sources.py) | internal | Filesystem paths shared by Parquet panel maintenance tools. |
| [_support/data/panel_build_stats.py](_support/data/panel_build_stats.py) | internal | Stable contracts and aggregation state for Panel builds. |
| [_support/data/panel_daily_anomalies.py](_support/data/panel_daily_anomalies.py) | internal | Persist per-date market data anomalies during collection. |
| [_support/data/panel_daily_catalog.py](_support/data/panel_daily_catalog.py) | internal | Latest security catalog maintenance; it never defines historical eligibility. |
| [_support/data/panel_daily_checkpoint.py](_support/data/panel_daily_checkpoint.py) | internal | Per-interface, per-query checkpoints scoped to a parent bundle and protocol. |
| [_support/data/panel_daily_sink.py](_support/data/panel_daily_sink.py) | internal | Bounded bucket segments and streaming stock/date merges for the daily updater. |
| [_support/data/panel_daily_sources.py](_support/data/panel_daily_sources.py) | internal | Validated, paginated daily TuShare transport used by every stock update mode. |
| [_support/data/panel_name_history.py](_support/data/panel_name_history.py) | internal | Deterministic namechange intervals; raw historical names never use today's catalog. |
| [_support/data/panel_online_io.py](_support/data/panel_online_io.py) | internal | Shared atomic I/O for the online Panel updater. |
| [_support/data/panel_online_stream.py](_support/data/panel_online_stream.py) | internal | Bounded reads and publication for an incremental, stock-major Panel. |
| [_support/module_inventory.py](_support/module_inventory.py) | internal | Discover managed Python sources and derive tool registry documentation. |
| [_support/performance/__init__.py](_support/performance/__init__.py) | internal | Performance diagnostics and reproducible comparison drivers. |
| [_support/performance/build_web27_protocol_support.py](_support/performance/build_web27_protocol_support.py) | internal | Freeze the replay identity for all 29 active Web strategy owners. |
| [_support/performance/hotpath_protocol.py](_support/performance/hotpath_protocol.py) | internal | Shared validation primitives for hot-path timing reports. |
| [_support/performance/rewrite_acceptance_capture_common.py](_support/performance/rewrite_acceptance_capture_common.py) | internal | Shared primitives for rewrite acceptance capture. |
| [_support/performance/rewrite_acceptance_capture_offline.py](_support/performance/rewrite_acceptance_capture_offline.py) | internal | Offline and deterministic owner capture for rewrite acceptance. |
| [_support/performance/rewrite_acceptance_capture_web_protocol.py](_support/performance/rewrite_acceptance_capture_web_protocol.py) | internal | Frozen Web protocol identity and staging helpers. |
| [_support/performance/rewrite_acceptance_capture_web_report.py](_support/performance/rewrite_acceptance_capture_web_report.py) | internal | Report aggregation for Web rewrite acceptance. |
| [_support/performance/rewrite_acceptance_capture_web_runner.py](_support/performance/rewrite_acceptance_capture_web_runner.py) | internal | Subprocess and resource measurement for Web rewrite acceptance. |
| [_support/performance/rewrite_acceptance_capture_web_worker.py](_support/performance/rewrite_acceptance_capture_web_worker.py) | internal | Isolated worker source used by Web rewrite acceptance. |
| [_support/performance/rewrite_acceptance_compare.py](_support/performance/rewrite_acceptance_compare.py) | internal | Fail-closed comparison for rewrite acceptance reports. |
| [_support/performance/rewrite_acceptance_final_returns.py](_support/performance/rewrite_acceptance_final_returns.py) | internal | Explicit lightweight acceptance: final cumulative returns only, never speed. |
| [_support/performance/rewrite_acceptance_freeze.py](_support/performance/rewrite_acceptance_freeze.py) | internal | Freeze the independent pre-isolation oracle and full current Web workload. |
| [_support/performance/rewrite_acceptance_projection.py](_support/performance/rewrite_acceptance_projection.py) | internal | Stable financial result projection for rewrite acceptance reports. |
| [_support/performance/rewrite_acceptance_stage_observer.py](_support/performance/rewrite_acceptance_stage_observer.py) | internal | Opt-in, closed feature-phase observation for serial frozen Web replay. |
| [_support/performance/smoke_measurements.py](_support/performance/smoke_measurements.py) | internal | Read comparable timing and peak RSS fields from current and historical smoke reports. |
| [_support/storage/__init__.py](_support/storage/__init__.py) | internal | Internal output and research artifact housekeeping. |
| [_support/storage/output_gc_artifacts.py](_support/storage/output_gc_artifacts.py) | internal | Expire tool artifacts and orphan Web runs without touching retained results. |
| [_support/storage/output_gc_logs.py](_support/storage/output_gc_logs.py) | internal | Consolidate legacy operational logs and enforce bounded retention. |
| [_support/storage/output_gc_pruning.py](_support/storage/output_gc_pruning.py) | internal | Discover and prune stale temporary workspaces and partial cache files. |
| [_support/storage/output_gc_safety.py](_support/storage/output_gc_safety.py) | internal | Filesystem safety primitives shared by output garbage-collection flows. |
| [_support/strategies/__init__.py](_support/strategies/__init__.py) | internal | Internal strategy batch, publishing and authoring tool support. |
| [_support/strategies/authoring_autonomous_eval.py](_support/strategies/authoring_autonomous_eval.py) | internal | Opt-in CLI agent evaluation with an isolated source copy and trusted replay. |
| [_support/strategies/authoring_model_probe.py](_support/strategies/authoring_model_probe.py) | internal | Bounded structured Codex calls for engineering evaluation; never execute answers. |
| [_support/strategies/strategy_batch_ledger.py](_support/strategies/strategy_batch_ledger.py) | internal | Append/update task records without rewriting the batch's completed history. |
| [_support/strategies/strategy_batch_runner.py](_support/strategies/strategy_batch_runner.py) | internal | Bounded resident CLI supervisor; all durable results belong to one ledger. |
| [_support/strategies/strategy_batch_worker.py](_support/strategies/strategy_batch_worker.py) | worker | Serial, trusted local-strategy worker with independent strategy modules. |
| [_support/strategies/strategy_publish_client.py](_support/strategies/strategy_publish_client.py) | internal | Authenticated upload and task polling for an existing JSHS Web service. |
| [_support/strategies/strategy_publish_package.py](_support/strategies/strategy_publish_package.py) | internal | Build a frozen strategy upload using the server's installation contracts. |
| [_support/validation/__init__.py](_support/validation/__init__.py) | internal | Internal coverage, inventory metrics and quality-gate execution. |
| [_support/validation/changed_paths.py](_support/validation/changed_paths.py) | internal | Normalize and decode Git paths for change-impact planning. |
| [_support/validation/coverage_grouping.py](_support/validation/coverage_grouping.py) | internal | — |
| [_support/validation/maintainability_scope.py](_support/validation/maintainability_scope.py) | internal | — |
| [_support/validation/public_surface_metrics.py](_support/validation/public_surface_metrics.py) | internal | Build deterministic counts for the supported public surface. |
| [_support/validation/quality_gate_output.py](_support/validation/quality_gate_output.py) | internal | — |
| [_support/validation/quality_gate_plan.py](_support/validation/quality_gate_plan.py) | internal | Canonical required/additional command plans for the full quality gate. |
| [_support/validation/quality_gate_process.py](_support/validation/quality_gate_process.py) | internal | Live command output and elapsed-time feedback for validation entrypoints. |
| [_support/validation/quality_gate_runtime.py](_support/validation/quality_gate_runtime.py) | internal | — |
| [agent_strategy_backtest.py](agent_strategy_backtest.py) | worker | Compatibility entrypoint for the single-candidate backtest worker. |

</details>

<details>
<summary>独立研究与归档（66 个模块）</summary>

| 模块 | 类别 | 用途 |
| --- | --- | --- |
| [../research/eswa_experiments/analysis.py](../research/eswa_experiments/analysis.py) | internal | Result extraction from the append-only ESWA experiment artifacts. |
| [../research/eswa_experiments/audit.py](../research/eswa_experiments/audit.py) | internal | Go/no-go checks for an executable ESWA protocol. |
| [../research/eswa_experiments/dsl.py](../research/eswa_experiments/dsl.py) | internal | A small, closed strategy language shared by LLM and non-LLM operators. |
| [../research/eswa_experiments/freeze.py](../research/eswa_experiments/freeze.py) | internal | Immutable candidate freeze and one-claim OOS evaluation. |
| [../research/eswa_experiments/objectives.py](../research/eswa_experiments/objectives.py) | internal | Common metric definitions and directional objective gaps. |
| [../research/eswa_experiments/operators.py](../research/eswa_experiments/operators.py) | internal | Search operators with explicit, comparable candidate semantics. |
| [../research/eswa_experiments/protocol.py](../research/eswa_experiments/protocol.py) | internal | Validation and identity for a frozen ESWA experiment protocol. |
| [../research/eswa_experiments/protocol_common.py](../research/eswa_experiments/protocol_common.py) | internal | Shared constants and primitive validators for ESWA protocol modules. |
| [../research/eswa_experiments/protocol_validation.py](../research/eswa_experiments/protocol_validation.py) | internal | Validation pipeline for normalized ESWA protocol payloads. |
| [../research/eswa_experiments/runner.py](../research/eswa_experiments/runner.py) | internal | Orchestration facade for matched-budget ESWA experiments. |
| [../research/eswa_experiments/runner_execution.py](../research/eswa_experiments/runner_execution.py) | internal | Candidate evaluation loop for the ESWA matched-budget runner. |
| [../research/eswa_experiments/runner_support.py](../research/eswa_experiments/runner_support.py) | internal | Shared input, identity, and trajectory helpers for the ESWA runner. |
| [../research/eswa_experiments/statistics.py](../research/eswa_experiments/statistics.py) | internal | Small dependency-light statistical primitives for the frozen analysis plan. |
| [../research/eswa_experiments/trajectory.py](../research/eswa_experiments/trajectory.py) | internal | Append-only trajectory records for reproducible search analysis. |
| [../research/paper_q2_study/analyze_formal.py](../research/paper_q2_study/analyze_formal.py) | automation | Recompute frozen screening endpoints and explicitly offline budget replays. |
| [../research/paper_q2_study/analyze_replication.py](../research/paper_q2_study/analyze_replication.py) | automation | Lock, audit, and recompute the prospectively specified independent replication. |
| [../research/paper_q2_study/benchmark_fixture.py](../research/paper_q2_study/benchmark_fixture.py) | automation | Public synthetic inputs and an independent exact account oracle for E1. |
| [../research/paper_q2_study/benchmark_worker.py](../research/paper_q2_study/benchmark_worker.py) | worker | One process for a native-engine comparison on a common synthetic account task. |
| [../research/paper_q2_study/build_jss_materials.py](../research/paper_q2_study/build_jss_materials.py) | automation | Package the paper's protocols, study outcomes and offline numerical verification. |
| [../research/paper_q2_study/build_manuscript_assets.py](../research/paper_q2_study/build_manuscript_assets.py) | automation | Generate publication figures and numeric TeX directly from the new evidence. |
| [../research/paper_q2_study/build_presubmission_assets.py](../research/paper_q2_study/build_presubmission_assets.py) | automation | Render bounded reviewer diagnostics and numerical-coordinate decision grids. |
| [../research/paper_q2_study/build_replication_assets.py](../research/paper_q2_study/build_replication_assets.py) | automation | Generate integrated manuscript tables and figures from locked replication results. |
| [../research/paper_q2_study/build_replication_bundle.py](../research/paper_q2_study/build_replication_bundle.py) | automation | Package semantic audits and the new cohort for credential-free statistical recomputation. |
| [../research/paper_q2_study/build_review_bundle.py](../research/paper_q2_study/build_review_bundle.py) | automation | Prepare a review attachment with complete statistical inputs and frozen runtime source. |
| [../research/paper_q2_study/build_revision_assets.py](../research/paper_q2_study/build_revision_assets.py) | automation | Build the revised paper's figures and tables from retained numerical evidence. |
| [../research/paper_q2_study/build_statistical_bundle.py](../research/paper_q2_study/build_statistical_bundle.py) | automation | Build a data-minimized statistical artifact; sharing permission is not inferred. |
| [../research/paper_q2_study/common.py](../research/paper_q2_study/common.py) | internal | Small deterministic identity helpers for the current-version paper study. |
| [../research/paper_q2_study/deadline_trial.py](../research/paper_q2_study/deadline_trial.py) | automation | Measure three ready-pool policies against the same real elapsed-time limit. |
| [../research/paper_q2_study/evaluate_formal.py](../research/paper_q2_study/evaluate_formal.py) | worker | One formal outcome from frozen source, locked judgments and explicit study inputs. |
| [../research/paper_q2_study/formal_models.py](../research/paper_q2_study/formal_models.py) | automation | Run frozen generation and blind scoring jobs without accessing outcomes. |
| [../research/paper_q2_study/formal_protocol.py](../research/paper_q2_study/formal_protocol.py) | automation | Freeze the new study before formal candidate generation and outcomes. |
| [../research/paper_q2_study/freeze.py](../research/paper_q2_study/freeze.py) | automation | Freeze current committed source and a small, non-outcome-selected pilot input. |
| [../research/paper_q2_study/label_semantics.py](../research/paper_q2_study/label_semantics.py) | internal | Reconstruct all position cycles without changing the frozen financial labels. |
| [../research/paper_q2_study/persistent_model.py](../research/paper_q2_study/persistent_model.py) | automation | Persistent Codex transport with a fresh tool-disabled thread for every measurement. |
| [../research/paper_q2_study/prepare_pilot.py](../research/paper_q2_study/prepare_pilot.py) | automation | Create a fixed pilot generation packet and lock packet-only judge inputs. |
| [../research/paper_q2_study/presubmission_analysis.py](../research/paper_q2_study/presubmission_analysis.py) | automation | Bounded post hoc selection and cost diagnostics; never collects new model/outcome data. |
| [../research/paper_q2_study/render_manuscript.py](../research/paper_q2_study/render_manuscript.py) | automation | Build the new manuscript and page renders without changing research evidence. |
| [../research/paper_q2_study/replication_collect.py](../research/paper_q2_study/replication_collect.py) | internal | Audit immutable replication records and retain failures in the full funnel. |
| [../research/paper_q2_study/replication_model_calls.py](../research/paper_q2_study/replication_model_calls.py) | internal | Retained whole-process costs and fixed retries for independent model calls. |
| [../research/paper_q2_study/replication_model_worker.py](../research/paper_q2_study/replication_model_worker.py) | worker | One fresh, tool-disabled model process for a bounded replication attempt. |
| [../research/paper_q2_study/replication_outcome_worker.py](../research/paper_q2_study/replication_outcome_worker.py) | worker | One independently replicated outcome; frozen runtime imports and exact task bindings. |
| [../research/paper_q2_study/replication_preflight.py](../research/paper_q2_study/replication_preflight.py) | automation | Synthetic semantic-packet smoke only; no new financial candidate/outcome. |
| [../research/paper_q2_study/replication_protocol.py](../research/paper_q2_study/replication_protocol.py) | automation | Freeze a fresh candidate cohort after explicit task-semantic preflights. |
| [../research/paper_q2_study/replication_replay.py](../research/paper_q2_study/replication_replay.py) | internal | Paired ready-pool schedules with costs attached to their original blocks. |
| [../research/paper_q2_study/replication_run.py](../research/paper_q2_study/replication_run.py) | automation | Execute the fixed independent cohort without outcome-driven replacement. |
| [../research/paper_q2_study/replication_semantics.py](../research/paper_q2_study/replication_semantics.py) | internal | Explicit simulator task supplied identically to new generators and judges. |
| [../research/paper_q2_study/replication_statistics.py](../research/paper_q2_study/replication_statistics.py) | internal | Prespecified paired screening estimates for the fresh replication cohort. |
| [../research/paper_q2_study/resume_formal.py](../research/paper_q2_study/resume_formal.py) | automation | Resume immutable outcome jobs when memory is available, logging deferred time. |
| [../research/paper_q2_study/review_statistics.py](../research/paper_q2_study/review_statistics.py) | automation | Recompute the JSS study's principal estimates from reviewer-facing observations. |
| [../research/paper_q2_study/review_tables.py](../research/paper_q2_study/review_tables.py) | internal | Render the executable tables and figures accompanying the JSS manuscript. |
| [../research/paper_q2_study/revise.py](../research/paper_q2_study/revise.py) | automation | Create auditable post hoc revision results from unmodified frozen evidence. |
| [../research/paper_q2_study/revision_account_checks.py](../research/paper_q2_study/revision_account_checks.py) | automation | Human-checkable account examples executed against the frozen production core. |
| [../research/paper_q2_study/revision_analysis.py](../research/paper_q2_study/revision_analysis.py) | internal | Exploratory influence, cost and activity analyses of the frozen paper cohort. |
| [../research/paper_q2_study/revision_replay.py](../research/paper_q2_study/revision_replay.py) | internal | Post hoc paired finite-pool scheduling; no model or financial re-evaluation. |
| [../research/paper_q2_study/run_benchmarks.py](../research/paper_q2_study/run_benchmarks.py) | automation | Serial, interleaved native baselines; pilot parity precedes the frozen series. |
| [../research/paper_q2_study/run_formal_outcomes.py](../research/paper_q2_study/run_formal_outcomes.py) | automation | Audit the blinded cohort and run every frozen outcome with retained process costs. |
| [../research/paper_q2_study/run_model.py](../research/paper_q2_study/run_model.py) | automation | Run a bounded, tool-disabled Codex measurement; retain exact inputs and output. |
| [../research/paper_q2_study/semantic_audit.py](../research/paper_q2_study/semantic_audit.py) | automation | Quantify label changes for every frozen primary outcome, including negatives. |
| [../research/paper_q2_study/semantic_statistics.py](../research/paper_q2_study/semantic_statistics.py) | automation | Post hoc uncertainty and relative-cost audits without editing the manuscript. |
| [archive_research_evidence.py](archive_research_evidence.py) | public | Archive or selectively prune research evidence directories. |
| [eswa_experiment_runner.py](eswa_experiment_runner.py) | public | CLI for the executable ESWA experiment protocol. |
| [eswa_experiments/__init__.py](eswa_experiments/__init__.py) | internal | Executable research contracts for the ESWA experiment protocol. |
| [eswa_freeze.py](eswa_freeze.py) | public | CLI for candidate freeze and one-time OOS evaluation. |
| [eswa_protocol_audit.py](eswa_protocol_audit.py) | public | CLI for the ESWA protocol Go/no-go gate. |
| [eswa_result_extract.py](eswa_result_extract.py) | public | Extract publication-ready summaries from an ESWA experiment output directory. |
| [paper_q2_study/__init__.py](paper_q2_study/__init__.py) | internal | Current-version paper experiments with separate pilot and formal evidence. |

</details>
