# 工具索引

Status: active

本页由 `python tools/audit_module_inventory.py --write-index` 自动生成，请勿手工编辑。
入口类别、验证归属和维护性范围以 `config/module_inventory.json` 为准；用途取自模块 docstring。
常用命令和完整协议见 [工具使用说明](README.md)。内部模块和 worker 由上层入口调用。

| 模块 | 类别 | 用途 |
| --- | --- | --- |
| [agent_strategy_backtest.py](agent_strategy_backtest.py) | worker | Agent-safe single strategy backtest runner. |
| [archive_research_evidence.py](archive_research_evidence.py) | public | Archive or selectively prune research evidence directories. |
| [audit_ci_constraints.py](audit_ci_constraints.py) | automation | — |
| [audit_complexity.py](audit_complexity.py) | automation | — |
| [audit_dependency_graph.py](audit_dependency_graph.py) | automation | Audit local import dependencies for cycles in the active product surface. |
| [audit_frontend_bundle.py](audit_frontend_bundle.py) | automation | — |
| [audit_frontend_dependencies.py](audit_frontend_dependencies.py) | automation | — |
| [audit_full_public_surface.py](audit_full_public_surface.py) | automation | Audit a curated V1 full-edition public repository candidate. |
| [audit_full_release.py](audit_full_release.py) | automation | — |
| [audit_grouped_coverage.py](audit_grouped_coverage.py) | automation | — |
| [audit_maintainability.py](audit_maintainability.py) | automation | — |
| [audit_mark_to_market_paths.py](audit_mark_to_market_paths.py) | automation | Audit active execution code for retired terminal-close branches. |
| [audit_module_inventory.py](audit_module_inventory.py) | automation | Validate declared ownership and report automatically measured workspace counts. |
| [audit_python_dependencies.py](audit_python_dependencies.py) | automation | — |
| [audit_web_strategy_drift.py](audit_web_strategy_drift.py) | automation | Report differences between independent Web strategy owners and references. |
| [authoring_capability_eval.py](authoring_capability_eval.py) | public | Opt-in real-model authoring evaluation, separate from strategy production. |
| [authoring_model_probe.py](authoring_model_probe.py) | internal | Bounded structured Codex calls for engineering evaluation; never execute answers. |
| [benchmark_codex_strategy.py](benchmark_codex_strategy.py) | public | CLI benchmark for the retained market-feature strategy owner. |
| [benchmark_parallel.py](benchmark_parallel.py) | public | Measure stock partition requests using the real CLI in fresh processes. |
| [benchmark_quant_runtime.py](benchmark_quant_runtime.py) | public | Small token-free benchmark for the candidate quantitative runtime. |
| [build_panel_parquet.py](build_panel_parquet.py) | public | Canonical CLI entry point for building the distributable Panel. |
| [build_summary_table.py](build_summary_table.py) | public | Build an all-stock daily table from per-stock MySQL tables. |
| [build_validation_protocol.py](build_validation_protocol.py) | public | Generate strategy validation protocols with rolling walk-forward cases. |
| [build_web27_protocol.py](build_web27_protocol.py) | public | Build the frozen identity protocol for all 29 current Web strategy owners. |
| [build_web27_protocol_support.py](build_web27_protocol_support.py) | internal | Freeze the replay identity for all 29 active Web strategy owners. |
| [change_surface_metrics.py](change_surface_metrics.py) | automation | Build structured metrics for one or more validation change surfaces. |
| [check_topn_slice.py](check_topn_slice.py) | public | 用途: |
| [codex_campaign.py](codex_campaign.py) | public | — |
| [codex_factor.py](codex_factor.py) | public | Candidate Codex factor authoring facade. |
| [codex_strategy.py](codex_strategy.py) | public | — |
| [compare_experiments.py](compare_experiments.py) | public | Compare two standardized experiment registry records. |
| [compare_web_result_digest.py](compare_web_result_digest.py) | public | Capture and compare semantic Web strategy result digests. |
| [coverage_grouping.py](coverage_grouping.py) | internal | — |
| [data_quality_audit.py](data_quality_audit.py) | automation | Run explicit data-quality audit checks with validation enabled. |
| [data_quality_targets.py](data_quality_targets.py) | internal | Target command routing for the data-quality audit tool. |
| [eswa_experiment_runner.py](eswa_experiment_runner.py) | public | CLI for the executable ESWA experiment protocol. |
| [eswa_experiments/__init__.py](eswa_experiments/__init__.py) | internal | Executable research contracts for the ESWA experiment protocol. |
| [eswa_experiments/analysis.py](eswa_experiments/analysis.py) | internal | Result extraction from the append-only ESWA experiment artifacts. |
| [eswa_experiments/audit.py](eswa_experiments/audit.py) | internal | Go/no-go checks for an executable ESWA protocol. |
| [eswa_experiments/dsl.py](eswa_experiments/dsl.py) | internal | A small, closed strategy language shared by LLM and non-LLM operators. |
| [eswa_experiments/freeze.py](eswa_experiments/freeze.py) | internal | Immutable candidate freeze and one-claim OOS evaluation. |
| [eswa_experiments/objectives.py](eswa_experiments/objectives.py) | internal | Common metric definitions and directional objective gaps. |
| [eswa_experiments/operators.py](eswa_experiments/operators.py) | internal | Search operators with explicit, comparable candidate semantics. |
| [eswa_experiments/protocol.py](eswa_experiments/protocol.py) | internal | Validation and identity for a frozen ESWA experiment protocol. |
| [eswa_experiments/protocol_common.py](eswa_experiments/protocol_common.py) | internal | Shared constants and primitive validators for ESWA protocol modules. |
| [eswa_experiments/protocol_validation.py](eswa_experiments/protocol_validation.py) | internal | Validation pipeline for normalized ESWA protocol payloads. |
| [eswa_experiments/runner.py](eswa_experiments/runner.py) | internal | Orchestration facade for matched-budget ESWA experiments. |
| [eswa_experiments/runner_execution.py](eswa_experiments/runner_execution.py) | internal | Candidate evaluation loop for the ESWA matched-budget runner. |
| [eswa_experiments/runner_support.py](eswa_experiments/runner_support.py) | internal | Shared input, identity, and trajectory helpers for the ESWA runner. |
| [eswa_experiments/statistics.py](eswa_experiments/statistics.py) | internal | Small dependency-light statistical primitives for the frozen analysis plan. |
| [eswa_experiments/trajectory.py](eswa_experiments/trajectory.py) | internal | Append-only trajectory records for reproducible search analysis. |
| [eswa_freeze.py](eswa_freeze.py) | public | CLI for candidate freeze and one-time OOS evaluation. |
| [eswa_protocol_audit.py](eswa_protocol_audit.py) | public | CLI for the ESWA protocol Go/no-go gate. |
| [eswa_result_extract.py](eswa_result_extract.py) | public | Extract publication-ready summaries from an ESWA experiment output directory. |
| [export_full_repo.py](export_full_repo.py) | public | Export a curated, installable V1 full-workspace public repository. |
| [factor_research_gate.py](factor_research_gate.py) | automation | Focused gate for the candidate factor authoring and evaluation surface. |
| [full_quality_gate.py](full_quality_gate.py) | automation | — |
| [generate_dependency_diagram.py](generate_dependency_diagram.py) | automation | Generate deterministic dependency graph artifacts from the local import graph. |
| [git_environment.py](git_environment.py) | internal | — |
| [git_path_guard.py](git_path_guard.py) | automation | 用途: |
| [hotpath_protocol.py](hotpath_protocol.py) | internal | Shared validation primitives for hot-path timing reports. |
| [hotpath_smoke.py](hotpath_smoke.py) | automation | Small local hot-path timing checks for core price-frame operations. |
| [inspect_run_artifacts.py](inspect_run_artifacts.py) | public | Inspect protocol artifacts for one completed backtest run. |
| [list_experiments.py](list_experiments.py) | public | List standardized experiment registry records. |
| [llm_authoring_gate.py](llm_authoring_gate.py) | automation | Durable gate for Codex strategy and candidate factor authoring workflows. |
| [maintainability_scope.py](maintainability_scope.py) | internal | — |
| [manage_artifact_generations.py](manage_artifact_generations.py) | public | Inspect and atomically activate immutable V1 artifact generations. |
| [manage_panel_snapshots.py](manage_panel_snapshots.py) | public | Freeze, inspect, and atomically activate immutable panel snapshots. |
| [module_inventory.py](module_inventory.py) | internal | Read the single tool registry and derive its documentation. |
| [multi_strategy_backtest.py](multi_strategy_backtest.py) | public | 用途: |
| [output_gc.py](output_gc.py) | public | Inspect and clean disposable local storage. |
| [output_gc_logs.py](output_gc_logs.py) | internal | Consolidate legacy operational logs and enforce bounded retention. |
| [output_gc_pruning.py](output_gc_pruning.py) | internal | Discover and prune stale temporary workspaces and partial cache files. |
| [output_gc_safety.py](output_gc_safety.py) | internal | Filesystem safety primitives shared by output garbage-collection flows. |
| [panel_build_config.py](panel_build_config.py) | internal | Validated runtime options for the panel builder. |
| [panel_build_enrichment.py](panel_build_enrichment.py) | internal | Bounded, resumable raw-field enrichment of the single published Panel. |
| [panel_build_moneyflow.py](panel_build_moneyflow.py) | internal | Raw daily vendor-field transport; no strategy features are computed here. |
| [panel_build_outputs.py](panel_build_outputs.py) | internal | Validation, manifest and sidecar output for Panel builds. |
| [panel_build_runtime.py](panel_build_runtime.py) | internal | Runtime orchestration for the distributable Panel builder. |
| [panel_build_sources.py](panel_build_sources.py) | internal | TuShare catalog and MySQL source readers for Panel builds. |
| [panel_build_stats.py](panel_build_stats.py) | internal | Stable contracts and aggregation state for Panel builds. |
| [panel_online_io.py](panel_online_io.py) | internal | Shared atomic I/O for the online Panel updater. |
| [paper_q2_study/__init__.py](paper_q2_study/__init__.py) | internal | Current-version paper experiments with separate pilot and formal evidence. |
| [paper_q2_study/analyze_formal.py](paper_q2_study/analyze_formal.py) | automation | Recompute frozen screening endpoints and explicitly offline budget replays. |
| [paper_q2_study/analyze_replication.py](paper_q2_study/analyze_replication.py) | automation | Lock, audit, and recompute the prospectively specified independent replication. |
| [paper_q2_study/benchmark_fixture.py](paper_q2_study/benchmark_fixture.py) | automation | Public synthetic inputs and an independent exact account oracle for E1. |
| [paper_q2_study/benchmark_worker.py](paper_q2_study/benchmark_worker.py) | worker | One process for a native-engine comparison on a common synthetic account task. |
| [paper_q2_study/build_manuscript_assets.py](paper_q2_study/build_manuscript_assets.py) | automation | Generate publication figures and numeric TeX directly from the new evidence. |
| [paper_q2_study/build_presubmission_assets.py](paper_q2_study/build_presubmission_assets.py) | automation | Render bounded reviewer diagnostics and numerical-coordinate decision grids. |
| [paper_q2_study/build_replication_assets.py](paper_q2_study/build_replication_assets.py) | automation | Generate integrated manuscript tables and figures from locked replication results. |
| [paper_q2_study/build_replication_bundle.py](paper_q2_study/build_replication_bundle.py) | automation | Package semantic audits and the new cohort for credential-free statistical recomputation. |
| [paper_q2_study/build_review_bundle.py](paper_q2_study/build_review_bundle.py) | automation | Prepare a review attachment with complete statistical inputs and frozen runtime source. |
| [paper_q2_study/build_revision_assets.py](paper_q2_study/build_revision_assets.py) | automation | Build the revised paper's figures and tables from retained numerical evidence. |
| [paper_q2_study/build_statistical_bundle.py](paper_q2_study/build_statistical_bundle.py) | automation | Build a data-minimized statistical artifact; sharing permission is not inferred. |
| [paper_q2_study/clarify_judgments.py](paper_q2_study/clarify_judgments.py) | automation | Pre-outcome sensitivity to an explicit engine-metric definition; original judgments remain primary. |
| [paper_q2_study/common.py](paper_q2_study/common.py) | internal | Small deterministic identity helpers for the current-version paper study. |
| [paper_q2_study/evaluate_candidate.py](paper_q2_study/evaluate_candidate.py) | worker | Evaluate one locked new candidate through the frozen production entry point. |
| [paper_q2_study/evaluate_formal.py](paper_q2_study/evaluate_formal.py) | worker | One formal outcome from frozen source, locked judgments and explicit study inputs. |
| [paper_q2_study/extend_formal_warmup.py](paper_q2_study/extend_formal_warmup.py) | automation | Record a pre-outcome warmup-only input amendment without replacing frozen evidence. |
| [paper_q2_study/finalize_formal_data.py](paper_q2_study/finalize_formal_data.py) | automation | Build an explicitly normalized-price sensitivity input without altering production data. |
| [paper_q2_study/formal_models.py](paper_q2_study/formal_models.py) | automation | Run frozen generation and blind scoring jobs without accessing outcomes. |
| [paper_q2_study/formal_protocol.py](paper_q2_study/formal_protocol.py) | automation | Freeze the new study before formal candidate generation and outcomes. |
| [paper_q2_study/freeze.py](paper_q2_study/freeze.py) | automation | Freeze current committed source and a small, non-outcome-selected pilot input. |
| [paper_q2_study/label_semantics.py](paper_q2_study/label_semantics.py) | internal | Reconstruct all position cycles without changing the frozen financial labels. |
| [paper_q2_study/persistent_model.py](paper_q2_study/persistent_model.py) | automation | Persistent Codex transport with a fresh tool-disabled thread for every measurement. |
| [paper_q2_study/prepare_formal_data.py](paper_q2_study/prepare_formal_data.py) | automation | Prepare a return-blind formal universe and optional adjustment-factor audit. |
| [paper_q2_study/prepare_pilot.py](paper_q2_study/prepare_pilot.py) | automation | Create a fixed pilot generation packet and lock packet-only judge inputs. |
| [paper_q2_study/presubmission_analysis.py](paper_q2_study/presubmission_analysis.py) | automation | Bounded post hoc selection and cost diagnostics; never collects new model/outcome data. |
| [paper_q2_study/render_manuscript.py](paper_q2_study/render_manuscript.py) | automation | Build the new manuscript and page renders without changing research evidence. |
| [paper_q2_study/replication_collect.py](paper_q2_study/replication_collect.py) | internal | Audit immutable replication records and retain failures in the full funnel. |
| [paper_q2_study/replication_model_calls.py](paper_q2_study/replication_model_calls.py) | internal | Retained whole-process costs and fixed retries for independent model calls. |
| [paper_q2_study/replication_model_worker.py](paper_q2_study/replication_model_worker.py) | worker | One fresh, tool-disabled model process for a bounded replication attempt. |
| [paper_q2_study/replication_outcome_worker.py](paper_q2_study/replication_outcome_worker.py) | worker | One independently replicated outcome; frozen runtime imports and exact task bindings. |
| [paper_q2_study/replication_preflight.py](paper_q2_study/replication_preflight.py) | automation | Synthetic semantic-packet smoke only; no new financial candidate/outcome. |
| [paper_q2_study/replication_protocol.py](paper_q2_study/replication_protocol.py) | automation | Freeze a fresh candidate cohort after explicit task-semantic preflights. |
| [paper_q2_study/replication_replay.py](paper_q2_study/replication_replay.py) | internal | Paired ready-pool schedules with costs attached to their original blocks. |
| [paper_q2_study/replication_run.py](paper_q2_study/replication_run.py) | automation | Execute the fixed independent cohort without outcome-driven replacement. |
| [paper_q2_study/replication_semantics.py](paper_q2_study/replication_semantics.py) | internal | Explicit simulator task supplied identically to new generators and judges. |
| [paper_q2_study/replication_statistics.py](paper_q2_study/replication_statistics.py) | internal | Prespecified paired screening estimates for the fresh replication cohort. |
| [paper_q2_study/resume_formal.py](paper_q2_study/resume_formal.py) | automation | Resume immutable outcome jobs when memory is available, logging deferred time. |
| [paper_q2_study/revise.py](paper_q2_study/revise.py) | automation | Create auditable post hoc revision results from unmodified frozen evidence. |
| [paper_q2_study/revision_account_checks.py](paper_q2_study/revision_account_checks.py) | automation | Human-checkable account examples executed against the frozen production core. |
| [paper_q2_study/revision_analysis.py](paper_q2_study/revision_analysis.py) | internal | Exploratory influence, cost and activity analyses of the frozen paper cohort. |
| [paper_q2_study/revision_backtrader_probe.py](paper_q2_study/revision_backtrader_probe.py) | automation | Separate process-order and garbage-collection diagnostics after timing repeats. |
| [paper_q2_study/revision_benchmark_worker.py](paper_q2_study/revision_benchmark_worker.py) | worker | Instrument the unchanged native benchmark adapter in a new exploratory series. |
| [paper_q2_study/revision_benchmarks.py](paper_q2_study/revision_benchmarks.py) | automation | Freeze and run five randomized process repetitions for the two timing anomalies. |
| [paper_q2_study/revision_replay.py](paper_q2_study/revision_replay.py) | internal | Post hoc paired finite-pool scheduling; no model or financial re-evaluation. |
| [paper_q2_study/run_benchmarks.py](paper_q2_study/run_benchmarks.py) | automation | Serial, interleaved native baselines; pilot parity precedes the frozen series. |
| [paper_q2_study/run_formal_outcomes.py](paper_q2_study/run_formal_outcomes.py) | automation | Audit the blinded cohort and run every frozen outcome with retained process costs. |
| [paper_q2_study/run_model.py](paper_q2_study/run_model.py) | automation | Run a bounded, tool-disabled Codex measurement; retain exact inputs and output. |
| [paper_q2_study/run_pilot_judges.py](paper_q2_study/run_pilot_judges.py) | automation | Run two independent packet-only pilot judges before any outcomes are opened. |
| [paper_q2_study/run_pilot_outcomes.py](paper_q2_study/run_pilot_outcomes.py) | automation | Serial pilot outcome runs with process-tree resource sampling and retained failures. |
| [paper_q2_study/semantic_audit.py](paper_q2_study/semantic_audit.py) | automation | Quantify label changes for every frozen primary outcome, including negatives. |
| [paper_q2_study/semantic_statistics.py](paper_q2_study/semantic_statistics.py) | automation | Post hoc uncertainty and relative-cost audits without editing the manuscript. |
| [perf_smoke.py](perf_smoke.py) | automation | 用途: |
| [performance_budget.py](performance_budget.py) | public | Compare structured performance reports against a small JSON budget. |
| [pit_data_quality_audit.py](pit_data_quality_audit.py) | internal | CLI owner for versioned bitemporal PIT dataset audits. |
| [profile_backtest.py](profile_backtest.py) | public | 用途: |
| [public_surface_metrics.py](public_surface_metrics.py) | internal | Build deterministic counts for the supported public surface. |
| [quality_gate_output.py](quality_gate_output.py) | internal | — |
| [quality_gate_plan.py](quality_gate_plan.py) | internal | Canonical required/additional command plans for the full quality gate. |
| [quality_gate_process.py](quality_gate_process.py) | internal | Live command output and elapsed-time feedback for validation entrypoints. |
| [quality_gate_runtime.py](quality_gate_runtime.py) | internal | — |
| [retired_panel_path_gate.py](retired_panel_path_gate.py) | automation | Static gate for retired per-stock panel compatibility paths. |
| [rewrite_acceptance.py](rewrite_acceptance.py) | public | Capture and compare paired reports for the destructive runtime rewrite. |
| [rewrite_acceptance_capture.py](rewrite_acceptance_capture.py) | internal | Capture fixed workload and owner reports for rewrite acceptance. |
| [rewrite_acceptance_capture_common.py](rewrite_acceptance_capture_common.py) | internal | Shared primitives for rewrite acceptance capture. |
| [rewrite_acceptance_capture_offline.py](rewrite_acceptance_capture_offline.py) | internal | Offline and deterministic owner capture for rewrite acceptance. |
| [rewrite_acceptance_capture_web_protocol.py](rewrite_acceptance_capture_web_protocol.py) | internal | Frozen Web protocol identity and staging helpers. |
| [rewrite_acceptance_capture_web_report.py](rewrite_acceptance_capture_web_report.py) | internal | Report aggregation for Web rewrite acceptance. |
| [rewrite_acceptance_capture_web_runner.py](rewrite_acceptance_capture_web_runner.py) | internal | Subprocess and resource measurement for Web rewrite acceptance. |
| [rewrite_acceptance_capture_web_worker.py](rewrite_acceptance_capture_web_worker.py) | internal | Isolated worker source used by Web rewrite acceptance. |
| [rewrite_acceptance_compare.py](rewrite_acceptance_compare.py) | internal | Fail-closed comparison for rewrite acceptance reports. |
| [rewrite_acceptance_compare_support.py](rewrite_acceptance_compare_support.py) | internal | Shared report parsing and performance comparison helpers. |
| [rewrite_acceptance_final_returns.py](rewrite_acceptance_final_returns.py) | internal | Explicit lightweight acceptance: final cumulative returns only, never speed. |
| [rewrite_acceptance_freeze.py](rewrite_acceptance_freeze.py) | internal | Freeze the independent pre-isolation oracle and full current Web workload. |
| [rewrite_acceptance_projection.py](rewrite_acceptance_projection.py) | internal | Stable financial result projection for rewrite acceptance reports. |
| [run_curated_regression.py](run_curated_regression.py) | automation | 用途: |
| [run_long_window_validation.py](run_long_window_validation.py) | public | — |
| [run_static_allocation_backtest.py](run_static_allocation_backtest.py) | public | Run a target-weight monthly ETF allocation backtest. |
| [smoke_full_public_repo.py](smoke_full_public_repo.py) | automation | Run the clean-checkout smoke required by the V1 full public edition. |
| [strategy_authoring/__init__.py](strategy_authoring/__init__.py) | internal | Utilities for authoring and vetting local strategy modules. |
| [strategy_authoring/names.py](strategy_authoring/names.py) | internal | — |
| [strategy_backtest_smoke.py](strategy_backtest_smoke.py) | automation | Local-price smoke backtest for project strategy libraries. |
| [strategy_static_check.py](strategy_static_check.py) | automation | CLI entry point for strategy static analysis. |
| [summary_table_schema.py](summary_table_schema.py) | internal | Schema discovery and SQL generation for the summary-table builder. |
| [summary_table_sources.py](summary_table_sources.py) | internal | Source table discovery and TuShare metadata for summary-table builds. |
| [summary_table_target.py](summary_table_target.py) | internal | Target-table existence and schema checks for summary-table builds. |
| [syntax_check.py](syntax_check.py) | automation | — |
| [test_run_metrics.py](test_run_metrics.py) | automation | Extract deterministic test-run and flakiness metrics from JUnit XML. |
| [update_data.py](update_data.py) | public | 新版更新脚本（TuShare） |
| [update_data_client.py](update_data_client.py) | internal | TuShare client runtime for the data update tool. |
| [update_data_gaps.py](update_data_gaps.py) | internal | Gap detection and incremental-range policy for the data update runner. |
| [update_data_runner.py](update_data_runner.py) | internal | Per-symbol orchestration and CLI for :mod:`tools.update_data`. |
| [update_data_runtime.py](update_data_runtime.py) | internal | Explicit dependency container for the data update runner. |
| [update_data_storage.py](update_data_storage.py) | internal | MySQL storage owner for the TuShare data update tool. |
| [update_panel_online.py](update_panel_online.py) | public | Update the local Panel without a MySQL dependency. |
| [validate_external_validation_report.py](validate_external_validation_report.py) | automation | — |
| [validate_full_gate_report.py](validate_full_gate_report.py) | automation | — |
| [validate_strategy.py](validate_strategy.py) | public | 用途: |
| [validate_strategy_spec.py](validate_strategy_spec.py) | public | CLI for the canonical strategy contract validator. |
| [verify_changed.py](verify_changed.py) | public | Plan and optionally run validation for the current change surface. |
| [verify_changed_commands.py](verify_changed_commands.py) | internal | Executable gate command mapping for ``verify_changed``. |
