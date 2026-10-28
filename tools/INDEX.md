# 工具索引

Status: active  
Last verified: 2026-10-27

本页覆盖工具目录中的 Python 文件，包含因子研究、性能、数据维护、研究证据和质量门禁工具。
当前文件数、可直接执行入口和内部模块数由 `python tools/audit_module_inventory.py` 自动统计；
需要保存统计时使用 `--json-out output/tools/module_inventory.json`，本页不维护数量副本。
详细参数、协议说明和常用命令见 [`tools/README.md`](README.md)；具体参数以脚本的 `--help`
为准。

## 使用约定

- 顶层入口通常使用 `python tools/<name>.py --help`。
- 标为“worker”或“内部”的模块由上层工具调用，不应作为日常命令。
- 发布和基线更新工具受固定协议约束，运行前先阅读对应文档。
- 常驻运行时的 `rewrite_acceptance.py` 必须使用覆盖当前 29 个 owner 的冻结 protocol、独立 baseline/candidate root 和新输出目录；
  `--quick` 的性能命令只验证测量链，不构成逐 owner 非回退证据。资源预检不足时保留 `DEFERRED_RESOURCE`。
- `--final-returns-only` 是用户明确选用的独立精简范围：29 个最终累计收益率须精确一致，报告可核验续跑；
  不进行性能验收，不替代完整金融/性能门槛。

## 快速查找

| 目标 | 首选入口 | 说明 |
| --- | --- | --- |
| 创建、检查、回测策略 | [`codex_strategy.py`](codex_strategy.py) | 策略生产主入口 |
| 创建、检查、评价候选因子 | [`codex_factor.py`](codex_factor.py) | 候选 Quant Runtime 作者入口；尚未接入生产回测 |
| 批量回测策略 | [`multi_strategy_backtest.py`](multi_strategy_backtest.py) | 独立子进程、checkpoint 和汇总 |
| 执行 ESWA V4 实验协议 | [`eswa_experiment_runner.py`](eswa_experiment_runner.py) | matched budget、DSL operator、trajectory 和汇总 |
| 审计 ESWA V4 protocol | [`eswa_protocol_audit.py`](eswa_protocol_audit.py) | formal/pilot 输入身份和 Go/No-Go gate |
| Freeze / OOS claim | [`eswa_freeze.py`](eswa_freeze.py) | 源码、protocol、数据和 universe 绑定的一次性 OOS |
| 提取 ESWA 结果 | [`eswa_result_extract.py`](eswa_result_extract.py) | 从 JSONL 证据生成 budget/paired statistics |
| 重建可分发数据包 | [`build_panel_parquet.py`](build_panel_parquet.py) | 构建 Parquet panel，并本地化股票列表和交易日历 |
| 更新 TuShare/MySQL 数据 | [`update_data.py`](update_data.py) | TuShare 数据更新 CLI |
| 审计数据质量 | [`data_quality_audit.py`](data_quality_audit.py) | local source、manifest、PIT 等检查 |
| 运行固定回归 | [`run_curated_regression.py`](run_curated_regression.py) | unit、integration、e2e、gate 分组 |
| 验证策略作者能力 | [`llm_authoring_gate.py`](llm_authoring_gate.py) | 模板、scaffold、CLI、动态 target-weight curve/assess 合同、curve-only Web reference 和 token-free 本地价格链门禁 |
| 运行 required/additional 交付门禁 | [`full_quality_gate.py`](full_quality_gate.py) | 显式 gate-set 综合编排 |
| 提取测试运行质量指标 | [`test_run_metrics.py`](test_run_metrics.py) | 从 JUnit XML 提取耗时、失败定位和多次运行 flaky case rate |
| 运行候选因子门禁 | [`factor_research_gate.py`](factor_research_gate.py) | 因子 runtime 专项测试、作者入口和 token-free benchmark |
| 按变更面规划验证 | [`verify_changed.py`](verify_changed.py) | 输出并可执行本地最小充分验证 |
| 比较 Web 回测结果 | [`compare_web_result_digest.py`](compare_web_result_digest.py) | 比较稳定金融结果 digest，排除运行身份和非结果展示元数据 |
| 检查性能回退 | [`perf_smoke.py`](perf_smoke.py) / [`hotpath_smoke.py`](hotpath_smoke.py) | 端到端与热路径基线 |
| 检查 mark-to-market 活动执行路径 | [`audit_mark_to_market_paths.py`](audit_mark_to_market_paths.py) | 检查旧窗口强平分支、`tradable_only` 回流和 TopN/净值结构 owner |
| 检查运行产物 | [`inspect_run_artifacts.py`](inspect_run_artifacts.py) | run metadata 和 generation |
| 生成模块依赖图 | [`generate_dependency_diagram.py`](generate_dependency_diagram.py) | 生成 package/module 级 JSON、Mermaid 和可选 DOT 依赖图 |
| 盘点/清理本地存储 | [`output_gc.py`](output_gc.py) | 查看共享路径、集中日志并清理共享临时目录；默认 dry-run |
| 归档研究证据 | [`archive_research_evidence.py`](archive_research_evidence.py) | 预览或归档论文证据和历史研究产物 |
| 导出公共候选 | [`export_full_repo.py`](export_full_repo.py) | 完整 V1 公共源码唯一导出入口 |

