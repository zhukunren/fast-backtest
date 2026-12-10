# Tools

`tools/` 保留主项目 V1 回测、性能、数据和策略校验脚本，并包含尚未接入生产组合根的候选因子运行时作者入口。

日常先按任务选入口；完整清单见 [工具索引](INDEX.md)，参数与协议见下文。

大批量独立策略使用 `python tools/multi_strategy_backtest.py --dir strategy_library/generated
--output-dir output/tools/multi_strategy/batch_001 --workers 1`。默认输出 `batch.sqlite`、追加式 `summary.csv`
和固定大小的 schema-v2 `checkpoint.json`，只共享原始行情与索引，不共享策略算子、特征或账户状态。
不传 `--output-dir` 且未设置 `MULTI_STRATEGY_OUTPUT_DIR` 时，每次自动创建
`output/tools/multi_strategy/batch_<run_id>/`，启动时打印实际目录；默认根目录中的旧结果不阻塞新任务。
对显式指定批次目录的命令追加 `--resume` 可继续中断任务；追加 `--resume --retry-failed` 可重试失败任务。
续跑须用 `--output-dir <启动日志中的批次目录>` 或环境变量明确选择账本；只有旧版 CSV/checkpoint 的目录不能直接续跑。
`--worker-max-jobs` 默认 256，`--worker-memory-mb` 默认 6144；内存不足时保留待执行任务，返回 2。
`--keep-artifacts` 保留逐策略明细；`--worker-max-jobs 1 --no-panel-reuse` 用于无复用对照。
已有账本或摘要不会被新任务覆盖。恢复要求配置、数据、运行时和策略清单一致；协议见
[多策略并行](../docs/parallelization.md#多策略并行)。

| 任务 | 入口 |
| --- | --- |
| 生产、检查、回测或验证策略 | `python tools/codex_strategy.py --help` |
| 更新统一行情 | `python tools/update_panel_online.py --help` |
| 检查当前代码改动 | `python tools/verify_changed.py` |
| 执行完整质量检查 | `python tools/full_quality_gate.py --help` |
| 查看或对比实验记录 | `python tools/experiments.py list` / `compare <基线> <候选>` |
| 查看与清理输出空间 | `python tools/output_gc.py --help` |

`tools/` 根层保留命令入口；`_support/` 集中内部实现，不直接执行。
改动清单的 Git 路径解析位于 `_support/validation/changed_paths.py`，采集异常的落盘记录位于 `_support/data/panel_daily_anomalies.py`，性能报告的比较字段解析位于 `_support/performance/smoke_measurements.py`。
`paper_q2_study/` 与 `eswa_experiments/` 为独立研究工作线；已完成的一次性准备与特定诊断脚本按 Git 历史取回。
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


## 发布策略迁移预备

`tools/stage_strategy_migration.py` 复用发布包的源码和描述校验，输出可覆盖到候选工作树的发布目录。
批次清单列出通过和受阻的配置、源码 SHA-256、便携包摘要及回退所需的原始配置和描述。
回退源码使用经哈希核对的同一份 `strategy.py`，按清单中的原始模块路径还原。

在迁移前的工作树中可直接运行，或用 `--library` 指向待迁移的策略库。

```powershell
python tools/stage_strategy_migration.py --library "<待迁移工作树>/strategy_library" --profile "<发布配置名>"
python tools/stage_strategy_migration.py --library "<待迁移工作树>/strategy_library"
```

默认检查绑定 `strategy_library.generated` 的发布配置。输出目录按批次内容命名，含
`strategy_library/published/<名称>`、`rollback/<名称>` 和 `manifest.json`。
候选部署只覆盖清单中的 `ready` 目录，其他发布项沿用候选工作树中的原配置。存在受阻项时，
命令仍生成清单和通过校验的候选目录，并返回非零状态。

正式库的本地切换在 Web、日更和批量回测停止期间进行。切换前复核发布配置、源码哈希和当前 generation。
批次记录附带 `apply_publication_cutover.py`，使用 `check` 核对切换和回退文件，使用 `apply` 写入，使用 `rollback` 回退。
已在部署清单登记并且源码 SHA-256 匹配的策略可以迁移本地路径，沿用原登记的哈希。
便携 ZIP 继续使用管理员上传的安装校验。 [本地发布配置切换](../docs/validation/pydantic.md#本地发布配置切换)

## 本地策略发布到服务器

`tools/publish_strategy.py` 复用现有管理员上传和回测任务 API，将本地策略包发布到服务器。
服务器地址可通过 `--server` 或 `BACKTEST_SERVER_URL` 提供；管理令牌从 `WEB_ADMIN_TOKEN` 读取，
也可用 `--token-env` 指定其他环境变量名。令牌不会进入 ZIP、标准输出或 JSON 报告。

可直接传入统一库内的发布目录，例如 `--strategy-dir strategy_library/published/assess_20261123_001 --dry-run`。打包器从绑定的模块读取真实源码，在 ZIP 内生成自包含的安装包。也可以使用下列本地目录。

```text
my_alpha/
  strategy.py
  config.ini
  strategy_description.json
```

`config.ini` 的 `[strategy] module = strategy.py` 必须指向包内自包含 Python 模块；子目录使用 `/`，
例如 `src/strategy.py`，扩展名使用小写 `.py`。描述沿用服务器的 schema 和源码 SHA-256 绑定规则，改源后应先更新描述。
工具使用与服务器相同的静态安装和描述校验，不执行策略源码、不修改本地文件，也不生成或改写描述。
ZIP 只包含以上配置、描述及配置指向的一个源码文件；本地行情、`.env`、其他 Python 文件和回测结果不打包。
文件顺序、ZIP 时间戳和权限固定，同一输入生成相同的包摘要；校验和上传使用同一份文件快照。

```powershell
# 离线检查：无需服务器和令牌
python tools/publish_strategy.py --strategy-dir ./my_alpha --dry-run

$env:BACKTEST_SERVER_URL = "https://backtest.example.com"
$env:WEB_ADMIN_TOKEN = "<管理令牌>"

# 上传并提交回测，等待终态，保存发布报告
python tools/publish_strategy.py --strategy-dir ./my_alpha --backtest --wait --json-out output/publish/my_alpha.json

# 只上传；--name 可指定服务器上的策略标识
python tools/publish_strategy.py --strategy-dir ./my_alpha --name my_alpha_v2

# 明确覆盖同名策略；旧目录由服务器归档
python tools/publish_strategy.py --strategy-dir ./my_alpha --overwrite

# 根据报告中的 task_id 查询，或加 --wait 继续等待
$taskId = (Get-Content output/publish/my_alpha.json -Raw | ConvertFrom-Json).task_id
python tools/publish_strategy.py --task-id $taskId --wait
```

报告包含策略页面地址、包与源码摘要、上传结果，以及已知的任务编号、状态查询地址和任务进度。
收到任务编号后立即在 stderr 提示；使用 `--wait --json-out` 时先保存受理回执，结束或超时后再更新报告，
便于在本地进程意外退出后找回任务编号。stdout 始终只输出一份最终 JSON。
仅提交时的 `queued` / `running` 表示任务已受理；`completed` 才表示任务结束。回测失败或取消返回退出码 1，
等待超时返回 2 并保留任务编号；超时或 Ctrl+C 不取消服务器任务。单次请求超时、等待时长和轮询间隔
分别由 `--request-timeout`、`--wait-timeout`、`--poll-interval` 设置。上传和回测提交不会自动重试。

远程地址默认要求 HTTPS；本机 HTTP 可直接使用，受信任内网/VPN 可显式使用 `--allow-http`。
TLS 证书校验保持开启，携带管理令牌的请求不跟随重定向。服务器反代使用前缀路径时，`--server` 应包含该前缀。
上传和回测提交是两个独立步骤：提交失败时报告仍保留已成功的上传结果，后续可在服务器页面运行。

本工具保留现有执行准入。服务器维护自己的 Parquet 行情、兼容的 V1 运行环境和任务资源预算；
新上传源码须由服务器按现有规则使用隔离执行，或由部署方在可信清单登记。工具不会修改服务器清单或放宽权限。
协议和验证见 [验证合同](../docs/validation/pydantic.md#远程策略发布工具)。

## Panel 重建与更新

`tools/update_panel_online.py` 按交易日采集全市场股票日线，输出一个可变 Parquet 文件、
同目录的 `stock_basic.csv`、`trade_calendar.csv` 及 `.manifest.json`。
`--output` 默认是 `data/panel_cache/stock_daily.parquet`；实际维护路径应与运行配置的 `panel.path` 一致。
Web 维护台显式传入配置路径。冻结版本目录内带有 `READY.json` 的文件不可作为更新目标。

用户自行清空旧数据后全量重建；维护环境仅需显式提供 TuShare token：

```powershell
$env:TUSHARE_TOKEN = "..."
python tools/update_panel_online.py --mode full --start-date 20240101 --end-date 20251231 --output data/panel_cache/stock_daily.parquet --dry-run
python tools/update_panel_online.py --mode full --start-date 20240101 --end-date 20251231 --output data/panel_cache/stock_daily.parquet --workers auto --max-bucket-rows 200000 --verify --json-out output/tools/panel_full.json
```

`--dry-run` 在创建客户端和暂存目录之前返回计划，不需要 token、不请求供应商，也不发布行情。
完整构建的默认起点来自交易日历配置；示例日期应换成所需历史区间。结束日期不能在未来。
生产采集覆盖全市场，不能用 `--include` 或 `--stock-limit` 缩小下载集合。

### 模式与字段

- `--mode auto`：有输出文件时选择 incremental，无文件时选择 full。
- `--mode full`：重建所选日期范围，不将旧文件作为合并底稿。
- `--mode incremental`：读取已有文件与 manifest；未指定起点时默认复核最近 5 个开放交易日，
  可用 `--recheck-days` 调整。带入旧历史并合并新请求，不只追加最后日期之后的行。
- `--mode repair --fields adj_factor`：在已有键上修复指定原始字段。`--fields` 支持逗号分隔，
  可选项为 `pre_close,adj_factor,stock_name,up_limit,down_limit,net_mf_amount,float_share,total_share`；
  涨跌停价格必须成对指定。repair 不指定字段时重新采集所选范围的完整行情。

默认构建同时获取价格、前收盘价、复权因子、历史名称、官方涨跌停价、原始资金流与流通/总股本。
所有价格使用 `daily(trade_date=...)`；`--full-source daily` 仅保留为现有调用参数。
成交量在导入时由手乘 100 转成股，成交额为千元，资金流为万元，股本为万股。
这些是原始数据，指标、市值、排名与交易信号仍由策略独立计算。

### 断点、低内存与发布

接口响应及其哈希、字段、行数记录位于行情文件旁 `.<panel filename>.daily-staging/<protocol-id>/`。
该目录保存采集断点。需要腾出磁盘时，可在采集停止后将对应协议目录冷归档，恢复到原位置即可重用通过校验的响应。删除断点会让下一次全量更新重新请求缺少的历史响应。现有回测读取已发布的 Parquet 和 manifest。
full 重跑复用通过校验的历史响应；incremental 和 repair 会重新请求选中日期。
当日、未完成、损坏或日期不匹配的响应不能作为有效缓存复用。
历史日线空响应重试后失败，当日尚未就绪的行情保持待获取；接口权限错误直接报错。

接口断点仍按请求保留。合并暂存使用共享、有界 Arrow 缓冲追加分桶段，避免按每个日期反复新建小文件。
每段最多 1,048,576 行，row group 最多 65,536 行；超大桶分批拆到子桶的段文件，叶桶批量读取后只排序一次。
`--workers` 控制交易日任务并发，`--max-bucket-rows` 控制排序桶的物化行数；
`--merge-buffer-mb` 默认 64，控制全部桶共用的写缓冲预算（MiB），并非整个进程的 RSS 上限。
单个股票的新增历史仍超排序预算时拒绝构建。合并不在最终阶段一次性拼接全部日期数据。

增量和修复只对本次下载数据分桶排序。旧 Panel 按有序批次单遍读取，通过主键定位更新行，
并将新增有序键插入输出序列，旧行不重新排序或写回中间桶。指定字段修复仍保留旧键集合和未指定列。
最终输出仍为同一个 Parquet 文件，因此增量仍需顺序重写完整输出，但去掉了旧历史的重复分片、解码和排序。

证券主表刷新 L/D/P 状态，历史名称按证券身份和有效期对齐；不以最新主表名称代填历史。
重叠冲突区间保留价格并报告缺失，扩展接口缺值不清空已有有效值。
最新证券主表不等于历史 PIT 股票池，字段可下载也不等于已证明日内可见时点。

写出前执行字段、键、排序、必需数值与预算检查；`--verify` 额外复读候选文件。
供应商原始行情的 OHLC 高低价关系异常输出 `PANEL_DATA_WARN`，保留原值和行数，继续采集；
同时按发现记录追加 `<panel stem>.anomalies.csv`，并更新轻量的 `.anomalies.json` 摘要。
Web 维护台分页读取完整明细；报告在成功、失败或取消后保留，下一次实际采集开始时生成新报告。
重跑时从已复用的接口响应恢复本次异常记录，不仅保留控制台的少量样例；不额外扫描行情文件。
有成交记录的非正价格、非有限数值、无效日期及重复键仍会报错。采集完成不等于历史行情质量已验收。
同一目录的在线更新串行执行。发布前在隐藏目录保存旧 Parquet 和两个 CSV，优先使用硬链接。
依次替换两个 CSV 和 Parquet 后，以 manifest 的替换作为提交点。提交前发生异常时恢复旧文件。
进程在发布中被强制终止后，下一次实际更新会先检查恢复记录，按 manifest 确认已提交结果或复原旧文件。
接口断点保留供后续复用，不作为回测输入。`--progress-json` 提供阶段、完成量和日期进度，
`--quiet` 只隐藏普通控制台进度。

旧面板若未声明 `volume=share`，增量或修复会拒绝；按本次交付约定清空旧数据后重新 full 构建。
定向检查使用合成数据；真实全历史验证和旧数据迁移比对单独记录。
项目已移除数据库后端；`build_panel_parquet.py` 兼容入口调用同一在线日行情采集器。

## 统一行情原始资金流补列

`enrich-moneyflow` 是 `repair --fields net_mf_amount` 的别名：

```powershell
python tools/update_panel_online.py --mode enrich-moneyflow --start-date 20230101 --end-date 20251231 --output data/panel_cache/stock_daily.parquet --verify --json-out output/tools/moneyflow_enrichment.json
```

该模式在已有键上更新原始 `moneyflow.net_mf_amount`（万元）；未知值保持缺失，不作为零流入。
日期、断点、临时分片与发布行为见上文。股票主表和交易日历由当前维护流程刷新，
不再沿用旧 SQLite 补列器的 sidecar 身份保持或整包回滚说明。

## 原始流通股本

`enrich-float-share` 与 `enrich-total-share` 分别对应
`repair --fields float_share` 和 `repair --fields total_share`，来源为 `daily_basic`，单位均为万股。
指定字段修复应保留其他原始列；股本不允许负值，缺失不得填零，也不在供应层计算共享市值。

```powershell
python tools/update_panel_online.py --mode enrich-float-share --start-date 20230101 --end-date 20251231 --output data/panel_cache/stock_daily.parquet --verify
```

总规模与流通规模的定义、日内可用性和滞后要求见
[策略数据参考](../strategies/templates/reference/data.md)。完整字段与模式以命令的 `--help` 为准。

## 依赖图与通用入口

自动生成模块依赖图：

```powershell
python tools/generate_dependency_diagram.py
python tools/generate_dependency_diagram.py --check
python tools/generate_dependency_diagram.py --granularity module --mmd-out output/tools/dependency_graph_modules.mmd
python tools/generate_dependency_diagram.py --dot-out output/tools/dependency_graph.dot
```

默认生成 package 级 Mermaid 图 `docs/architecture/generated_dependency_graph.mmd` 和结构化
JSON `output/tools/dependency_graph.json`。仅供类型检查的导入在图中使用虚线，在 JSON 中记录到
`type_checking_only_edges`。`--check` 校验受版本控制的 Mermaid 图与当前静态导入图一致，
`--granularity module` 展开到单个模块。业务函数调用关系见 [架构图与调用图](../docs/architecture/DIAGRAMS.md)。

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
# 定期清理（7天+ 临时文件和 30天+ 日志，保留年龄/PIN/ACTIVE/链接保护）
.\tools\cleanup_cache.ps1                    # 预览
.\tools\cleanup_cache.ps1 -DryRun:$false     # 执行带保护的清理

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
- `tools/_support/validation/public_surface_metrics.py`：由 `audit_module_inventory.py` 使用，静态统计公共工具 CLI 和 Web route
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

- `python tools/build_native_stock_shift.py` 构建并逐位校验 Windows x64 的滞后、滚动均值和逐股收益 DLL。 [构建说明](../docs/parallelization.md#windows-原生滞后算子)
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
python tools/run_long_window_validation.py --case panel_real --start-date 20240101 --end-date 20251231 --stock-limit 500
python tools/audit_maintainability.py
python tools/audit_complexity.py
```


正式 panel-native 配对验收和论文实验 runner 已从当前源码退役。既有报告、输入快照和论文稿件仍作为
历史发布证据保存，但不能用当前 checkout 重新生成；新的性能检查统一使用 `perf_smoke.py`、
`hotpath_smoke.py` 和结构化 profile 工具。

CI 与发布 workflow 通过 `constraints-ci.txt` 固定依赖证据环境。普通用户安装仍使用 `requirements.txt`/`pyproject.toml` 的兼容下界；复现 CI 时追加 `-c constraints-ci.txt`。

## 数据

行情维护使用 `tools/update_panel_online.py`，通过显式配置的 TuShare token 按交易日采集全市场原始字段，
写出 Parquet、manifest、`stock_basic.csv` 和 `trade_calendar.csv`。项目不再安装 SQL 驱动或连接数据库。
`tools/build_panel_parquet.py` 是同一采集器的全量构建兼容入口，参数以在线采集器为准。

```powershell
$env:TUSHARE_TOKEN="token"        # 或 $env:TS_TOKEN="token"
python tools/update_panel_online.py --mode full --verify
python tools/update_panel_online.py --mode incremental --verify
python tools/data_quality_audit.py --target market-data-boundary
python tools/data_quality_audit.py --target panel-native-storage
python tools/data_quality_audit.py --target panel-manifest --input data/panel_cache/stock_daily.parquet
```

模式、字段来源、断点和发布边界见[Panel 重建与更新](#panel-重建与更新)。
单股附加字段配置为 `[panel] daily_fields` 或 `PRICE_PANEL_DAILY_FIELDS`。
`tools/update_data.py`、`tools/build_summary_table.py` 及数据库配置已退役；现有机器上的数据库服务和数据由用户自行管理。
正式研究或 benchmark 输入须另行使用 `manage_panel_snapshots.py freeze` 固化。
在线入口要求显式 token，不读写用户目录 `tk.csv`，凭据不应提交到 Git。

## 策略

作者工作流、命令、完整能力和反馈规则统一见 [策略作者入口](../strategies/templates/README.md)。
按能力查阅该目录的 reference；本页保留工具职责索引。真实模型工程验收见
[作者验证边界](../strategies/templates/reference/validation.md)。

- `tools/authoring_capability_eval.py`：显式模型编码工程验收，生成与审核执行分阶段；不进入普通迭代前置步骤。
- `tools/_support/strategies/authoring_model_probe.py`：有时限的结构化模型请求，只保存回答，不执行源码。

- `tools/codex_strategy.py`：Codex 的字段/能力查询、中性 scaffold、默认 draft 诊断、backtest /
  validate 主入口；动态 target weight 用 `--target-weight-curve` 输出账户曲线，或用
  `--target-weight-assess` 基于实际 broker 账本做评估。两个 flag 共享 after-close/next-open/T+1 合同且互斥；
  promotion 时显式启用严格 profile。worker 使用独立 `python -I` 进程和超时。
- `tools/codex_campaign.py`：计算 sealed protocol 语义 hash、预注册候选预算、查询状态和冻结 shortlist。
- `tools/agent_strategy_backtest.py`：单候选 runner 的兼容脚本，委托给 `app.agent_backtest_service`。
  CLI 与 Web 的可信回测通过 `app.authoring_worker` 启动同一可安装 worker。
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
- `tools/multi_strategy_backtest.py`：有界常驻 worker 执行独立策略，复用只读行情；`--timeout-sec` 默认
  1800 秒，0 为显式关闭。增量 SQLite 账本、摘要 CSV 和固定大小 checkpoint 支持 `--resume`；
  `--keep-artifacts` 显式保留明细，`--worker-max-jobs` 与 `--worker-memory-mb` 控制 worker 生命周期和预算。
- `tools/eswa_protocol_audit.py`：检查 ESWA pilot/formal protocol 的字段、输入 hash、PIT snapshot、
  objectives、replicates 和 primary budget；formal protocol 的关键输入缺失时 fail closed。
- `tools/eswa_experiment_runner.py`：按固定 candidate-evaluation budget 执行 one-shot、iterative、
  random 或 external JSON operator，并写出 budget curve、trajectory 和 run summary。
- `tools/eswa_freeze.py`：绑定 protocol、源码、数据和 universe identity，完成一次性候选 freeze 和 OOS claim。
- `tools/eswa_result_extract.py`：从 append-only budget/trajectory 产物提取配对比较、bootstrap 和多重比较校正结果。
- `tools/check_topn_slice.py`：检查指定交易日 TopN 切片；默认按确定性顺序查找 `SIGNAL_DATA_DIR`、主流程、compare 结果、`output/agent_strategy_runs/*/runtime/signal_data` 及 `output/tools/*/current/strategies/*` 的多策略产物；`--json-out` 记录 schema、目标日期/TopN、resolved 输入路径、输入 SHA256/大小、行数和 preview。

正式研究命令与条件见 [正式工作流](../docs/agent/CODEX_ONLY_WORKFLOW.md)；其流程不混入普通策略生产。


## 当前版本论文研究

本轮入口为 [`current_q2/README.md`](../research/papers/paper_submission/current_q2/README.md)。
`paper_q2_study/` 保留冻结、独立盲评、串行评价、同账户语义性能比较、统计复算和稿件生成脚本。
它只写本轮独立研究目录，不修改生产策略、历史绩效或性能基线。完整命令和排除记录见研究入口。
`analyze_formal.py` 要求完整候选漏斗，`build_manuscript_assets.py` 要求正式性能系列全部通过精确比较；
缺失或无效测量不能通过补零生成论文表格。
大修派生分析用 `python research/paper_q2_study/revise.py`，数值表/图用
`python research/paper_q2_study/build_revision_assets.py`，审稿包用 `build_review_bundle.py`。
完整标签影响与成本比值审计用 `semantic_audit.py`、`semantic_statistics.py`；新候选系列由
`replication_run.py generate|judge|outcomes` 顺序执行。`analyze_replication.py lock` 在新回测前登记分析身份，
`audit` 校核冻结核心与输入，`analyze` 采集完整观测并统计，`recompute --input ... --output ...`
仅用派生观测复算。恢复中断必须有审计记录，未知耗时不补零，失败候选不替换。
新队列完整本地审计包由 `python research/paper_q2_study/build_replication_bundle.py` 生成；
其中 `python reproduce.py` 还会从派生成交账本重建旧标签，该包含真实成交价格，对外共享范围待授权文件确认。
11 月研究归档由 `python research/paper_q2_study/build_statistical_bundle.py` 生成精简统计层；
解压后运行 `python reproduce_statistical.py`，核对身份并复算原始分析、新复验、补充诊断及派生周期收益的标签投影。
它不读取原始行情或真实成交价账本，不重复成交到周期的重建，也不因此获得新的共享许可。
`presubmission_analysis.py` 仅复用冻结观测做选择约束和计时诊断；`build_presubmission_assets.py`
将其转成表格和按数值坐标绘制的成本/预算图，不新增候选或模型/金融评价。
主稿整合图表由 `python research/paper_q2_study/build_replication_assets.py` 从冻结数据生成，之后运行
`render_manuscript.py`。渲染目录按 PDF 身份分开，避免旧版本页面混入新版本的逐页检查。
`revision_account_checks.py` 保留冻结核心的六个合成账户样例。已完成的 pilot 准备、预热补正和特定
次序/垃圾回收诊断从工具树移除，原始结果与冻结数值分析源码继续保留；历史脚本从 Git 取回。
当前正式重放、审计、统计复算、稿件和审稿包入口仍按研究目录维护。

12 月 1 日 JSS 稿的实际截止时间试验使用 `python -m tools.paper_q2_study.deadline_trial freeze` 登记实现与协议，再用同一模块的 `run` 执行 18 个配对计时组次。已完成的组次保留记录。审稿统计附件由 `python -m tools.paper_q2_study.build_jss_materials` 生成，解压并运行 `python reproduce.py` 后可取得数值结果。主要范围和重建论文补充表格的命令见[论文工作线](../research/papers/paper_submission/current_q2/README.md)。
