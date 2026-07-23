# Tools

`tools/` 主要保留主项目 V1 回测、性能、数据和策略校验脚本。control-plane 论文脚本因现有证据与预注册路径绑定暂时保留在此；两篇论文的总入口见 `paper/README.md`。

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

- `tools/audit_full_release.py`：完整工作区开源候选的安全、路径、体积和默认入口审计。
- `tools/audit_ci_constraints.py`：验证 CI 安装闭包中的直接和传递依赖均有精确版本约束。
- `tools/audit_frontend_bundle.py`：读取 Vite manifest，拒绝超过 500 KB 或缺失的生产 JavaScript chunk。
- `tools/full_quality_gate.py`：完整工作区发布/交付门禁，串起全量 V1/Web、覆盖率、类型、审计、性能和前端检查，并输出 Git 绑定报告；运行前后仓库身份不一致时硬失败。
- `tools/audit_complexity.py`：活动源码圈复杂度债务门禁；30 为硬红线，15 以上热点使用精确总量棘轮。
- `tools/syntax_check.py`：不写 `.pyc` 的 Python 语法检查，避免 Windows 缓存权限噪声。
- `tools/run_curated_regression.py`：固定分组回归。

```powershell
python tools/audit_full_release.py
python tools/audit_ci_constraints.py
python tools/full_quality_gate.py --profile quick --skip-perf --skip-hotpath
python tools/full_quality_gate.py --profile ci --include-web-build --json-out output/tools/full_quality_gate/local-ci.json
python tools/run_curated_regression.py --group unit
python tools/run_curated_regression.py --group integration
python tools/run_curated_regression.py --group e2e
python tools/run_curated_regression.py --group gate --dry-run
```

## 论文证据

本节记录因冻结路径暂留在 `tools/` 的兼容命令；论文源文件、状态和迁移约束统一从 `paper/README.md` 进入。

- `tools/paper_codex_conformance.py`：执行冻结的双条件 Codex authoring 实验；远程调用需要显式配置的自定义 provider，并消耗配额。
- `tools/paper_codex_analysis.py`：fail-closed 审计 120 个 cell 的 prompt、结果、事件流、唯一 thread、模型/CLI 身份，并生成任务聚类统计。
- `tools/export_llm_conformance_sources.py`：校验分析清单绑定的 120 个 `result.json` 哈希和 cell 身份，要求 `last_message.json` 与 `result.response` 相同，再原子导出脱敏的 exact-source corpus 与逐文件哈希清单。
- `tools/paper_control_plane_benchmark.py`：运行固定 fault corpus 的四配置组件消融、9 项 campaign 违规注入、10 次静态证据 replay、10 个独立进程的真实 V1 离线 fixture replay，以及本地 preflight 开销测量。
- `tools/paper_natural_corpus_audit.py`：默认从已提交的 120-source manifest 校验 source/result/cell 哈希，执行 Ruff、浅层结构筛查与独立进程 native-load 后验审计，并绑定后验协议、evaluator 文件、运行环境和 Git 身份；`--raw-root` 仅是显式旧原始结果回退，该语料不是新的确认集。
- `tools/paper_runtime_oracle.py`：对单个候选运行 native V1 加载、输入不变性、确定性、乱序一致性、短历史和 prefix-causality 有界黑盒检查；单股票合成 fixture 不代表完整语义或 canonical backtest。
- `tools/paper_research_governance_simulation.py`：运行固定设计的 known-null、known-signal 和 integrity-stress 治理机制模拟；结果不是市场或盈利证据。
- `tools/export_paper_review_bundle.py`：按已完成论文的显式 allowlist 导出匿名审稿材料（排除前瞻 Q3 证据），校验路径边界并扫描凭据、私钥、非公开 provider URL 和本机绝对路径；默认核对冻结 artifact manifest 后生成确定性 ZIP，只有显式 `--refresh-artifact-manifest` 才更新文件身份。
- `tools/paper_official_api_formal.py`：V1-only 官方 API 确认实验 runner；A003 后确定性派生顺序，执行 720-cell ITT campaign、bounded repair、transport pause、全局 terminal barrier、独立 custodian release、hidden confirmation 与递归证据绑定。任何准入材料缺失时必须在网络请求前失败。
- `tools/paper_q3_official_analysis.py`：从完整 campaign 根目录重建确认分析，并直接重放外部登记 metadata、独立 archive 下载、冻结源覆盖和 registration/A003/campaign 时间顺序；裸 `--input` 只能生成 descriptive/non-confirmatory 报告，确认状态要求重新校验全部正式证据链。
- `tools/paper_q3_blinded_review.py`：生成不暴露 provider/arm/replicate 的 reviewer packet，冻结两份独立首轮评分并保留 adjudication 证据链。
- `tools/paper_q3_preregistration_bundle.py`：用显式 allowlist 构造确定性预注册 ZIP，并验证 OSF Registration 或 Zenodo published record、远端 metadata 与独立重新下载的 archive hash。