## 策略与回测

| 工具 | 类型 | 用途 |
| --- | --- | --- |
| [`agent_strategy_backtest.py`](agent_strategy_backtest.py) | worker | `codex_strategy` 使用的单策略隔离回测执行器；`--target-weight-curve` / `--target-weight-assess` 锁定动态执行合同 |
| [`build_validation_protocol.py`](build_validation_protocol.py) | 入口 | 生成 rolling / walk-forward 验证协议 |
| [`check_topn_slice.py`](check_topn_slice.py) | 入口 | 检查指定交易日的确定性 TopN 切片 |
| [`codex_campaign.py`](codex_campaign.py) | 入口 | 管理显式 sealed strategy campaign |
| [`codex_strategy.py`](codex_strategy.py) | 主入口 | fields、capabilities、scaffold、check、backtest、validate；`--target-weight-curve` 运行动态账户曲线，`--target-weight-assess` 运行实际账本评估合同 |
| [`multi_strategy_backtest.py`](multi_strategy_backtest.py) | 入口 | 顺序批量回测、超时隔离、checkpoint 和汇总 |
| [`eswa_experiment_runner.py`](eswa_experiment_runner.py) | 入口 | 执行冻结 ESWA protocol，写 budget curve 和 trajectory |
| [`eswa_protocol_audit.py`](eswa_protocol_audit.py) | 门禁 | 审计 ESWA protocol、输入 hash、PIT、objectives 和统计配置 |
| [`eswa_freeze.py`](eswa_freeze.py) | 入口 | Freeze 候选源码并单次 claim OOS |
| [`eswa_result_extract.py`](eswa_result_extract.py) | 入口 | 从实验产物提取论文统计摘要 |
| [`run_static_allocation_backtest.py`](run_static_allocation_backtest.py) | 入口 | 运行声明式固定权重 ETF 配置回测 |
| [`strategy_backtest_smoke.py`](strategy_backtest_smoke.py) | 门禁 | 用本地价格、股票列表和交易日历 fixture 验证完整回测链，包括受限 dynamic target-weight curve |
| [`strategy_static_check.py`](strategy_static_check.py) | 门禁 | 策略 AST、安全、独立性和合同静态检查 |
| [`validate_strategy.py`](validate_strategy.py) | 入口 | 按结构化协议执行诊断或 promotion 验真 |
| [`validate_strategy_spec.py`](validate_strategy_spec.py) | 门禁 | 校验声明式 `STRATEGY_META` 合同 |

## 候选因子运行时

| 工具 | 类型 | 用途 |
| --- | --- | --- |
| [`codex_factor.py`](codex_factor.py) | 候选入口 | fields、templates、scaffold/scaffold-template、check、compare、离线 evaluate/report 和结构化因子产物 |
| [`factor_research_gate.py`](factor_research_gate.py) | 门禁 | 候选因子合同、作者入口和 benchmark smoke |

`llm_authoring_gate` 复用 `factor_research_gate.FACTOR_TESTS`，因子模板 HTTP、脚手架与定义比较
只维护一份回归清单。`codex_factor` 与可选 Web host 使用共同的 `FactorAuthoring` 合同，
具体 authoring 实现仍在因子业务；Python host 的 `authoring=` 接线见根目录 README。

## 数据与行情

