# Tools

`tools/` 保留主项目 V1 回测、性能、数据和策略校验脚本，并包含尚未接入生产组合根的候选因子运行时作者入口。

日常先按任务选入口；完整清单见 [工具索引](INDEX.md)，参数与协议见下文。

| 任务 | 入口 |
| --- | --- |
| 生产、检查、回测或验证策略 | `python tools/codex_strategy.py --help` |
| 更新统一行情 | `python tools/update_panel_online.py --help` |
| 检查当前代码改动 | `python tools/verify_changed.py` |
| 执行完整质量检查 | `python tools/full_quality_gate.py --help` |
| 查看或对比实验记录 | `python tools/experiments.py list` / `compare <基线> <候选>` |
| 查看与清理输出空间 | `python tools/output_gc.py --help` |

`tools/` 根层保留命令入口；`_support/` 集中内部实现，不直接执行。
`strategy_authoring/` 是作者工具实现；`paper_q2_study/` 与 `eswa_experiments/` 为独立研究工作线。
它们仍由原入口调用，源码、协议和验证边界保持原有要求。

工具入口类别、作者验证归属和维护性豁免只登记在 `config/module_inventory.json`。
新增或修改工具后运行 `python tools/audit_module_inventory.py --write-index` 更新自动索引；
索引用途来自模块 docstring，无需再次维护手工文件表。改动规则的通用范围仍由 `config/change-impact.json` 维护。

日常开发先运行：

```powershell
python tools/verify_changed.py
python tools/verify_changed.py --execute
```

路径规则和验证矩阵由 `config/change-impact.json` 管理；完整质量门禁由 CI 和发布流程负责。

实验记录统一使用以下入口，原列表/对比脚本已合并：

```powershell
python tools/experiments.py list --limit 20
python tools/experiments.py compare <基线run_id> <候选run_id> --memory-root output/agent_memory
```

固定策略的专用基准包装脚本已移除；通用入口支持同一底层测量：

```powershell
python tools/benchmark_parallel.py --strategy-module <策略模块> --threads 1 24 --timeout 600 --json-out output/tools/parallel.json
```

通用基准保持每配置三次采样、实际 worker 观测和资源保护；不是 canonical 性能验收。


## 统一行情原始资金流补列

生产策略和 Web 统一读取配置中的 `panel.path`，指标、公式与信号仍由各策略模块独立计算。
已发布行情可原位补入 TuShare `moneyflow` 的原始 `net_mf_amount`（万元），无需 MySQL：

```powershell
python tools/update_panel_online.py --mode enrich-moneyflow --start-date 20230101 --end-date 20261028 --dry-run
python tools/update_panel_online.py --mode enrich-moneyflow --start-date 20230101 --end-date 20261028 --progress-every 25 --verify --json-out output/tools/moneyflow_enrichment.json
```

起止日必须明确，截止日不得晚于当前已发布价格数据；此模式仅接受全局行情路径。
请求按交易日顺序执行，内部 SQLite 保存已完成日期，中断后用同一命令续跑。
下载完成前不改变已发布文件；写出使用有界批次，对所有原列逐值验证类型、键、行序和数值，
再发布新文件与 schema-v3 manifest。manifest 发布失败时恢复原文件；恢复失败则保留原文件备份并报错。
股票列表和交易日历 sidecar 保持原身份。内部 checkpoint 与暂存文件不作为回测输入。

未覆盖日期或供应商缺失记录保留空值，不能当作零流入；策略需要自行声明该原始字段并在模块内处理有效样本。
schema-v3 source config 记录字段的 `tushare.moneyflow` 来源。已有资金流列时，日常 `--mode auto`
增量更新继续调用同一原始接口；在线全量构建可在 `--columns` 中显式包含 `net_mf_amount`。
该补列流程不生成任何跨策略特征或计算结果，也不提供 PIT/sealed validation 结论。

## 原始流通股本

同一补列入口支持 TuShare `daily_basic` 的 `float_share`，单位为万股：

```powershell
python tools/update_panel_online.py --mode enrich-float-share --start-date 20230101 --end-date 20261028 --progress-every 25 --verify --json-out output/tools/float_share_enrichment.json
```

