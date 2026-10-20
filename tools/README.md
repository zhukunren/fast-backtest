# Tools

`tools/` 保留主项目 V1 回测、性能、数据和策略校验脚本，并包含尚未接入生产组合根的候选因子运行时作者入口。

先从 [`tools/INDEX.md`](INDEX.md) 按任务查找入口；本页保留详细协议、参数示例和运维说明。

日常开发先运行：

```powershell
python tools/verify_changed.py
python tools/verify_changed.py --execute
```

路径规则和验证矩阵由 `config/change-impact.json` 管理；完整质量门禁由 CI 和发布流程负责。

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
- `tools/public_surface_metrics.py`：由 `audit_module_inventory.py` 使用，静态统计公共工具 CLI 和 Web route
  声明，并校验 inventory 登记的 facade/compatibility 路径。
- `tools/audit_web_strategy_drift.py`：校验 Web owner 与 canonical 源的 hash/逻辑漂移；required gate 使用 `--check-baseline`，基线位于 `config/web_strategy_drift_baseline.json`，logic drift 处置位于 `config/web_strategy_drift_dispositions.json`。
- `tools/syntax_check.py`：不写 `.pyc` 的 Python 语法检查，避免 Windows 缓存权限噪声。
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
python tools/audit_mark_to_market_paths.py --json-out output/tools/p5_mark_to_market_path_audit.json
```

数据更新脚本不内置 TuShare token 或 MySQL 密码。运行需要通过环境变量提供凭据：

```powershell
$env:TUSHARE_TOKEN="token"        # 或 $env:TS_TOKEN="token"
$env:MYSQL_PASSWORD="..."
```

所有在线 TuShare 入口都要求上述显式配置或工具自身的显式 token 参数；不会调用无参 `pro_api()`，
也不会调用 `set_token()` 读写用户目录 `tk.csv`。多 token 更新使用重复的
`tools/update_data.py --tushare-token ...` 参数，不使用隐式用户目录状态。入口的 MySQL schema、upsert、
连接池和 preflight 由 `tools/update_data_storage.py` 拥有；缺口扫描、增量起点和回补确认由
`tools/update_data_gaps.py` 拥有；TuShare token pool、重试和区间拆分由
`tools/update_data_client.py` 拥有；runner 依赖与 CLI 状态由 `tools/update_data_runtime.py` 的
typed runtime container 统一传递，不再复制跨模块 globals。上述 owner 均可在无真实 MySQL/TuShare
的情况下做合同测试。

`build_panel_parquet.py` 只保留默认用途：TuShare 用于完整 `stock_basic` 股票列表和 `trade_cal` 开放日历，行情从 `config.mysql.stock_db` 对应库里的单股表读取。默认输出 `data/panel_cache/stock_daily.parquet`，并把两个 sidecar 写到同一目录；`--include` 和 `--stock-limit` 只限制 panel 行情，不截断分发用股票列表。panel 与 sidecar 均先写临时文件再替换。正式研究或 benchmark 输入应另行用 `manage_panel_snapshots.py freeze` 固化，避免把日常更新路径当作冻结 evidence。

默认 MySQL 库来自 `config.mysql.stock_db`，也可以显式传 `--db stock_data`。`--tushare-timeout` 控制 TuShare catalog 请求超时；`--calendar-start/--calendar-end` 控制本地日历覆盖范围。

`--workers auto` 为默认值，只使用多线程读取 MySQL，不启动多进程；自动线程上限默认 8，可用 `PANEL_MYSQL_AUTO_WORKERS_MAX` 调整。Parquet 写入仍在主线程完成。

## 策略

- `tools/codex_strategy.py`：Codex 的字段/能力查询、中性 scaffold、默认 draft 诊断、backtest /
  validate 主入口；动态 target weight 用 `--target-weight-curve` 输出账户曲线，或用
  `--target-weight-assess` 基于实际 broker 账本做评估。两个 flag 共享 after-close/next-open/T+1 合同且互斥；
  promotion 时显式启用严格 profile。worker 使用独立 `python -I` 进程和超时。
- `tools/codex_campaign.py`：计算 sealed protocol 语义 hash、预注册候选预算、查询状态和冻结 shortlist。
- `tools/agent_strategy_backtest.py`：Codex worker 调用的底层单候选 runner；不是另一个主动 agent 入口。
  `--target-weight-curve` 和 `--target-weight-assess` 是互斥的动态 mode helpers，会锁定同一
  after-close/next-open/T+1 执行合同，分别选择账户曲线或实际账本评估投影。
- `tools/strategy_static_check.py`：底层 AST authoring 诊断；读取 `STRATEGY_LIMITS` 并对复杂度超预算
  生成 advisory warning；`--enforce-independence` 还会拒绝完成策略导入、重复 signal family、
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

```powershell
python tools/codex_strategy.py fields
python tools/codex_strategy.py fields --id net_mf_amount --json
python tools/codex_strategy.py fields --configured
python tools/codex_strategy.py capabilities --runtime v1 --available-only
python tools/codex_strategy.py capabilities --runtime v1 --id market_rank --json
python tools/codex_strategy.py capabilities --runtime v1 --portfolio-engine target_weight --run-mode curve --id target_weight_decision --json
python tools/codex_strategy.py scaffold --name codex_demo_alpha --profile rule --runtime v1 --capability market_rank
python tools/codex_strategy.py scaffold --name codex_demo_panel --profile panel --runtime v1 --capability market_rank
python tools/codex_strategy.py scaffold --name codex_dynamic_weights --profile panel --runtime v1 --portfolio-engine target_weight --run-mode curve --capability target_weight_decision
python tools/codex_strategy.py backtest --module strategy_library.generated.target_weight_reference --start-time 20250102 --end-time 20250331 --target-weight-curve --override portfolio.max_single_position_pct=0.3
python tools/codex_strategy.py capabilities --runtime v1 --portfolio-engine target_weight --run-mode assess --id target_weight_decision --json
python tools/codex_strategy.py scaffold --name codex_dynamic_weights_assess --profile panel --runtime v1 --portfolio-engine target_weight --run-mode assess --capability target_weight_decision
python tools/codex_strategy.py backtest --module strategy_library.generated.target_weight_reference --start-time 20250102 --end-time 20250331 --target-weight-assess --override portfolio.max_single_position_pct=0.3
python tools/codex_strategy.py check --module strategy_library.generated.codex_demo_alpha
$sealedProtocolSha = (python tools/codex_campaign.py protocol-hash --protocol path\to\sealed_protocol.json | ConvertFrom-Json).protocol_sha256
python tools/codex_campaign.py init --campaign-id demo_20260714 --max-candidates 10 --sealed-protocol-sha256 $sealedProtocolSha --familywise-alpha 0.05
python tools/codex_strategy.py backtest --module strategy_library.generated.codex_demo_alpha --start-time 20240101 --end-time 20260626 --campaign-id demo_20260714 --candidate-id c001 --panel-source parquet --min-return 4.0 --max-drawdown 0.35 --min-win-rate 0.55 --min-slots 2x2
python tools/codex_strategy.py check --module strategy_library.generated.codex_demo_alpha --profile promotion
python tools/codex_strategy.py backtest --module strategy_library.generated.codex_demo_alpha --start-time 20240101 --end-time 20260626 --promotion
python tools/codex_strategy.py validate --module strategy_library.generated.codex_demo_alpha --protocol <protocol.json> --promotion
python tools/strategy_static_check.py strategies/templates/template.py
python tools/strategy_static_check.py strategy_library/generated/<name>.py --enforce-independence
python tools/strategy_backtest_smoke.py --no-web --limit 3
python tools/validate_strategy_spec.py --module strategy_library.builtin.offline_smoke
python tools/codex_strategy.py validate --module strategy_library.builtin.offline_smoke
python tools/build_validation_protocol.py --start 20240102 --end 20260630 --train-days 250 --test-days 60 --step-days 60 --out docs/validation/generated_walk_forward.json
python tools/multi_strategy_backtest.py --dir strategy_library/custom --timeout-sec 900
python tools/check_topn_slice.py --date 2025-05-16 --top 10
python tools/eswa_protocol_audit.py --protocol docs/paper_submission/eswa_experiment_protocol_pilot.json
python tools/eswa_experiment_runner.py --protocol docs/paper_submission/eswa_experiment_protocol_pilot.json --output-dir output/tools/eswa_pilot_plan --plan-only
```

普通 OHLCV 策略直接从 `strategies/templates/iterative_template.py` 开始并运行固定 backtest，不要求
先执行上面的 fields、capabilities、scaffold 或独立 check。rule/factor scaffold 生成一次接收完整
panel 的作者 hook；公式必须按 `stock_code`, `trade_date` 稳定排序并用 grouped 时序操作，batch
helper 只调用一次并写入 panel-native 数组。panel scaffold 直接生成
`PanelView -> FeatureBatch/SignalBatch` hooks。三种 profile 选择的是作者组织方式，不是算法白名单。
市场 rank/breadth 在所有 profile 中都从完整 panel 的 feature stage 产生，最终进入同一执行链。

`capabilities --runtime v1` 会返回每项能力对标准 V1 的可用状态和原因，`--available-only` 只过滤
runtime 不可执行项，不保证数据源完整。scaffold 默认拒绝标准 V1 不可用的能力；仅为 schema 或
自备程序化 runtime 编写模块时才显式传 `--allow-unavailable-runtime`。该开关允许生成源码，不会
让标准 V1 session 获得缺失能力。`fields --configured` 同样只表示当前配置请求列，不保证底层列或
每行值实际存在。

默认 `check` 和 `backtest` 都使用 draft profile。AST authoring 发现不阻断回测；Codex 从
`static_check.json`、`execution_stages.json`、`summary.json` 以及日志、成交和持仓产物迭代。
`research_contract` 是 scaffold 的按需能力，晋级前再补齐。draft / skipped 不是晋级证据；
源码安全、敏感 override 拒绝和输出目录隔离始终硬阻断，skip 也不会跳过 security 或 compile。
`--campaign-db` 及 protocol 中的 `research_governance.campaign_db` 均只能写入
`output/codex_campaigns/`。

策略生产参数规则：进入生产或 `validated` 前，所有可调阈值、窗口、持有期、权重和评分系数
必须按业务量纲使用圆整值。收益率/比例按百分比百分点或固定业务步长圆整（例如 `0.04` 表示 4%、
`0.085` 表示 8.5%），归一化比率通常保留一位业务小数，交易日、数量和金额使用整数；圆整必须
作用于实际信号计算，不能只改显示格式，也不能把 `0.04` 等比例小数强制转换成 `0`。更高精度
例外必须记录原因，并用圆整后的源码重新完成验证。