| 工具 | 类型 | 用途 |
| --- | --- | --- |
| [`build_panel_parquet.py`](build_panel_parquet.py) | 入口 | 维护端用 TuShare catalog + MySQL 行情构建 panel，并写两个本地 sidecar |
| [`build_summary_table.py`](build_summary_table.py) | 入口 | 将 MySQL 单股表聚合为全市场 summary table |
| [`data_quality_audit.py`](data_quality_audit.py) | 门禁 | 运行本地数据、manifest、PIT 等专项审计 |
| [`pit_data_quality_audit.py`](pit_data_quality_audit.py) | 门禁 | 审计 PIT 数据快照的键、日期和字段质量 |
| [`manage_panel_snapshots.py`](manage_panel_snapshots.py) | 运维 | 冻结、检查并原子切换 immutable panel snapshot |
| [`update_data.py`](update_data.py) | 入口 | TuShare 数据更新 CLI；存储与缺口策略由相邻 owner 提供 |

## 回归、质量与报告校验

| 工具 | 类型 | 用途 |
| --- | --- | --- |
| [`audit_ci_constraints.py`](audit_ci_constraints.py) | 门禁 | 检查 CI 依赖闭包是否全部精确固定 |
| [`audit_dependency_graph.py`](audit_dependency_graph.py) | 门禁 | 检查活动本地 Python import graph 是否存在依赖环 |
| [`audit_complexity.py`](audit_complexity.py) | 门禁 | 检查活动 Python 源码复杂度硬限并报告热点告警 |
| [`audit_frontend_bundle.py`](audit_frontend_bundle.py) | 门禁 | 检查生产 JavaScript chunk 体积 |
| [`audit_frontend_dependencies.py`](audit_frontend_dependencies.py) | 门禁 | 审计前端完整和生产依赖树 |
| [`audit_full_release.py`](audit_full_release.py) | 门禁 | 审计完整工作区 release candidate |
| [`audit_grouped_coverage.py`](audit_grouped_coverage.py) | 门禁 | 按 manifest 分组审计语句和分支覆盖率 |
| [`audit_maintainability.py`](audit_maintainability.py) | 门禁 | 检查活动 Python 文件体积债务 |
| [`audit_module_inventory.py`](audit_module_inventory.py) | 门禁 | 校验模块职责与路径，自动统计工作区和公共入口数量 |
| [`audit_web_strategy_drift.py`](audit_web_strategy_drift.py) | 门禁 | 统计 Web 策略与 canonical 源的 hash、逻辑相似度和漂移状态 |
| [`audit_python_dependencies.py`](audit_python_dependencies.py) | 门禁 | 审计 Python CI 依赖漏洞 |
| [`change_surface_metrics.py`](change_surface_metrics.py) | automation | 聚合 verify_changed 计划的跨变更改动面指标 |
| [`full_quality_gate.py`](full_quality_gate.py) | 主门禁 | 分别编排 required 产品检查和 additional 支撑证据 |
| [`quality_gate_process.py`](quality_gate_process.py) | 内部 | 双流输出转发、耗时心跳及质量门禁子进程回收 |
| [`generate_dependency_diagram.py`](generate_dependency_diagram.py) | automation | 从 AST/import graph 生成 JSON、Mermaid 和可选 DOT 依赖图；不替代业务调用图 |
| [`test_run_metrics.py`](test_run_metrics.py) | 门禁 | 从 JUnit XML 提取测试耗时、失败定位、慢测试和多次运行波动率 |
| [`git_path_guard.py`](git_path_guard.py) | 门禁 | 校验 staged 路径的项目轨道隔离规则 |
| [`llm_authoring_gate.py`](llm_authoring_gate.py) | 门禁 | 固定 Codex 策略生产能力回归 |
| [`retired_panel_path_gate.py`](retired_panel_path_gate.py) | 门禁 | 拒绝已退役的逐股 panel 兼容路径回流 |
| [`run_curated_regression.py`](run_curated_regression.py) | 主入口 | 按固定分组运行回归测试 |
| [`syntax_check.py`](syntax_check.py) | 门禁 | 不生成 `.pyc` 的 Python 语法检查 |
| [`validate_external_validation_report.py`](validate_external_validation_report.py) | 门禁 | 校验未来外部数据证据报告 |
| [`validate_full_gate_report.py`](validate_full_gate_report.py) | 门禁 | 校验 full-gate 报告完整性及 Git 身份绑定 |
| [`verify_changed.py`](verify_changed.py) | 主入口 | 根据 change-impact manifest 路由本地验证 |