它向同一个全局文件加入原始股数，逐值验证所有已有列（包括资金流），保留原股票池 sidecar。
接口不计算市值或交易指标。策略自行按可用时点选择已知股本，并在模块内计算所需规模、排名和信号。
没有日内发布时间证据的原始报告不得未经滞后便用于当日收盘卖出；详细规则见
`strategies/authoring/recipes/data_fields.md`。补列不扩大策略的配置股票池。
checkpoint 按原始字段和协议版本隔离，不复用不同字段的数据。

若假设需要公司总规模，使用 `--mode enrich-total-share` 补入原始总股本 `total_share`（万股），
而不是把流通股本当作总股本。相同的日期、唯一路径、断点与全部已有列逐值验证规则继续生效；
后续日常增量和显式全量构建也支持该原始字段。它不在供应层计算共享市值或策略结果。

自动生成模块依赖图：

```powershell
python tools/generate_dependency_diagram.py
python tools/generate_dependency_diagram.py --check
python tools/generate_dependency_diagram.py --granularity module --mmd-out output/tools/dependency_graph_modules.mmd
python tools/generate_dependency_diagram.py --dot-out output/tools/dependency_graph.dot
```

默认生成 package 级 Mermaid 图 `docs/architecture/generated_dependency_graph.mmd` 和结构化
JSON `output/tools/dependency_graph.json`。`--check` 校验受版本控制的 Mermaid 图是否与当前本地
import graph 一致；`--granularity module` 用于需要展开到单个模块的分析。生成器只反映静态 import
依赖，业务函数调用关系仍以 `docs/architecture/DIAGRAMS.md` 为准。

大多数脚本支持：

```powershell
python tools/<script>.py --help
```

候选因子运行时使用独立入口，不改变现有策略作者合同：

```powershell
python tools/codex_factor.py fields --configured
python tools/codex_factor.py templates
python tools/codex_factor.py scaffold-template momentum_template <name> --periods 10 --horizons 1,5,10
python tools/codex_factor.py scaffold --name <name>
python tools/codex_factor.py check --module factor_library.generated.<name> --config <name>.config.ini
python tools/codex_factor.py evaluate --module factor_library.generated.<name> --config <name>.config.ini --panel <panel.csv-or-parquet> --calendar <trade_calendar.csv-or-parquet> --output <output-dir>
python tools/codex_factor.py compare factor_library.generated.<name_a> factor_library.generated.<name_b>
python tools/codex_factor.py report <result-dir> [<result-dir> ...] --output <report.json>
python tools/factor_research_gate.py
python tools/benchmark_quant_runtime.py paired --repeat 1 --stocks 50 --dates 100
```

`config.ini` 是因子 RunContract 的权威输入；命令行不能静默覆盖日期、股票池、horizon 或资格阈值，源码
FactorDefinition 重复声明不一致时返回 `Invalid`。`scaffold-template` 同时生成源码和配套配置；`report`
按可比较合同分组结果。评价产物包括分层、暴露和 horizon 衰减诊断，但不会自动进入成交引擎或 Web
策略库，也不能当作扣成本的可执行净值。

论文 workflow comparison 保留 `workflow_comparison.py` 作为 session/CLI/report 编排入口；任务与目标
分类、候选评估记录、arm/paired 汇总分别由同目录的 `workflow_comparison_contracts.py`、
`workflow_comparison_candidate.py` 和 `workflow_comparison_reports.py` 拥有。四者共享冻结协议和
schema，不复制实验结果或引入隐式 fallback。

- `tools/test_run_metrics.py`：读取一个或多个 JUnit XML，输出测试总耗时、通过/失败/错误/跳过计数、
  最慢测试和失败定位；只有至少两份报告时才计算 flaky case rate，单份报告明确标记为
  `insufficient_replicates`。
- `tools/rewrite_acceptance.py`：比较带有相同 workload/identity/owner 集合的重构报告，要求 financial
  digest exact，并以配对 wall/RSS 中位数不超过 baseline 为硬线；样本不完整时返回 `INCONCLUSIVE`。

## 本地验证入口

```powershell
python tools/verify_changed.py
python tools/verify_changed.py --execute
```