```powershell
python tools/paper_codex_analysis.py --json-out paper/control_plane/evidence/llm_conformance_analysis.json
python tools/export_llm_conformance_sources.py
python tools/paper_control_plane_benchmark.py --output paper/control_plane/evidence/control_plane_benchmark.json
python tools/paper_natural_corpus_audit.py
python tools/paper_research_governance_simulation.py --output paper/control_plane/evidence/research_governance_simulation.json
python -m pytest tests/test_paper_official_api_formal.py tests/test_paper_q3_official_analysis.py tests/test_paper_q3_blinded_review.py tests/test_paper_q3_preregistration_bundle.py -q
python tools/export_paper_review_bundle.py --refresh-artifact-manifest --repo-root . --output-dir output/paper_review_bundle --zip-path output/paper_review_bundle.zip
```

正式 Q3 campaign 当前仍锁定；不得用伪造的外部登记、custodian 或 reviewer 材料绕过准入，也不得把 excluded pilot 计入 720-cell 确认分母。凭据只从本机环境变量读取，任何值都不得进入命令参数、日志或研究 artifact。

## Artifact generation 运维

- `tools/inspect_run_artifacts.py`：既可检查旧 run metadata/protocol 文件，也可通过 generation reader 校验当前或指定 generation。
- `tools/manage_artifact_generations.py`：确定性列出 READY generation、检查完整性，并原子切换 `current.json`。

```powershell
python tools/inspect_run_artifacts.py --generation-root output current
python tools/inspect_run_artifacts.py --generation-root output <generation-id>
python tools/manage_artifact_generations.py --output-root output list
python tools/manage_artifact_generations.py --output-root output inspect current
python tools/manage_artifact_generations.py --output-root output activate <generation-id>
```

direct run 的 inspector scope 为 `run_result_only`，完整 application session 为 `session_complete`。
`FAST_PIPELINE=1` 不发布 result generation；`run_log`/`run_events` 是 `external_append_only`，不受
immutable hash 清单管理。`activate` 不切换 engine runtime，也不能作为真实 release rollback drill
的替代证据。Web cache 已完成 14/14 真实策略 generation 全量重建；D4 harness 也已有隔离候选
generation 的完整旧 release rollback drill。Attempt 3 已绑定并通过这两项证据，但性能 CI
仍有 `inconclusive`，因此尚不能完成 D4。

## 公开包发布校验

- `tools/audit_open_source.py`：检查公开包源码、文档、manifest 和依赖边界。
- `tools/audit_public_hygiene.py`：检查公开候选文件中的秘钥、本机路径、带凭据连接串和过大文件。
- `tools/audit_sample_data.py`：检查公开 sample data 的字段、排序、OHLCV 关系和 synthetic 声明。
- `tools/benchmark_public_api.py`：运行公开 API 的可复现本地 benchmark，输出 JSON。
- `tools/check_release_version.py`：检查 `pyproject.toml`、`jshs.__version__`、`CHANGELOG.md` 和发布 tag 的版本一致性。
- `tools/check_release_artifacts.py`：检查构建后的 wheel/sdist 内容边界。
- `tools/export_public_repo.py`：导出不含内部顶层目录的公开仓库 snapshot。
- `tools/smoke_installed_wheel.py`：安装构建后的 wheel 并运行公开示例。
- `tools/smoke_public_snapshot.py`：导出公开 snapshot 后在 snapshot 内独立安装、测试、构建和运行示例。
- `tools/smoke_remote_install.py`：从 TestPyPI/PyPI 等远端索引新建虚拟环境安装并运行公开示例。