## 性能与基准

| 工具 | 类型 | 用途 |
| --- | --- | --- |
| [`benchmark_codex_strategy.py`](benchmark_codex_strategy.py) | 基准 | 比较单策略股票特征分区并行与顺序执行 |
| [`benchmark_parallel.py`](benchmark_parallel.py) | 基准 | 测量不同 `kernel_threads` 的 Panel 分区并行耗时 |
| [`benchmark_quant_runtime.py`](benchmark_quant_runtime.py) | 候选入口 | synthetic factor workload；只报告 candidate，不更新 canonical baseline |
| [`hotpath_smoke.py`](hotpath_smoke.py) | 门禁 | 价格切片、缓存和 Parquet L2 热路径基线 |
| [`perf_smoke.py`](perf_smoke.py) | 门禁 | token-free 本地价格回测耗时和进程树峰值内存基线 |
| [`performance_budget.py`](performance_budget.py) | 门禁 | 对结构化 profile 应用耗时和阶段预算 |
| [`profile_backtest.py`](profile_backtest.py) | 入口 | 运行结构化回测 profile 并输出 JSON |
| [`rewrite_acceptance.py`](rewrite_acceptance.py) | 验收 | 比较重构前后 exact financial digest 与配对 wall/RSS；支持冻结 Web29 protocol、financial-only 和独立 final-returns-only 精简范围 |
| [`build_web27_protocol.py`](build_web27_protocol.py) | 验收 | 冻结 27 个信号型 Web owner 的可重放身份、输入 hash、窗口和输出政策；动态 target-weight reference 由专项 curve 合同验证 |
| [`build_web27_protocol_support.py`](build_web27_protocol_support.py) | 内部 | 构建 Web27 protocol 的 owner 发现、输入身份和规范化辅助逻辑 |
| [`run_long_window_validation.py`](run_long_window_validation.py) | 入口 | 包装真实数据长窗口 profile 与预算检查 |

## 产物与实验记录

| 工具 | 类型 | 用途 |
| --- | --- | --- |
| [`compare_experiments.py`](compare_experiments.py) | 入口 | 比较两个标准化 experiment registry 记录 |
| [`inspect_run_artifacts.py`](inspect_run_artifacts.py) | 入口 | 检查 run protocol 产物和 generation |
| [`list_experiments.py`](list_experiments.py) | 入口 | 列出标准化 experiment registry 记录 |
| [`manage_artifact_generations.py`](manage_artifact_generations.py) | 运维 | 列出、检查、原子切换并保护性清理 immutable generation |
| [`output_gc.py`](output_gc.py) | 运维 | 查看共享路径、集中日志并清理过期临时/partial 文件 |
| [`archive_research_evidence.py`](archive_research_evidence.py) | 运维 | 安全预览或归档论文证据与历史研究产物 |

## ESWA 实验内部模块

这些模块只由 ESWA 顶层入口调用，不是 V1 回测运行时入口。

| 模块 | 所属入口 |
| --- | --- |
| [`eswa_experiments/__init__.py`](eswa_experiments/__init__.py) | ESWA 实验公共聚合入口 |
| [`eswa_experiments/analysis.py`](eswa_experiments/analysis.py) | `eswa_result_extract.py` 的结果提取 |
| [`eswa_experiments/audit.py`](eswa_experiments/audit.py) | `eswa_protocol_audit.py` 的 Go/No-Go 检查 |
| [`eswa_experiments/dsl.py`](eswa_experiments/dsl.py) | 策略 DSL 校验、采样和编译 |
| [`eswa_experiments/freeze.py`](eswa_experiments/freeze.py) | `eswa_freeze.py` 的候选冻结和 OOS claim |
| [`eswa_experiments/objectives.py`](eswa_experiments/objectives.py) | 目标函数和执行指标 |
| [`eswa_experiments/operators.py`](eswa_experiments/operators.py) | one-shot、iterative 和随机 operator |
| [`eswa_experiments/protocol.py`](eswa_experiments/protocol.py) | protocol 原始读取、hash 和文件身份 |
| [`eswa_experiments/protocol_common.py`](eswa_experiments/protocol_common.py) | ESWA 共享常量和基础校验原语 |
| [`eswa_experiments/protocol_validation.py`](eswa_experiments/protocol_validation.py) | 分段 protocol schema 校验和规范化 |
| [`eswa_experiments/runner_execution.py`](eswa_experiments/runner_execution.py) | 候选评估和 matched-budget 执行循环 |
| [`eswa_experiments/runner.py`](eswa_experiments/runner.py) | matched-budget 执行循环 |
| [`eswa_experiments/runner_support.py`](eswa_experiments/runner_support.py) | 输入身份、指标和 trajectory 辅助逻辑 |
| [`eswa_experiments/statistics.py`](eswa_experiments/statistics.py) | 配对检验、bootstrap 和多重比较校正 |
| [`eswa_experiments/trajectory.py`](eswa_experiments/trajectory.py) | append-only trajectory 事件写入 |