`--execute` 对性能敏感路径使用 `perf_smoke.py --quick` 和 `hotpath_smoke.py --quick`；它们只验证
本地测量链可完成，不比较或更新 canonical baseline。CI/release 的正式协议仍使用不带 `--quick` 的命令。

## 存储维护

```powershell
# 立即释放空间（删除历史工作树和 prunable worktrees）
.\tools\cleanup_immediate.ps1         # 预览
.\tools\cleanup_immediate.ps1 -Execute # 实际执行，释放约 5.4 GB

# 定期清理（7天+ 临时文件和 30天+ 日志）
.\cleanup_cache.ps1                    # 预览
.\cleanup_cache.ps1 -DryRun:$false     # 实际执行

# 归档研究证据
python tools/archive_research_evidence.py --keep-recent 5
python tools/archive_research_evidence.py --archive-to E:\研究归档 --apply

# 查看当前存储路径
python tools/output_gc.py paths
```

详细治理策略见 `docs/STORAGE_GOVERNANCE.md`。

## 回归

- `tools/audit_full_release.py`：完整工作区开源候选的安全、路径、体积和默认入口审计。
- `tools/audit_ci_constraints.py`：验证 CI 安装闭包中的直接和传递依赖均有精确版本约束。
- `tools/audit_python_dependencies.py`：用 `pip-audit` 审计精确 CI 依赖闭包，并按零漏洞策略 fail closed。
- `tools/audit_frontend_bundle.py`：读取 Vite manifest，拒绝超过 500 KB 或缺失的生产 JavaScript chunk。
- `tools/audit_frontend_dependencies.py`：对完整及生产前端依赖树执行结构化 `npm audit`，并按机器可读策略拒绝新增漏洞。
- `tools/full_quality_gate.py`：显式编排 `required`（产品正确性/coverage/type/Web 发布）和 `additional`
  （canonical perf/hotpath/外部证据）集合，并输出 Git 绑定的 portable schema-v2 报告；报告同时绑定
  `gate_set`，不存在 skip-perf/hotpath 组合。Python 由可执行文件 SHA256/大小绑定，临时路径使用
  `gate-tmp://`。启用 TopN 后父进程独立复算输入 SHA256 并写入 `repo://` 引用。
- `tools/validate_full_gate_report.py`：校验 full-gate 报告的 profile、gate set、full Git SHA、起止 clean
  identity，以及 canonical step 顺序、命令语义、cwd 和严格整数返回码；拒绝 dirty、失败、不完整、集合
  混用、宿主绝对路径及 `latest.json`。`--require-topn-slice` 还要求目标日期/TopN、`repo://` 输入引用、
  输入 SHA256、行数和 preview。
- `tools/audit_complexity.py`：活动源码圈复杂度门禁；30 为硬红线，15 以上热点总量增长只告警，改善不因预算过期失败。
- `tools/audit_dependency_graph.py`：解析活动本地 Python import graph，要求项目依赖环为零。
- `tools/change_surface_metrics.py`：由 `verify_changed.py` 使用单次变更面指标，也可从多份结构化计划
  聚合跨变更平均模块数、测试文件数、owner 数和首末变化量。
- `tools/_support/public_surface_metrics.py`：由 `audit_module_inventory.py` 使用，静态统计公共工具 CLI 和 Web route
  声明，并校验 inventory 登记的 facade/compatibility 路径。
- `tools/audit_web_strategy_drift.py`：required gate 使用 `--current-catalog` 校验当前配置拥有的目录，新增、剔除和独立参考漂移写入诊断；缺源码、非法模块或引擎仍失败。`--check-baseline` 保留显式冻结比较，基线位于 `config/web_strategy_drift_baseline.json`，处置位于 `config/web_strategy_drift_dispositions.json`。两个模式不混用、不自动更新基线。
- `tools/syntax_check.py`：不写 `.pyc` 的 Python 语法检查。默认与模块清单、依赖检查、维护性检查及工具索引共用 Git 已跟踪和未忽略的源码集合；显式传入文件或目录时仍检查指定范围。
- `tools/run_curated_regression.py`：固定分组回归。
- `tools/llm_authoring_gate.py`：固定检查模板/scaffold、capability、六个 Codex 策略命令、动态
  `target_weight` curve/assess CLI 合同、curve-only Web reference 和 compile 计划解释入口、候选因子 runtime 专项测试、
  结构化 backtest 工具产物和 offline 引擎链，防止未来版本降低作者生产能力。