```powershell
python tools/audit_open_source.py
python tools/audit_public_hygiene.py
python tools/audit_sample_data.py
python tools/benchmark_public_api.py --runs 10 --warmups 2 --repeat-factor 20 --json-out output/public_benchmark.json
python tools/check_release_version.py
python tools/export_public_repo.py --target output/public_repo_check --clean
python tools/smoke_public_snapshot.py --target output/public_repo_smoke
python -m build --outdir dist_public
python tools/check_release_artifacts.py dist_public
python tools/smoke_installed_wheel.py
python tools/smoke_remote_install.py --version 0.1.0a0
```

## 性能

- `tools/perf_smoke.py`：offline smoke 性能与内存基线；每次调用使用唯一 fixture 子目录，默认采样 3 次，比较 `profile.backtest_elapsed_sec` 的中位数和完整子进程树的中位峰值 RSS。时间预算为 20%，RSS 预算为 5%；任一基线缺失或非法都会 fail closed。报告同时保留端到端 `elapsed_sec`、setup 耗时和单样本最大 RSS 用于排查。
- `tools/hotpath_smoke.py`：价格切片、缓存、Parquet L2 等局部热路径；schema-v2 固定 3 轮、每轮 5 个至少 100ms 的墙钟批量样本、3 次预热和循环 GC 隔离，按单位调用最小值比较并记录进程 CPU 诊断。schema/rows/rounds/repeat/协议/case 集必须与 canonical baseline 完全一致，缺失、损坏、非法样本或 tolerance 都会 fail closed，且不会隐式创建 baseline。
- `tools/profile_backtest.py`：结构化 profile JSON。
- `tools/performance_budget.py`：对比 baseline 或预算。
- `tools/run_long_window_validation.py`：真实数据长窗口 profile 和可选预算门禁包装。
- `tools/benchmark_panel_fastpath.py`：真实回测 panel fast path 对比。
- `tools/compare_post_burst_reclaim_paths.py`：`codex_post_burst_quiet_reclaim` 专用路径一致性对比；用同一份 Parquet 行情对比 `source_off_like` 逐股路径和 `panel_signals` 快路径，避免无 MySQL 密码时无法验证迁移。
- `tools/audit_maintainability.py`：1200 行硬红线和 500 行存量大文件的数量/总行数棘轮。
- `tools/audit_complexity.py`：30 复杂度硬红线和 15 以上存量热点棘轮；覆盖 tracked/untracked 活动源码范围。
- `tools/v1_d4_release_evidence.py`：V1 装配式切换的正式候选证据入口；绑定五引擎真实数据
  语义/确定性、配对性能与 RSS、artifact writer、固定 TopN、Web cache 全量重建和真实 rollback drill。

```powershell
python tools/perf_smoke.py --repeat-runs 3
python tools/hotpath_smoke.py
python tools/hotpath_smoke.py --update-baseline  # 仅在明确重冻结完整 canonical baseline 时执行
python tools/profile_backtest.py --case offline_smoke --json-out output/tools/profile/offline_smoke.json
python tools/performance_budget.py --report output/tools/profile/offline_smoke.json --budget docs/validation/performance_budget.example.json
python tools/run_long_window_validation.py --case mysql_real --start-date 20240101 --end-date 20251231 --stock-limit 500
python tools/benchmark_panel_fastpath.py --repeats 3 --stock-limit 500
python tools/compare_post_burst_reclaim_paths.py --stock-limit 0 --n-jobs 24
python tools/audit_maintainability.py
python tools/audit_complexity.py
```

### V1 D4 正式证据