## 公共源码交付

| 工具 | 类型 | 用途 |
| --- | --- | --- |
| [`audit_full_public_surface.py`](audit_full_public_surface.py) | 门禁 | 审计公共候选的路径、凭据、产物和策略边界 |
| [`export_full_repo.py`](export_full_repo.py) | 主入口 | 从 Git tracked 文件导出完整 V1 公共候选 |
| [`git_environment.py`](git_environment.py) | 内部 | 为显式仓库根隔离继承的 Git 环境变量 |
| [`smoke_full_public_repo.py`](smoke_full_public_repo.py) | 门禁 | 在导出候选内部 token-free 验证本地价格、Web 和前端链 |

## 顶层内部模块

这些文件没有独立 `__main__`，由相邻入口导入。

| 模块 | 所属入口 |
| --- | --- |
| [`coverage_grouping.py`](coverage_grouping.py) | grouped coverage 清单和聚合实现 |
| [`rewrite_acceptance_capture.py`](rewrite_acceptance_capture.py) | 重构验收固定 workload、Web27 独立 root/进程树采样与 owner digest 采集 |
| [`rewrite_acceptance_freeze.py`](rewrite_acceptance_freeze.py) | 核验修复前独立源码并冻结 29-owner 基线、候选及完整输入 |
| [`rewrite_acceptance_final_returns.py`](rewrite_acceptance_final_returns.py) | 显式精简验收：核验既有回测或补跑缺项，逐个精确比较 29 个策略的最终累计收益率，不评估性能 |
| [`rewrite_acceptance_capture_common.py`](rewrite_acceptance_capture_common.py) | 重构验收公共采样规格、状态和结果合同 |
| [`rewrite_acceptance_capture_offline.py`](rewrite_acceptance_capture_offline.py) | 重构验收离线 fixture 捕获与 financial-only 样本 |
| [`rewrite_acceptance_capture_web_protocol.py`](rewrite_acceptance_capture_web_protocol.py) | 重构验收 Web27 protocol 读取和 owner 选择 |
| [`rewrite_acceptance_capture_web_report.py`](rewrite_acceptance_capture_web_report.py) | 重构验收 Web27 报告聚合与稳定字段投影 |
| [`rewrite_acceptance_capture_web_runner.py`](rewrite_acceptance_capture_web_runner.py) | 重构验收 Web worker 启动与协议运行编排 |
| [`rewrite_acceptance_capture_web_worker.py`](rewrite_acceptance_capture_web_worker.py) | 重构验收单 owner Web worker 执行与资源采样 |
| [`rewrite_acceptance_compare.py`](rewrite_acceptance_compare.py) | 重构验收 identity、owner/case digest、首个日期/股票/字段差异和 wall/RSS 比较 |
| [`rewrite_acceptance_compare_support.py`](rewrite_acceptance_compare_support.py) | 重构验收比较器的报告解析、digest 差异和性能样本辅助逻辑 |
| [`rewrite_acceptance_projection.py`](rewrite_acceptance_projection.py) | RunResult 金融字段稳定投影与 digest 计算 |
| [`data_quality_targets.py`](data_quality_targets.py) | 离线数据质量目标和字段范围 |
| [`hotpath_protocol.py`](hotpath_protocol.py) | `hotpath_smoke.py` 报告验证原语 |
| [`maintainability_scope.py`](maintainability_scope.py) | 维护性审计统一源码范围 |
| [`output_gc_logs.py`](output_gc_logs.py) | `output_gc.py logs` 的日志集中、保留期与安全执行实现 |
| [`output_gc_pruning.py`](output_gc_pruning.py) | `output_gc.py prune` 的过期项盘点与清理实现 |
| [`output_gc_safety.py`](output_gc_safety.py) | `output_gc.py` 的路径边界、链接与目录大小安全原语 |
| [`panel_build_config.py`](panel_build_config.py) | Parquet panel 构建的 TuShare timeout 与 worker 配置 |
| [`panel_build_outputs.py`](panel_build_outputs.py) | panel 构建输出 manifest 和 sidecar |
| [`panel_build_runtime.py`](panel_build_runtime.py) | panel 构建运行时编排 |
| [`panel_build_sources.py`](panel_build_sources.py) | panel 构建数据源和分区读取 |
| [`panel_build_stats.py`](panel_build_stats.py) | panel 构建统计与质量摘要 |
| [`panel_online_io.py`](panel_online_io.py) | online panel 更新的 I/O 支持 |
| [`public_surface_metrics.py`](public_surface_metrics.py) | 静态统计公共 CLI、Web route 声明、facade 和 compatibility surface |
| [`quality_gate_plan.py`](quality_gate_plan.py) | full-gate required/additional/all 步骤清单与选择规则 |
| [`quality_gate_output.py`](quality_gate_output.py) | full-gate portable 输出实现 |
| [`quality_gate_runtime.py`](quality_gate_runtime.py) | full-gate 运行时与步骤执行实现 |
| [`summary_table_schema.py`](summary_table_schema.py) | summary table schema 与字段规范 |
| [`summary_table_sources.py`](summary_table_sources.py) | summary table 数据源适配 |
| [`summary_table_target.py`](summary_table_target.py) | summary table 目标表写入支持 |
| [`update_data_client.py`](update_data_client.py) | 数据更新的 TuShare token pool、重试和区间拆分 owner |
| [`update_data_gaps.py`](update_data_gaps.py) | 数据更新的缺口扫描、增量起点和回补确认 owner |
| [`update_data_runner.py`](update_data_runner.py) | 数据更新的逐标的编排和 CLI 实现（不含存储与缺口 owner） |
| [`update_data_runtime.py`](update_data_runtime.py) | 数据更新 runner 的 typed dependency/runtime container |
| [`update_data_storage.py`](update_data_storage.py) | 数据更新的 MySQL schema、upsert、连接池和 preflight owner |
| [`update_panel_online.py`](update_panel_online.py) | online panel 更新支持 |
| [`verify_changed_commands.py`](verify_changed_commands.py) | `verify_changed.py` 的 gate 命令路由 |
## 策略作者内部模块