- `tools/factor_research_gate.py`：固定检查候选 factor runtime 的合同、作者入口和 token-free benchmark；
  不接生产组合根，也不更新性能基线。
- S8 Web 信号策略迁移已完成，27 个信号 owner 的 typed runtime 和 financial digest 均通过等价审计；动态
  target-weight engine 的 CLI/programmatic route 支持 curve 与 actual-ledger assess，Web reference 本身仍只走
  curve/ledger 合同，不混入该历史 TopN 对比。迁移证据工具已退役，当前 owner 合同由 Web panel/runtime
  与动态专项回归测试维护。

```powershell
python tools/audit_full_release.py
python tools/audit_ci_constraints.py
python tools/audit_python_dependencies.py --json-out output/tools/python_dependency_audit.json
python tools/audit_frontend_dependencies.py --json-out output/tools/frontend_dependency_audit.json
python tools/full_quality_gate.py --profile quick --gate-set required
python tools/test_run_metrics.py --junitxml <junit.xml> --json-out output/tools/test_run_metrics.json
python tools/change_surface_metrics.py --plan <plan-a.json> <plan-b.json> --json-out output/tools/change_surface_trend.json
$fullGateSha = git rev-parse HEAD
python tools/full_quality_gate.py --profile ci --gate-set required --include-web-build --json-out "output/tools/full_quality_gate/local-ci-$fullGateSha.json"
python tools/validate_full_gate_report.py "output/tools/full_quality_gate/local-ci-$fullGateSha.json" --expected-profile ci --expected-gate-set required --expected-commit $fullGateSha --require-web-build
python tools/full_quality_gate.py --profile ci --gate-set additional
python tools/run_curated_regression.py --group unit
python tools/run_curated_regression.py --group integration
python tools/run_curated_regression.py --group e2e
python tools/run_curated_regression.py --group llm_authoring
python tools/run_curated_regression.py --group gate --dry-run
python tools/llm_authoring_gate.py
```

固定 TopN 只在本地数据可用时加入 final evidence；执行和校验开关必须配对：

```powershell
$fullGateSha = git rev-parse HEAD
python tools/full_quality_gate.py --profile ci --gate-set all --include-web-build --include-topn-slice --json-out "output/tools/full_quality_gate/local-ci-topn-$fullGateSha.json"
python tools/validate_full_gate_report.py "output/tools/full_quality_gate/local-ci-topn-$fullGateSha.json" --expected-profile ci --expected-gate-set all --expected-commit $fullGateSha --require-web-build --require-topn-slice
```

## 本地存储与清理

- `tools/output_gc.py paths`：解析仓库外默认 cache/temp 根、pytest 根和共享工作区；可用
  `JSHS_CACHE_ROOT`、`JSHS_TMP_ROOT` 覆盖。Windows 默认分别位于 `%LOCALAPPDATA%\jshs` 和
  `%TEMP%\jshs`，Unix 按 XDG cache、`$TMPDIR` 和系统临时目录规则解析。
- `tools/output_gc.py prune`：盘点过期临时工作区、显式源码包白名单内嵌套的 pytest/build/cache 目录和
  `.incomplete/.partial/.tmp` 缓存文件；`web/data` 证据与链接不递归触碰，`perf_smoke` 的逐次 scratch
  位于外部临时根的 `perf-smoke` 命名空间。
- `tools/manage_panel_snapshots.py`：对日常 flat panel 的 schema-v3 manifest 做显式完整内容校验，发布到
  `versions/<dataset_id>`，并原子切换 `current.json`；普通回测不会借此重复计算全 panel SHA-256。
  `freeze`、`inspect`、`activate` 分别负责发布、检查和切换；失败不会把 staging 半成品暴露为 current。
- `tools/output_gc.py logs`：集中旧 Web/后台进程日志，并按保留期清理 `output/logs`；
  `<run-output>/run_meta/`（默认 `output/pipeline/run_meta/`）内的 run 日志和 run event 不处理。