正式协议已经冻结，Attempt 3 已完成 32 对采样，但报告按 fail-closed 规则返回失败。默认运行
32 个 AB/BA 交错配对，正式合同最低
15 对；旧、新 release 各自独立预热，每个 probe 另丢弃 1 次同进程 warmup。五引擎的样本内
计时迭代下限依次为 `legacy=3`、`slot=6`、`slot_broker=6`、`broker=3`、
`fixed_rebalance=12`。wall 与适用的 decision gate 为 2%，RSS 为 5%；
`engine_run + result_projection` 的允许增量为 `max(旧版中位数的 10%, 20ms)`。

每个 probe 从已哈希 Parquet panel 的 `trade_date` 生成排序、去重的本地
`local_data/trade_calendar.csv`；calendar frame 快照和文件 SHA-256 一并进入 input identity，
禁止每轮通过远端服务查询交易日。正式默认 `cpu_affinity_index=2`，旧、新 release 固定到同一
逻辑 CPU；Windows 仍使用 `ABOVE_NORMAL` 优先级。

报告同时保留中位数、均值、去掉一快一慢后的均值、标准差、CV 和 min/max，并使用精确二项
order-statistic 配对中位数 CI；CI 触及或跨越门槛即为 `inconclusive`。RSS 每 10ms 采样完整
进程树并保留已发现的短命子进程。无落盘 wall/stage/RSS 配对全部完成后，才按每个 engine、
每个 release 各 3 次执行真实 artifact writer，避免落盘和扫描干扰性能样本。

正式运行使用单线程数学库环境。每个性能进程启动前最多等待 600 秒，要求全机 CPU 不高于
20%；运行期间每 100ms 采样全机 CPU，只有 `mean<=35%` 且 `p95<=50%` 的样本有效。任一
release 无效时保留该次目录并重跑整对，正式协议每对最多尝试 10 次，耗尽后 fail closed。
10ms 完整进程树 RSS 采样保持不变。Attempt 3 报告位于
`output/tools/v1_d4/strict_formal_final_20260717.json`，不得被后续尝试覆盖。

Attempt 3 为 `status=failed`、`evidence_ok=false`。候选/基线身份稳定，五引擎的语义、输入身份、
确定性、RSS 与 `engine_run + result_projection` 均通过，artifact writer 均已执行；固定 TopN、
Web 14/14 supporting evidence 和真实 rollback drill 也通过。`broker`、`fixed_rebalance` 整体通过；
`legacy`、`slot`、`slot_broker` 的 wall 与 gated decision 都是 `inconclusive`，其精确配对中位数
CI 触及或跨越 1.02 门槛。D4 因此仍为 `in progress`，D5 为 `not started`；后续正式尝试必须
使用新的唯一输出目录。

探索报告 `output/tools/v1_d4/explore_guarded_slot_broker_15_20260717.json` 使用新 guard 对
`slot_broker` 运行 15 对：paired wall 中位比 `0.9740`、CI 上界 `0.9882`、CV `0.0178`；
paired decision 中位比 `0.9922`、CI 上界 `1.0055`、CV `0.0175`。其中 5 对发生环境重试，
最高到第 3 次。该报告为 `status=smoke_only` 且只覆盖单 engine，仅是 exploratory/smoke，
不能替代五引擎正式报告，也不能完成 D4。

CI 与发布 workflow 通过 `constraints-ci.txt` 固定依赖证据环境。普通用户安装仍使用 `requirements.txt`/`pyproject.toml` 的兼容下界；复现 CI 时追加 `-c constraints-ci.txt`。

## 数据

- `tools/build_panel_parquet.py`：默认用 TuShare 拉正常上市股票列表，再依次从 MySQL 单股表全量流式写入本地 Parquet panel，并覆盖当前回测配置使用的 `data/panel_cache/stock_daily.parquet`。
- `tools/update_panel_cache.py`：`build_panel_parquet.py` 的薄别名，默认追加 `--verify`。
- `tools/data_quality_audit.py`：数据质量审计。
- `tools/builde_summary_table.py`：构建 `stock_daily_all` 总表。