| 模块 | 用途 |
| --- | --- |
| [`__init__.py`](strategy_authoring/__init__.py) | strategy authoring 工具包导出 |
| [`names.py`](strategy_authoring/names.py) | 策略模块名和路径规范化 |

## 非 Python 支持文件

- [`benchmarks/v1_panel_native/`](benchmarks/v1_panel_native/)：历史 panel-native 基准 spec 和冻结 universe，当前无对应 runner。
- [`perf_baseline.json`](perf_baseline.json)：端到端性能基线。
- [`hotpath_baseline.json`](hotpath_baseline.json)：热路径性能基线。
- [`cleanup_immediate.ps1`](cleanup_immediate.ps1)：需要明确执行开关的立即清理脚本。
- 历史论文协议、manifest 和重放环境不再随当前 `tools/` 源码发布；已生成的报告保留在 `output/`
  或对应的外部归档中。

## 维护规则

新增、删除或重命名 `tools/**/*.py` 时必须同步本页。`tests/test_tools_index.py` 会检查每个 Python
文件都有对应链接，并拒绝指向不存在脚本的索引项。

## 测量与外围职责

`benchmark_parallel.py` 与 `benchmark_codex_strategy.py` 保留原命令和结果 JSON 字段，
共用 CLI 子进程测量及重复采样实现。附加 `samples` 记录新进程耗时和日志中观测到的
`effective_workers`；缺失观测记为 `not_reported`，不得用请求线程数推断并行效率。
这两个命令使用操作者配置的真实输入，独立于 canonical `perf_baseline.json` / `hotpath_baseline.json`。

因子工具保留；ESWA 与归档工具仅用于显式研究证据任务；export/audit/smoke 发布工具保留唯一
完整源码交付链。`benchmarks/v1_panel_native/` 的历史 spec 作为冻结输入证据保留，没有恢复 runner。
生成报告、临时重构脚本和浏览器截图属于 `output/`，不属于产品运行或发布源码。