```powershell
python tools/output_gc.py paths
python tools/output_gc.py prune --older-than-hours 168
python tools/manage_panel_snapshots.py freeze --panel data/panel_cache/stock_daily.parquet --snapshot-root data/panel_snapshots
python tools/manage_panel_snapshots.py inspect --snapshot-root data/panel_snapshots
python tools/manage_panel_snapshots.py inspect --snapshot-root data/panel_snapshots --verify-content
python tools/output_gc.py logs --retention-days 30
```

`prune` 默认 dry-run；检查 JSON 后才显式追加 `--apply`。`PIN`、`ACTIVE`、新近路径、
链接和冲突目标会被保护。`output/` 保留明确命名的运行/审计证据；可重建依赖和可丢弃
worktree/scratch 默认进入仓库外的 cache/temp 根，非 run 运维日志进入 `output/logs`。三个根分别可用
`JSHS_CACHE_ROOT`、`JSHS_TMP_ROOT`、`JSHS_LOG_ROOT` 覆盖。

## Artifact generation 运维

- `tools/inspect_run_artifacts.py`：既可检查旧 run metadata/protocol 文件，也可通过 generation reader 校验当前或指定 generation。
- `tools/manage_artifact_generations.py`：确定性列出 READY generation、检查完整性、原子切换
  `current.json`，并按保护规则清理旧 generation。

```powershell
python tools/inspect_run_artifacts.py --generation-root output current
python tools/inspect_run_artifacts.py --generation-root output <generation-id>
python tools/manage_artifact_generations.py --output-root output list
python tools/manage_artifact_generations.py --output-root output inspect current
python tools/manage_artifact_generations.py --output-root output activate <generation-id>
python tools/manage_artifact_generations.py --output-root output prune --keep-last 3
python web/tools/manage_cache_generations.py prune --keep-last 3
```

direct run 的 inspector scope 为 `run_result_only`，完整 application session 为 `session_complete`。
`ArtifactPolicy.NONE` 不物化或发布 result generation；`ArtifactPolicy.FULL` 在组合执行后投影并发布。
`run_log`/`run_events` 是 `external_append_only`，不受
immutable hash 清单管理。`activate` 不切换 engine runtime，也不能作为真实 release rollback drill
的替代证据。prune 默认 dry-run；current、`PIN`/`--pin`、最近 N 代、未过期或 `ACTIVE` staging 以及
不可解析的 current/READY 状态均受保护，确认计划后才使用 `--apply`。

## 完整公共源码发布

- `tools/export_full_repo.py`：只从已跟踪、明确允许的文件生成完整 V1 公共源码候选。
- `tools/audit_full_public_surface.py`：检查候选路径、凭据、运行产物、策略与发布清单边界。
- `tools/smoke_full_public_repo.py`：从候选仓库内部验证离线引擎、Web 后端和前端构建链。

```powershell
python tools/export_full_repo.py --clean
$artifactPaths = python tools/output_gc.py paths | ConvertFrom-Json
$publicRepo = Join-Path $artifactPaths.temporary_workspaces.public_repos "full_public_repo"
python tools/audit_full_public_surface.py --root $publicRepo
Set-Location $publicRepo
python tools/smoke_full_public_repo.py
```

该导出链是唯一公共交付实现；不得再增加平行包、导出器或发布门禁。

## 性能

- `tools/perf_smoke.py`：token-free local-price curve smoke 的性能与内存基线；每次调用使用唯一 fixture 子目录，并同时物化本地股票列表和交易日历。默认采样 3 次，比较 `profile.backtest_elapsed_sec` 的中位数和完整子进程树的中位峰值 RSS。时间预算为 20%，RSS 预算为 5%；任一基线缺失或非法都会 fail closed。报告同时保留端到端 `elapsed_sec`、setup 耗时和单样本最大 RSS 用于排查。
- `tools/hotpath_smoke.py`：价格切片、缓存、Parquet L2 等局部热路径；schema-v2 固定 3 轮、每轮 5 个至少 100ms 的墙钟批量样本、3 次预热和循环 GC 隔离，按单位调用最小值比较并记录进程 CPU 诊断。schema/rows/rounds/repeat/协议/case 集必须与 canonical baseline 完全一致，缺失、损坏、非法样本或 tolerance 都会 fail closed，且不会隐式创建 baseline。
- 两个性能工具的 `--quick` 只运行轻量诊断协议，不读取或更新正式 baseline；它不能替代 canonical 回退比较。
- `tools/profile_backtest.py`：结构化 profile JSON。
- `tools/performance_budget.py`：对比 baseline 或预算。
- `tools/run_long_window_validation.py`：真实数据长窗口 profile 和可选预算门禁包装。
- `tools/benchmark_quant_runtime.py`：运行候选因子 workload 的 synthetic digest 和耗时诊断；S0 冻结前
  不构成正式性能证据，不读取或更新 canonical baseline。