```powershell
python tools/update_panel_cache.py
python tools/build_panel_parquet.py
python tools/build_panel_parquet.py --db stock_data --verify
python tools/build_panel_parquet.py --workers 4 --verify
python tools/build_panel_parquet.py --include 000001.SZ,600000.SH --dry-run
python tools/data_quality_audit.py --target local-source
python tools/data_quality_audit.py --target panel-manifest --input data/panel_cache/stock_daily.parquet
python tools/data_quality_audit.py --target point-in-time --input data/factors.csv --available-at-col available_at
```

数据更新脚本不内置 TuShare token 或 MySQL 密码。运行需要通过环境变量提供凭据：

```powershell
$env:TS_TOKENS="token1,token2"    # 或 $env:TS_TOKEN="token"
$env:MYSQL_PASSWORD="..."
```

`build_panel_parquet.py` 只保留默认用途：TuShare 只用于 `stock_basic` 股票列表，行情从 `config.mysql.stock_db` 对应库里的单股表读取。默认输出 `data/panel_cache/stock_daily.parquet`，全量模式默认覆盖旧 panel；写入采用临时文件，成功后再替换旧文件。

默认 MySQL 库来自 `config.mysql.stock_db`，也可以显式传 `--db stock_data`。`--tushare-timeout` 控制 TuShare `stock_basic` 请求超时，默认 30 秒。

`--workers auto` 为默认值，只使用多线程读取 MySQL，不启动多进程；自动线程上限默认 8，可用 `PANEL_MYSQL_AUTO_WORKERS_MAX` 调整。Parquet 写入仍在主线程完成。

## 策略

- `tools/codex_strategy.py`：Codex 唯一主动 backtest / validate 入口；面向可信本地环境，使用独立 `python -I` 进程和超时，保留本地环境与高级调试能力，并透传 `--n-jobs auto` 到现有 Joblib 全核并行。
- `tools/codex_campaign.py`：计算 sealed protocol 语义 hash、预注册候选预算、查询状态和冻结 shortlist。
- `tools/agent_strategy_backtest.py`：Codex worker 调用的底层单候选 runner；不是另一个主动 agent 入口。
- `tools/strategy_static_check.py`：策略源码静态检查；读取 `STRATEGY_LIMITS` 并对复杂度超预算生成 warning。
- `tools/strategy_backtest_smoke.py`：离线 fixture 回测策略库，验证策略能否加载并跑完整 V1 回测链路。
- `tools/validate_strategy_spec.py`：校验 `STRATEGY_META` 声明式运行/研究契约，可用 `--strict` 将缺失研究字段视为失败。
- `tools/validate_strategy.py`：`codex_strategy.py validate` 调用的底层确定性验真工具。
- `tools/build_validation_protocol.py`：生成 rolling / walk-forward 诊断窗口；不会自动赋予 OOS 身份。
- `tools/multi_strategy_backtest.py`：多策略顺序回测。
- `tools/check_topn_slice.py`：检查指定交易日 TopN 切片。

```powershell
$sealedProtocolSha = (python tools/codex_campaign.py protocol-hash --protocol path\to\sealed_protocol.json | ConvertFrom-Json).protocol_sha256
python tools/codex_campaign.py init --campaign-id demo_20260714 --max-candidates 10 --sealed-protocol-sha256 $sealedProtocolSha --familywise-alpha 0.05
python tools/codex_strategy.py backtest --module strategy_library.generated.codex_demo_alpha --start-time 20240101 --end-time 20260626 --campaign-id demo_20260714 --candidate-id c001 --panel-source parquet --min-return 4.0 --max-drawdown 0.35 --min-win-rate 0.55 --min-slots 2x2
python tools/strategy_static_check.py strategies/templates/template.py
python tools/strategy_backtest_smoke.py --no-web --limit 3
python tools/validate_strategy_spec.py --module strategy_library.builtin.offline_smoke
python tools/codex_strategy.py validate --module strategy_library.builtin.offline_smoke
python tools/build_validation_protocol.py --start 20240102 --end 20260630 --train-days 250 --test-days 60 --step-days 60 --out docs/validation/generated_walk_forward.json
python tools/multi_strategy_backtest.py --dir strategy_library/custom --keep-artifacts
python tools/check_topn_slice.py --date 2025-05-16 --top 10
```