- `tools/benchmarks/v1_panel_native/`：历史 panel-native 验收的冻结输入，仅作为已归档证据来源保留；当前
  checkout 不再提供对应的重放或比较 runner。
- `tools/audit_maintainability.py`：1200 行硬红线；500 行存量大文件的数量/总行数增长只告警，改善不要求更新预算。
- `tools/audit_complexity.py`：30 复杂度硬红线和 15 以上热点告警；覆盖 tracked/untracked 活动源码范围。

```powershell
python tools/perf_smoke.py --repeat-runs 3
python tools/hotpath_smoke.py
python tools/hotpath_smoke.py --update-baseline  # 仅在明确重冻结完整 canonical baseline 时执行
python tools/profile_backtest.py --case offline_smoke --json-out output/tools/profile/offline_smoke.json
python tools/performance_budget.py --report output/tools/profile/offline_smoke.json --budget docs/validation/performance_budget.example.json
python tools/run_long_window_validation.py --case mysql_real --start-date 20240101 --end-date 20251231 --stock-limit 500
python tools/audit_maintainability.py
python tools/audit_complexity.py
```


正式 panel-native 配对验收和论文实验 runner 已从当前源码退役。既有报告、输入快照和论文稿件仍作为
历史发布证据保存，但不能用当前 checkout 重新生成；新的性能检查统一使用 `perf_smoke.py`、
`hotpath_smoke.py` 和结构化 profile 工具。

CI 与发布 workflow 通过 `constraints-ci.txt` 固定依赖证据环境。普通用户安装仍使用 `requirements.txt`/`pyproject.toml` 的兼容下界；复现 CI 时追加 `-c constraints-ci.txt`。

## 数据

- `tools/build_panel_parquet.py`：维护端用 TuShare 拉正常上市股票列表和开放交易日，再从 MySQL 单股表全量流式写入 Parquet panel；同时在 panel 目录原子写入 `stock_basic.csv` 和 `trade_calendar.csv`。
- `tools/data_quality_audit.py`：数据质量审计。
- `tools/build_summary_table.py`：构建 `stock_daily_all` 总表。

```powershell
python tools/build_panel_parquet.py
python tools/build_panel_parquet.py --db stock_data --verify
python tools/build_panel_parquet.py --workers 4 --verify
python tools/build_panel_parquet.py --include 000001.SZ,600000.SH --dry-run
python tools/data_quality_audit.py --target local-source
python tools/data_quality_audit.py --target panel-native-storage
python tools/data_quality_audit.py --target panel-manifest --input data/panel_cache/stock_daily.parquet
python tools/data_quality_audit.py --target point-in-time --input data/factors.csv --available-at-col available_at
python -m pytest tests/test_retired_compatibility_paths.py tests/test_panel_native_selection.py tests/test_offline_accounting_invariants.py tests/test_config_validation.py tests/test_dynamic_target_preflight.py -q
```

数据更新脚本不内置 TuShare token 或 MySQL 密码。运行需要通过环境变量提供凭据：

```powershell
$env:TUSHARE_TOKEN="token"        # 或 $env:TS_TOKEN="token"
$env:MYSQL_PASSWORD="..."
```

所有在线 TuShare 入口都要求上述显式配置或工具自身的显式 token 参数；不会调用无参 `pro_api()`，
也不会调用 `set_token()` 读写用户目录 `tk.csv`。多 token 更新使用重复的
`tools/update_data.py --tushare-token ...` 参数，不使用隐式用户目录状态。入口的 MySQL schema、upsert、
连接池和 preflight 由 `tools/_support/update_data_storage.py` 拥有；缺口扫描、增量起点和回补确认由
`tools/_support/update_data_gaps.py` 拥有；TuShare token pool、重试和区间拆分由
`tools/_support/update_data_client.py` 拥有，同时维护扩展数据接口声明。`tools/update_data.py` 直接拥有 CLI
配置与逐标的编排，SQL 日期读取归属 storage；不再通过 runner/runtime 的字段映射与回写同步配置。
上述 owner 均可在无真实 MySQL/TuShare 的情况下做合同测试。

`build_panel_parquet.py` 只保留默认用途：TuShare 用于完整 `stock_basic` 股票列表和 `trade_cal` 开放日历，行情从 `config.mysql.stock_db` 对应库里的单股表读取。默认输出 `data/panel_cache/stock_daily.parquet`，并把两个 sidecar 写到同一目录；`--include` 和 `--stock-limit` 只限制 panel 行情，不截断分发用股票列表。panel 与 sidecar 均先写临时文件再替换。正式研究或 benchmark 输入应另行用 `manage_panel_snapshots.py freeze` 固化，避免把日常更新路径当作冻结 evidence。

默认 MySQL 库来自 `config.mysql.stock_db`，也可以显式传 `--db stock_data`。`--tushare-timeout` 控制 TuShare catalog 请求超时；`--calendar-start/--calendar-end` 控制本地日历覆盖范围。

`--workers auto` 为默认值，只使用多线程读取 MySQL，不启动多进程；自动线程上限默认 8，可用 `PANEL_MYSQL_AUTO_WORKERS_MAX` 调整。Parquet 写入仍在主线程完成。

## 策略

作者工作流、命令、完整能力和反馈规则统一见 [策略作者入口](../strategies/templates/README.md)。
按能力查阅该目录的 reference；本页保留工具职责索引。真实模型工程验收见
[作者验证边界](../strategies/templates/reference/validation.md)。

- `tools/authoring_capability_eval.py`：显式模型编码工程验收，生成与审核执行分阶段；不进入普通迭代前置步骤。
- `tools/_support/authoring_model_probe.py`：有时限的结构化模型请求，只保存回答，不执行源码。

- `tools/codex_strategy.py`：Codex 的字段/能力查询、中性 scaffold、默认 draft 诊断、backtest /
  validate 主入口；动态 target weight 用 `--target-weight-curve` 输出账户曲线，或用
  `--target-weight-assess` 基于实际 broker 账本做评估。两个 flag 共享 after-close/next-open/T+1 合同且互斥；
  promotion 时显式启用严格 profile。worker 使用独立 `python -I` 进程和超时。
- `tools/codex_campaign.py`：计算 sealed protocol 语义 hash、预注册候选预算、查询状态和冻结 shortlist。
- `tools/agent_strategy_backtest.py`：Codex worker 调用的底层单候选 runner；不是另一个主动 agent 入口。
  `--target-weight-curve` 和 `--target-weight-assess` 是互斥的动态 mode helpers，会锁定同一
  after-close/next-open/T+1 执行合同，分别选择账户曲线或实际账本评估投影。
- `tools/strategy_static_check.py`：底层 AST authoring 诊断；`--enforce-independence` 还会拒绝完成策略导入、重复 signal family、
  高相似度信号骨架和仅改参数的策略簇变体。
- `tools/strategy_backtest_smoke.py`：本地价格、股票列表和交易日历 fixture 回测策略库，token-free 验证完整
  V1 链路；识别 `target_weight` descriptor 后使用受限 after-close/next-open/T+1 curve 配置，不把动态策略
  降级为 legacy TopN。
- `tools/validate_strategy_spec.py`：校验 `STRATEGY_META` 声明式运行/研究契约，可用 `--strict` 将缺失研究字段视为失败。
- `tools/validate_strategy.py`：`codex_strategy.py validate` 调用的底层确定性验真工具；默认 diagnostic，
  `--promotion` 或 sealed holdout 使用严格 authoring 与研究合同检查。
- `tools/build_validation_protocol.py`：生成 rolling / walk-forward 诊断窗口；不会自动赋予 OOS 身份。
- `tools/multi_strategy_backtest.py`：每策略独立子进程的顺序回测；`--timeout-sec` 提供 wall-clock
  timeout（默认 1800 秒，0 为显式关闭），Windows 使用 `taskkill /T /F` 清理整个进程树。每个结果
  立即 flush 到 `summary.csv` 和原子 `checkpoint.json`；timeout 结构化记录后继续。默认
  `ArtifactPolicy.NONE`，只有 `--keep-artifacts` 才保留完整策略产物。
- `tools/eswa_protocol_audit.py`：检查 ESWA pilot/formal protocol 的字段、输入 hash、PIT snapshot、
  objectives、replicates 和 primary budget；formal protocol 的关键输入缺失时 fail closed。
- `tools/eswa_experiment_runner.py`：按固定 candidate-evaluation budget 执行 one-shot、iterative、
  random 或 external JSON operator，并写出 budget curve、trajectory 和 run summary。
- `tools/eswa_freeze.py`：绑定 protocol、源码、数据和 universe identity，完成一次性候选 freeze 和 OOS claim。
- `tools/eswa_result_extract.py`：从 append-only budget/trajectory 产物提取配对比较、bootstrap 和多重比较校正结果。
- `tools/check_topn_slice.py`：检查指定交易日 TopN 切片；默认按确定性顺序查找 `SIGNAL_DATA_DIR`、主流程、compare 结果、`output/agent_strategy_runs/*/runtime/signal_data` 及 `output/tools/*/current/strategies/*` 的多策略产物；`--json-out` 记录 schema、目标日期/TopN、resolved 输入路径、输入 SHA256/大小、行数和 preview。

正式研究命令与条件见 [正式工作流](../docs/agent/CODEX_ONLY_WORKFLOW.md)；其流程不混入普通策略生产。


## 当前版本论文研究

本轮入口为 [`current_q2/README.md`](../docs/paper_submission/current_q2/README.md)。
`paper_q2_study/` 保留冻结、独立盲评、串行评价、同账户语义性能比较、统计复算和稿件生成脚本。
它只写本轮独立研究目录，不修改生产策略、历史绩效或性能基线。完整命令和排除记录见研究入口。
`analyze_formal.py` 要求完整候选漏斗，`build_manuscript_assets.py` 要求正式性能系列全部通过精确比较；
缺失或无效测量不能通过补零生成论文表格。
大修派生分析用 `python tools/paper_q2_study/revise.py`，数值表/图用
`python tools/paper_q2_study/build_revision_assets.py`，审稿包用 `build_review_bundle.py`。
完整标签影响与成本比值审计用 `semantic_audit.py`、`semantic_statistics.py`；新候选系列由
`replication_run.py generate|judge|outcomes` 顺序执行。`analyze_replication.py lock` 在新回测前登记分析身份，
`audit` 校核冻结核心与输入，`analyze` 采集完整观测并统计，`recompute --input ... --output ...`
仅用派生观测复算。恢复中断必须有审计记录，未知耗时不补零，失败候选不替换。
新队列完整本地审计包由 `python tools/paper_q2_study/build_replication_bundle.py` 生成；
其中 `python reproduce.py` 还会从派生成交账本重建旧标签，该包含真实成交价格，对外共享范围待授权文件确认。
当前投稿准备材料由 `python tools/paper_q2_study/build_statistical_bundle.py` 生成精简统计层；
解压后运行 `python reproduce_statistical.py`，核对身份并复算原始分析、新复验、补充诊断及派生周期收益的标签投影。
它不读取原始行情或真实成交价账本，不重复成交到周期的重建，也不因此获得新的共享许可。
`presubmission_analysis.py` 仅复用冻结观测做选择约束和计时诊断；`build_presubmission_assets.py`
将其转成表格和按数值坐标绘制的成本/预算图，不新增候选或模型/金融评价。
主稿整合图表由 `python tools/paper_q2_study/build_replication_assets.py` 从冻结数据生成，之后运行
`render_manuscript.py`。渲染目录按 PDF 身份分开，避免旧版本页面混入新版本的逐页检查。
`revision_account_checks.py` 对冻结核心执行六个合成账户样例；`revision_benchmarks.py` 是新增随机顺序
计时的父入口，`revision_benchmark_worker.py` 仅作其内部 worker；`revision_backtrader_probe.py`
保留后续次序/垃圾回收诊断。所有输出与原正式系列分开，不能把成本倍率情景写成实测性能。
