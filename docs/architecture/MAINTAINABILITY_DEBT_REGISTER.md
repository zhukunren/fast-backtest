# Maintainability Debt Register

Status: active
Policy updated: 2026-10-18

本登记保存当前维护性政策、历史基线、下一优先级和重开规则。当前结构事实
见 `CURRENT_ARCHITECTURE.md`，最终证据恢复协议见
`V1_DEBT_ARCHITECTURE_CLOSEOUT_2026-07-25.md`。

## 当前规则

| 指标 | 当前预算 | 规则 |
| --- | ---: | --- |
| 超过 1200 行的受控 Python 文件 | 0 | 普通框架硬红线；不含 Codex 策略生产面 |
| 圈复杂度超过 30 的受控函数 | 0 | 普通框架硬红线；不含 Codex 策略生产面 |
| 500 行存量 | 以 `tools/audit_maintainability.py` 的 `LARGE_FILE_*_BUDGET` 为参考 | 超过参考值只告警；改善不要求更新预算；不含 Codex 策略生产面；排版减少不代表复杂度下降 |
| 复杂度 15 存量 | 以 `tools/audit_complexity.py` 的 `ADVISORY_*_BUDGET` 为参考 | 超过参考值只告警；改善不要求更新预算；不含 Codex 策略生产面 |
| `legacy + curve` 本地运行时模块数 | 以 `tests/architecture/test_runtime_import_footprint.py::LEGACY_RUNTIME_MODULE_BUDGET` 为准 | 模块迁移依据与预算在测试中维护；`assessment_projection` 保持惰性；上限只能下降，可选模式 denylist 为零例外 |

2026-10-18 起，维护性总量用于审查趋势，不再要求与历史数字精确相等。硬限违规仍失败；
已消除的历史例外只保留在报告中提醒清理。模块、工具、测试和公共入口数量由 inventory 审计
实时统计，配置保留职责和路径清单，不手工维护数字副本。下列工作包中的精确棘轮均为历史执行记录，
不覆盖本节现行规则。覆盖率、导入隔离、金融正确性、安全和性能门槛保持原合同。

## 历史基线

500 行存量、复杂度热点数和最大值由 `WP-00` 在 clean commit
`3298a3bc7b62ea75ade5d3bd8ad1187976ff1a08` 上重新验证。主证据为
`output/tools/full_quality_gate/v1-debt-baseline-3298a3b.json`：`1534 passed`、combined
coverage `76.59%`、`identity_stable=true`；维护性和复杂度结构化证据位于同目录的
`v1-debt-maintainability-3298a3b.json` 与 `v1-debt-complexity-3298a3b.json`。复杂度 excess
在 `WP-10` 将 batch shared-cache cleanup 分支收口到 owner 后降至 `214`；`WP-13` 将重复的
logger cleanup 和 runtime-flags snapshot scope 下沉到共享基础设施后，500 行存量总行数降至
`53,049`；`WP-20` 将 `web/exports/holdings.py` 拆为三个低于 500 行的职责模块后，存量降至
`67` 个 / `51,948` 行；`WP-21` 将 `web/library_insights.py` 拆为四个低于 500 行的职责
模块后，存量降至 `66` 个 / `50,919` 行。对应 clean SHA 和验证证据由 Git 历史保存。
`WP-22` 将 `src/app/run_protocol_artifacts.py` 拆为四个协议实现模块和稳定编排入口后，存量降至
`65` 个 / `49,998` 行；`WP-23` 将 `data/market_data.py` 收口为低于 500 行的 facade 后，
存量降至 `64` 个 / `49,035` 行。对应 clean SHA 和验证证据由 Git 历史保存。上述工作包当时按
逐提交精确棘轮执行；当前维护规则以上方“当前规则”为准。

2026-09-05 完成本轮结构债和技术债治理：将高体积契约测试按 authoring/lazy、precheck 和 execution
边界拆分，保持测试数量和行为不变；将 `data.catalog_paths` 的 sidecar manifest 读取、记录校验和
hash 校验，以及 `web.library.curves` 的 benchmark source 选择拆为独立职责；修正 full gate 的
progressive/contract Mypy 配置路径。最终受控存量收紧为 large files `25` / `17,068` 行，复杂度
advisory `24` / excess `69` / max `22`，oversize 和 hard hotspot 均为 `0`。本轮没有提高预算、
缩小审计范围、复制生产实现或降低 Codex 策略能力；module inventory 为 `324` 个 Python 文件、
`285` 个 root tests、`39` 个 Web tests，依赖图为 `653` modules / `1,831` edges / `0` cycles。
代码阶段与最终证据均绑定 clean candidate；当时残余 500 行/复杂度 advisory 存量按只能下降
规则治理，该历史结果不作为当前结果不漂移或性能不下降的豁免。

2026-09-06 完成单次回测多核 DAG 重构的结构收口：新增 stock/date/date-group/row wave
runtime、typed FeatureGraph/native kernel 合同、PanelView 和分区合并校验；将顺序状态机保留为
按交易日提交的 cash/position/risk/NAV owner。随后完成导入所有权收口，最终受控存量收紧为 large
files `23` / `15,721` 行，复杂度 advisory 保持 `24` / excess `69` / max `22`，hard hotspot 为 `0`；
legacy+curve footprint 为 `130` 个模块，模块清单为 `971` 个 Python 文件、`326` 个 root tests、
`39` 个 Web tests，策略 owner 为 `75`（其中 Web `27`）。27 个 Web owner 的 financial digest 与
基线 exact 一致，真实大 Panel 的 paired wall/RSS/working-set/USS 也未退化，作为本次重构的验收证据。

`WP-30` 将 `build_trades_result_from_signals` 从 C901 `29` 收口为 54 行的四阶段编排，
复杂度存量同步降至 `40` 个 / excess `200` / max `29`；trade-ops 文件保持低于 500 行，
未以复杂度改善换取文件债务回升。

`WP-31` 将 `build_slot_broker_risk_fills` 迁入延迟加载的专用模块并收口状态迁移，
原 facade 降至 213 行、实现模块保持 498 行；500 行存量降至 `63` 个 / `48,501` 行，
复杂度存量降至 `39` 个 / excess `188` / max `29`，默认运行时模块数仍为 `117`。

`WP-32` 将 batch request、price source、market rank、execution 和 collection 收口为 typed
orchestration state，目标顶层降至 25 行；重复 BatchPlan 构建合并为一次，500 行存量进一步
降至 `63` 个 / `48,469` 行，复杂度降至 `38` 个 / excess `177` / max `29`。

`WP-33` 以 typed allocation inputs/state/diagnostics 取代闭包和 nonlocal 计数，目标顶层降至
24 行；allocator 从 1,100 行降至 1,044 行，复杂度降至 `37` 个 / excess `164` / max `29`，
Phase 3 四个目标函数全部退出 advisory 热点。

`WP-40` 建立六组 coverage 清单；当前 331 个 tracked 或未忽略 untracked 产品 Python 文件归为
299 个六组成员和 32 个具名排除项；最终 fresh overall combined 实测为
`32,257 / 42,323 = 76.22%`，活动 floor 按原始计数向下截断为 `76.21%`，
下一目标保持 80%。六组 combined floor 分别为 contracts `73.46%`、data/cache `77.86%`、
execution/netvalue/trading `80.98%`、orchestration/allocation `80.75%`、strategies runtime/static
`47.86%`、Web backend `76.28%`。15 个代表文件进入不含 `ignore_errors`/批量 `type: ignore`
的渐进 Mypy；500 行、复杂度和运行时模块棘轮均未变化。

正式 coverage 对账时，manifest 中的 overall/六组 statement、branch、combined floor 必须与
`tools/_support/validation/coverage_grouping.py` 的独立 V1 精确合同逐项一致。普通产品改动不主动调整这两处；专门治理时
必须成对修改，不能单独降低 JSON、保留旧合同或把 floor 置零。

`WP-41` 将 7 个重叠 Web 策略的所有权固定到根 `strategy_library`，以 LF-normalized SHA-256
manifest、只读 CI check、全条目预检、原子替换和失败逆序回滚消除人工双改。6 个 generated
source/snapshot 保持原样，`codex_focus_medium_frontier_ge2` Web 快照同步到 builtin canonical
source；5 个 Web-only 策略与 admin uploads 明确不受管理。发布器为 491 行，500 行、复杂度和
运行时模块棘轮均未变化。

`WP-42` 的 Agent/OpenClaw/MCP 兼容入口已在本轮破坏性清债中删除；旧 CLI、tool、workflow、HTTP
route、协议文档和专用合同测试不再属于活动源码面。研究注册表直接归属 `core.research.experiments`，
不再通过 integration wrapper 暴露第二套实现。

`WP-43` 为 immutable full-gate 报告增加 opt-in `--require-topn-slice` 校验；启用后缺失
`topn_slice` 的报告不能成为证据。`grouped_coverage_audit`、`v1_progressive_type_check` 和
canonical Web source 合同已由 workspace tests 覆盖，不重复执行第二套发布门禁。最终候选仍必须满足
同一 full SHA、起止 clean、identity stable、Web build 与成对 TopN gate/report 校验。validator
还会严格核对 canonical step 顺序、command、cwd 和整数返回码；portable schema-v2 报告以
Python 可执行文件摘要、`gate-tmp://` 和 `repo://` 消除宿主路径，TopN summary 必须绑定固定日期、
top、输入引用、SHA-256、字节数、行数和 preview；只有 `rows >= top` 的 `topn_slice_ok` 完整证据可
通过，零行与不足 top 分别返回 `topn_slice_missing`、`topn_slice_incomplete` 并非零退出。

full-gate 的运行时身份与工作树哈希、TopN summary 输出职责下沉到专用模块后，编排入口退出
500 行集合；当时工作树的 500 行存量同步收紧至 `61` 个 / `47,204` 行。复杂度当时实测为
`36` 个 / excess `161` / max `29`，工具与本表保持同一精确棘轮。

最终门禁首次执行暴露 `src/core/runtime/metadata.py` Git porcelain 状态分支依赖 dirty/clean 套件顺序；
确定性覆盖 `??`、staged、unstaged 和 `MM` 后，本轮 fresh coverage 将精确 floor 收紧为：
overall `79.88 / 65.75 / 76.21`，contracts `77.33 / 61.93 / 73.46`，data/cache
`81.12 / 68.71 / 77.86`，execution/netvalue/trading `85.74 / 67.36 / 80.98`，
orchestration/allocation `85.11 / 68.28 / 80.75`，strategies runtime/static
`45.66 / 54.76 / 47.86`，Web backend `80.01 / 66.25 / 76.28`；未降低任何门槛。

2026-07-27 的 QI-40 将 Web 请求/路由职责、固定调仓合同、配置校验和行情 panel 过滤解析器
收口到各自 owner，并采用 `tools/_support/validation/maintainability_scope.py` 统一两个审计器的范围。当前受控存量为
`49` 个 / `38,406` 行，复杂度为 `31` 个 / excess `135` / max `29`，硬热点仍为 `0 / 0`。
本轮按 `tools/_support/validation/maintainability_scope.py` 将 Codex 策略生产面从 size/complexity 棘轮中显式移除；
豁免只覆盖模板、authoring、策略静态检查、具体策略、canonical Codex 策略工具及其专项测试，
不覆盖普通策略运行框架或共享 helper。该范围仍接受源码安全、因果性、schema、信号、coverage、
性能和研究治理门禁。

具体策略实现明确不属于体积债务：`strategy_library/{builtin,custom,generated,validated}/**` 和
`strategy_library/published/**/strategy.py` 不受行数、圈复杂度、函数/指标复杂度或公共 helper 提取要求
限制。`strategies/` 的普通运行框架与 loader、`strategy_library/_timing_helpers.py` 以及未明确列入
策略生产面的服务/协议测试继续受本棘轮约束；模板、authoring、策略静态检查与 generated validation
专项测试只豁免 size/complexity。策略源码安全、
因果性、schema、信号、运行时合同和 coverage 不因该政策豁免。

同日 fresh full coverage 为 `2266 passed`；产品清单为 `339 tracked / 306 grouped / 33 exclusions`。
overall 原始计数为 statement `26739/31711`、branch `7728/10996`、combined `34467/42707`，floor
收紧至 `84.32 / 70.28 / 80.70`。六组 floor 依次为 contracts
`84.91 / 72.26 / 81.76`、data/cache `86.18 / 75.90 / 83.51`、execution
`87.33 / 70.00 / 82.84`、orchestration `86.84 / 70.59 / 82.63`、strategies
`68.33 / 61.35 / 66.67`、Web `81.71 / 68.71 / 78.24`；均由同一 coverage JSON 的原始
statement/branch 计数向下截断，未降低任何旧门槛。

2026-08-07 的 V1 质量整改完成以下存量债务：逐项清除 V1 Ruff 与三套 Mypy 门禁错误；为 PIT、目标
权重、策略行为因果性、公共交易段和不完整 OHLCV 增加直接契约测试；以
`data.incomplete_ohlcv` 收口三处不完整必需 OHLCV 处理，并把确定性诊断写入 DataFrame attrs、日志和
panel manifest；强制 TopN 行数完整；Web development 固定关闭 reloader，production 线程数通过
`WEB_THREADS` 在 1 至 64 间显式配置，默认 4。
benchmark 财务摘要和 Web 健康回归拆分后，旧基线曾为 `40 / 32,275`，复杂度为
`29 / excess 97 / max 23`，硬红线仍为零。

2026-08-20 的完整工作区清债在不扩大 scope 或豁免的前提下重新计算当前精确基线：交易与持仓
摘要投影、Web 缓存发布、artifact generation prune、benchmark 输入、output GC 与 generation 管理测试
迁入独立的低于 500 行 owner 后，随后删除 Agent/OpenClaw/MCP 及 src/backtest/tools 兼容面，500 行存量降至
`48 / 36,603`，复杂度 15 存量降至 `40 / excess 139 / max 26`，硬红线仍为零。
严格净值 generation 合同的日期/序列校验拆成独立 owner，直接减少复杂度存量；删除公共包、Web facade、
旧 reader 与策略语义描述路径后，受控文件集合只允许继续下降。该基线不是兼容容错，后续提交不得提高
任一数值，且 Codex 策略生产豁免仍仅由 scope 明确列出的路径决定；刷新时必须同步本登记、工具常量和
可复现审计输出。

同日完成旧策略能力的破坏性迁移收口：活动清单为 `69` 个运行模块（`67 panel / 1 single /
1 fixed_rebalance`）和 `27` 个 Web 策略；删除 `_add_features()`、
`_add_market_source_features()` 兼容别名及信号阶段特征回退，明确股票内 feature、框架 market
rank/aggregate/cross-section、raw signal 三阶段所有权。策略不再自行写最终信号、next-open 或
`next_up_limit_ok`。静态 retirement gate 和逐策略顺序/隔离/prefix-causality 测试锁定该合同；有效
本地数据窗口的真实 Web 执行结果为 `21 completed / 0 failed / 0 config_failed`。

2026-08-28 继续删除配置/行情/Panel/Web task 兼容转发与旧 Web URL，`full_quality_gate` 的命令计划、
Flask 页面/策略/运维/启动编排以及 allocator 选样和 broker 买单准备进入独立 owner。`web/server.py`
降为 composition root，allocator 的 17/18 复杂度热点退出清单，broker `buy()` 退出低阈值诊断；精确棘轮
收紧为 `48 / 36,089` 与 `38 / excess 134 / max 26`，硬红线仍为零。

2026-08-29 将 Web 净值 artifact 的日期、对齐和数值归一化收口到
`web.cache.contracts.normalize_net_value_payload`。发布器继续使用 raising validator，
读取器改用同一实现并在无效输入时 fail closed，消除了两套规则对可选序列 `null` 的分歧；500 行存量
在该阶段保持 `48 / 36,088`，复杂度棘轮收紧为 `37 / excess 125 / max 26`，硬红线仍为零。新增合同测试
覆盖读取/发布边界的一致拒绝行为。

同日随后将 `web.domains.library.catalog.py` 的策略条目、排序、筛选器、概览和评估投影迁入
`web.library.catalog_entry.py` 与 `web.library.catalog_views.py`；入口降至 235 行，单一职责
facade 保留缓存和 detail 读取。500 行存量进一步收紧为 `47 / 35,349`，复杂度保持
`37 / excess 125 / max 26`，并由 catalog/持久化回归覆盖行为等价性。

以下 WP-44 数据库维护拆分是历史证据记录。2026-11-10 后对应入口及残留 client/gap 工具已退役，
当前行情维护归 `tools/update_panel_online.py`；下述路径、行数和阶段状态不作为当前实现清单。

同日完成 WP-44 第一阶段：将 SQL/schema policy、upsert、连接池和 MySQL preflight 迁入
`tools/_support/update_data_storage.py`，`tools/update_data.py` 降至 877 行，storage owner 为 427 行；
500 行存量总行数收紧为 `47 / 35,105`，复杂度保持 `37 / excess 125 / max 26`。入口仍通过
`update_data_runner.bind_runtime` 暴露旧变量，runner 的 token/config 与缺口编排拆分留待 WP-44
后续阶段，不能把本阶段当作全量完成。

同日完成 WP-44 第二阶段：将缺口扫描、增量起点和回补确认迁入
`tools/_support/update_data_gaps.py`，并以 `GapRuntime` 显式声明数据库、交易日历、停牌查询和日志依赖；
`tools/_support/update_data_runner.py` 降至 781 行，gap owner 为 227 行，500 行存量进一步收紧为
`47 / 34,997`，复杂度保持 `37 / excess 125 / max 26`。旧 `bind_runtime` 仍是待治理边界，
token/config 与批量编排尚未迁移，WP-44 继续保持未完成状态。

同日完成 WP-44 第三阶段：将 TuShare token pool、限流冷却、API dispatch、重试和区间拆分迁入
`tools/_support/update_data_client.py` 的 `ClientRuntime`；`tools/update_data.py` 降至 678 行，client owner
为 462 行，500 行存量收紧为 `47 / 34,798`，复杂度保持 `37 / excess 125 / max 26`。入口旧函数
签名仍由适配层保留，`update_data_runner.bind_runtime` 和批量 CLI 状态尚未删除，WP-44 仍未完成。

同日完成 WP-44 第四阶段并关闭工作包：`tools/_support/update_data_runtime.py` 以单一 typed `UpdateRuntime`
取代 runner 内 40 个复制 globals、`bind_runtime` 和反向回写函数；CLI 覆盖直接更新 runtime 并显式
publish 到入口 owner。`tools/_support/update_data_runner.py` 为 767 行、runtime owner 为 126 行，500 行存量
收紧为 `47 / 34,785`，复杂度保持 `37 / excess 125 / max 26`。数据更新 19 项聚焦回归、五个 owner
渐进 Mypy、`2322 passed / 2 skipped / 62 deselected` 主测试、Web 382 项和 quick required gate 均通过；
手动 TopN 仍因缺少 `merged_signals.csv` 输入而未执行，不影响本工作包的数据更新行为等价结论。

同日开始 WP-45 第一阶段：`src/backtest/broker/execution_contracts.py` 以 `PriceMeta` 与
`BrokerExecutionState` Protocol 声明共享行情和执行状态，`entry_execution.py` / `exit_execution.py`
分别拥有买卖预检、预算/数量准备、pending exit 迁移与 `SimpleBroker` 成交提交；稳定
`run_broker_portfolio` facade 和 open/close 执行顺序不变。`src/backtest/broker/runner.py` 从 1,071 行降至
474 行，三个新 owner 均低于 500 行；500 行存量收紧为 `46 / 33,714`，复杂度保持
`37 / excess 125 / max 26`。owner 合同 8 项、broker/allocation/netvalue/financial-digest 固定合同
285 项、渐进 Mypy 18 文件、`2331 passed / 2 skipped / 62 deselected` 主测试、Web 382 项、offline、
perf/hotpath quick 与 quick required gate 均通过。固定 TopN 因五个标准位置均缺少
`merged_signals.csv` 而保留为输入阻塞；本阶段不治理 allocator、风险 overlay 和结果投影，不能标记
WP-45 关闭，也不能把离线 fixture 解释为真实券商成交或容量证据。

2026-08-30 继续 WP-45 allocation 状态迁移阶段：`src/backtest/allocation/transition.py` 的 typed
`AllocationTransitionOwner` 整体接管候选消费/递延、可分配约束、segment 写入、空 slot 滚动、
round-robin cursor 和单交易日迁移；`allocator.py` 不保留转发 wrapper，继续拥有输入/行情准备、状态
初始化、进度编排与结果投影。`allocator.py` 从 987 行降至 586 行，transition owner 为 481 行；500 行
存量总行数进一步收紧为 `46 / 33,313`，复杂度保持 `37 / excess 125 / max 26`。为保持现行
`legacy + curve` runtime footprint 门禁不回升，71 行的 `src/backtest/ledger_rejections.py` 薄模块退役，
确定性 rejection 合并归入已加载的 `backtest.result.contracts` owner。owner 直接合同 5 项、
allocation/slot/netvalue 固定合同 215 项、严格 Mypy 15 文件、渐进 Mypy 19 文件、
`2338 passed / 2 skipped / 62 deselected` 主测试、Web 382 项、offline、perf/hotpath quick 和 quick
required gate 均通过。`verify_changed.py --execute` 的自动步骤全部通过，固定 TopN 仍因五个标准位置
缺少 `merged_signals.csv` 而保留为人工输入阻塞。WP-45 仍未关闭。

随后将 trade-day runtime、约束/分组诊断和最终 frame/result 投影收口到 `state.py` 的 typed
`AllocationResultProjector`；`allocator.py` 不保留日志或结果 wrapper。最终 `allocator.py` 为 490 行、
`state.py` 为 479 行、`transition.py` 为 481 行，三个 allocation 实现文件均退出 500 行清单；精确棘轮
进一步收紧为 `45 / 32,727`，复杂度仍为 `37 / excess 125 / max 26`。allocation owner 直接合同增至
6 项、allocator 聚焦回归增至 45 项；严格 Mypy 15 文件、渐进 Mypy 19 文件、
`2339 passed / 2 skipped / 62 deselected` 主测试、Web 382 项、offline、perf/hotpath quick 和 quick
required gate 均通过。`verify_changed.py --execute` 自动步骤全部通过，TopN 仍是同一输入阻塞。
WP-45 后续只剩输入/行情准备的进一步所有权收口，以及 direct broker 风险诊断/结果投影；本阶段仍不
构成 WP-45 关闭。

2026-08-30 完成 WP-45 direct broker 风险/结果阶段：`risk_portfolio_overlay.py` 以
`RiskOverlayResult` 明确风险调整后的 equity、strategy/risk fills、rejections 和 snapshots，
`src/backtest/broker/result.py` 的 `BrokerResultProjector` 统一空结果、orders/fills/NAV 构造与风险投影；
`runner.py` 降至 416 行并只保留日循环和 facade。旧 tuple 解包通过显式迭代协议保持兼容，未改变风险账本、
现金、fills 或净值字段。风险 projector 直接合同 4 项、broker 风险/成本/生命周期回归 76 项、
严格 Mypy 15 文件和渐进 Mypy 21 文件通过；最终主项目 `2345 passed / 2 skipped / 62 deselected`、
Web 382 项、offline、perf/hotpath quick 和 quick required gate 均通过。维护性仍为
`45 / 32,727`，复杂度仍为 `37 / excess 125 / max 26`。WP-45 的代码职责已完成，固定 TopN 已由
真实 generated 策略 artifact 通过；正式关闭仍需 canonical financial digest 和性能证据。

同日完成 TopN 输入补齐：`strategy_library.generated.wp45_weekly_momentum_topn` 以完整 Parquet
panel、20 日股票内动量和周频买卖意图生成 `2025-01-01..2025-05-30` 回测产物；有效运行的
`summary.json` 位于 `output/agent_strategy_runs/wp45_weekly_momentum_topn_20250516/`，
`signal_stock_count=1902`、`final_net_value=1.13312326368376`、`max_drawdown=0.21534723693195737`。
`ArtifactPolicy.FULL` 物化的 `merged_signals.csv` 已复制到标准
`output/pipeline/signal_data/merged_signals.csv`，SHA-256 为
`d015323c334de691f901ae4a77a1d398ca6ad67bf715c63d59611fc6297d826f`；
`python tools/check_topn_slice.py --date 2025-05-16 --top 10` 返回 `topn_slice_ok`、`rows=10`。
该策略为 draft/advisory 证据，不代表 promotion、真实容量或生产收益认证。

TopN 修复后的 `python tools/full_quality_gate.py --profile quick` 已完整通过：release/dependency、边界、
authoring（`264 passed, 2 skipped`）、Ruff、offline、维护性/复杂度和 Web（`382 passed`）均为通过状态；
`test_web_strategy_panel_migration.py` 已按新增 generated panel owner 更新为 75 个源码所有者并通过。

2026-08-31 开始 WP-46 panel/诊断投影阶段：新增 `data/panel_contract.py` 的 typed
`PanelContract`，单一拥有请求列/股票代码规范化、stock/date 主键排序唯一性、OHLCV 数值与不完整行
策略、Parquet manifest fail-closed 校验；`data/market_panel.py` 降为 Parquet IO、过滤和 preload
编排 facade，保留既有私有测试符号与公共 `PanelPreloadResult` 身份。新增 owner 合同测试覆盖 panel
identity、排序、别名、OHLCV 诊断、manifest 拒绝和日期过滤。定向 panel 回归 `40 passed`，渐进 Mypy
扩展至 23 个文件并通过，Ruff 通过。随后新增 `src/backtest/reporting/diagnostic_projection.py`，单一拥有
权益指标、交易/成交摘要、槽位与交易集中度、成交量集中度和多起始点窗口摘要；`diagnostics.py`
只保留问题判定、execution 解包和公共报告编排，新增 projection owner 合同测试且既有报告结果不变。
维护性精确棘轮收紧至 `43 / 30,947`，复杂度保持 `37 / excess 125 / max 26`，硬热点仍为零。
随后把 broker fills 的输入校验、现金流规范化、部分成交重建和实际交易段投影迁入
`src/backtest/evaluation/assess_broker_projection.py`，`assess.py` 降为风险权重与摘要聚合 facade；新增
owner identity/去重合同测试，既有 broker/assess 回归保持通过。WP-46 的 orchestration owner、正式配对
性能 A/B 和 WP-45 正式关闭条件仍未完成。

同日完成 WP-47 的两个最小 owner：`web/library/metadata_contract.py` 单一拥有本地源码 identity、
目录边界、描述 manifest schema/hash 的 fail-closed 校验，`web/library_runtime_batch.py` 单一拥有批量
回测的日期预检、progress lease、stock-basic scope、worker 收尾和失败状态发布；
`library_metadata.py` 与 `library_runtime.py` 只保留目录/单策略 facade 和显式 callback 接线。
新增 metadata/runtime owner 合同测试，既有 catalog、detail、health、缓存 generation 和 Web 回归保持
原有 API/语义。渐进 Mypy 清单扩展至 28 个文件，维护性基线收紧为 `41 / 29,614`，复杂度 excess
收紧为 `122`（hotspots `37`、max `26`），硬热点仍为零。WP-47 的实现与本地回归已完成；正式发布
证据和跨进程部署隔离仍不属于本轮关闭条件。

2026-11-06 退役上述旧顺序线程链，批量提交与资源调度统一由 `web.library.queue_runtime` 所有，
股票基础数据 scope 由独立 worker 所有；有效回归迁到现用队列，单策略执行与失败发布继续由 `web.library.runtime` 所有。

2026-09-01 完成 WP-48 的测试与研究工具收口：保留 Web runtime 的聚焦测试，移除已完成发布流程的
论文实验、D4 和 panel-native 配对 runner 及其专用测试；历史报告继续由 `output/` 或外部 release
归档保存，当前源码不再维护第二套重放链。研究工具删除后应重新运行维护性和复杂度审计，不能用删除
测试来掩盖产品代码债务。

同日继续 WP-48：将 `tests/test_slot_broker_shadow_ledger.py` 按交易现金/成本/轮换/权益、quote/可交易性/
数量约束和 fills/snapshot/day-context/执行行/状态 mutation 三类合同拆为
`test_slot_broker_shadow_ledger_accounting.py`、`test_slot_broker_shadow_ledger_tradability.py` 和
`test_slot_broker_shadow_ledger_primitives.py`；仅把跨 owner 的 primitive day/state 测试 fixture 下沉到
`tests.support.slot_broker`，未复制生产实现、未增加兼容 wrapper，原 48 个测试项和交易语义保持不变。
三个新文件均低于 500 行，维护性精确棘轮收紧为 `38 / 26,403`；复杂度保持
`37 / excess 121 / max 26`，硬热点仍为零。WP-48 仍不标记为正式关闭。

2026-08-31 完成 WP-46 orchestration owner 阶段：新增 `src/backtest/orchestration/mode_runners.py`，由
`run_single`、`run_curve`、`run_assess` 和 `run_fixed_rebalance` 分别拥有四种模式的决策构造、engine
执行和结果投影；`runner.py` 保留模式路由、共享 panel/decision/engine request、生命周期和稳定
`run_backtest` facade。既有 `run_modes`、assess、TopN、artifact policy 和 fixed-rebalance 回归保持行为
等价，模式 owner 纳入渐进 Mypy；同时移除不再独立使用的 `src/backtest/orchestration/timing.py`，由 mode
owner 复用 `StageTimer`，默认 `legacy + curve` 导入预算保持 `125`。维护性精确棘轮收紧为
`36 / 25,240`，复杂度为 `37 / excess 121 / max 26`。P5 的代码 owner 阶段完成；正式
clean-worktree financial digest、wall/RSS 配对 A/B 仍是延期发布证据，不由本阶段宣称关闭。

随后完成本轮 clean-worktree canonical financial digest correctness：baseline
`b3a719be8c5fb4b0a565ed82735cfe346b58c5c4` 与 candidate 临时 detached commit
`54b82eb5aefeebcd9d9c8c47c3f1656b4189fa07` 均为独立 clean worktree，固定 P1/P4 的
`correctness_equal=true`、`valid=true`、`passed=true`，报告位于
`output/tools/v1_panel_native_correctness_wp45_wp46_final_20260831/report.json`。benchmark worker 同步
修复了跨 worktree `sys.modules` 污染，旧 baseline 不再误用 candidate 的 `src/core/backtest` 包；该
correctness-only 报告的 `formal_eligible=false`，仍不关闭正式 wall/RSS 性能 A/B。

随后按精简产品验收口径完成 Web 策略库收口：现有 27 个 Web owner 的严格健康检查全部为 `ok` 且
cache `valid`，Web 策略迁移与后端回归为 `486 passed / 2 skipped`，完整 `perf_smoke` 和
`hotpath_smoke` 均通过；Web 策略目录、配置和 current generation 未被本轮重写。WP-45/46/47
代码阶段按该口径完成收口；正式 panel-native 全量 A/B、生产发布演练和外部部署隔离仍保持为独立
发布证据，不被本次精简验证宣称完成。

本轮完整 Python 套件为 `2353 passed / 2 skipped / 62 deselected`，coverage 产品清单为
`371 tracked / 315 grouped / 56 exclusions`。fresh overall statement/branch/combined 为
`85.48 / 70.52 / 81.68`；活动 floor 保持
`84.70 / 70.30 / 81.05`。六组 floor 为 contracts `84.91 / 72.50 / 81.90`、data/cache
`86.30 / 76.10 / 83.65`、execution `87.80 / 70.70 / 83.50`、orchestration
`87.50 / 70.90 / 83.30`、strategies `83.80 / 65.10 / 79.10`、Web
`81.90 / 69.10 / 78.50`。策略组实测 `83.98 / 65.30 / 79.34`；提高后的 floor 直接锁定
PIT/portfolio/behavioral 及全活动策略迁移测试收益。

仍未清除的部署债务是外部隔离基础设施：应用内 SQLite owner lease 支持共享数据库的同机 WSGI
worker 任务协调，但不是跨主机协调器，更不是不可信策略沙箱。不可信策略必须由部署层提供独立进程或
容器，并限制文件系统、网络、凭据、CPU 和内存；跨主机 Web 多实例也必须使用部署层协调服务。真实数据偏差、容量、
全引擎正式 A/B、配对 RSS、发布演练与券商成交校准继续列入延期证据，不能由本轮离线测试替代。

```powershell
python tools/audit_maintainability.py
python tools/audit_complexity.py
python -m pytest tests/architecture/test_runtime_import_footprint.py -q
```

硬限不得为消除失败而提高。总量参考预算在专门治理时复核；普通产品改动无需因指标改善
同步修改工具常量和本表。对增长告警应审查职责、耦合和实际维护成本，不以增加薄包装凑数字。

## 当前优先级

早期 V1 架构清债、Artifact Schema / Engine Registry 和 7-product cutover 计划均已完成并从活动树
删除。后续独立迁移已把合同扩展并验证到全部 27 个活动 Web 策略和全部 69 个活动 V1 运行模块。

当前未实现的策略能力不是旧版迁移缺口：PIT/reference 只有程序化 provider 可运行；
`portfolio.engine=target_weight` 是已接通的受限例外，动态 panel 策略可在标准 CLI 的 `curve/assess` 中通过
`build_target_weights` 或内置 allocation 生成绝对目标，并按 after-close/next-open/T+1 合同执行；`assess`
从实际 fills 和最终标记的未平仓库存构建交易段。Web reference 仍仅 curve。`position_policy`、PIT/reference、
风险覆盖及其他未适配组合仍在标准 V1 session fail closed。
若未来扩展，必须建立明确的数据或 engine owner，不能恢复旧 helper、逐股 fallback 或在
fixed-rebalance 中增加第二套隐式解释路径。single、resolved config、typed cash、release-control 与生产部署
分别按现有独立合同维护，也不纳入独立 V2/V3。

不得用拆分测试文件、增加薄 wrapper 或复制实现来抵消产品代码债务。第三方策略修改模块全局
状态时仍需调用方串行化或进程隔离；框架不以仓库级全局锁掩盖该边界。

### 延期工作包

本轮结构债、技术债和 V1 重构代码阶段已经完成并通过最终门禁。以下仅保留不属于本轮关闭条件的部署、
真实容量、外部行情和生产成交校准事项；它们不能反向改写历史验收证据：

1. `WP-45` 交易执行状态最终验收：固定 TopN、P1/P4 clean-worktree canonical digest correctness、
   75 owner exact financial digest 和正式 paired resource protocol 均已通过。继续保持现有
   transition/projector/买卖/风险 owner、`SimpleBroker` fills 记账和 `run_broker_portfolio` facade。
   验收不得改变成交顺序、现金可用性、allocation slot 状态或净值结果。
2. `WP-46` Panel/诊断/orchestration 投影：owner 拆分、模式接线、行为合同、exact digest 和正式配对性能
   证据已完成，代码阶段已收口。
3. `WP-47` Web metadata/runtime：owner 拆分、Web 全回归、导入边界和缓存 generation 回归已完成；
   继续保持 `catalog/detail/health` 的 fail-closed 语义。正式发布证据与部署层跨进程/沙箱隔离不由本
   工作包宣称关闭。
4. `WP-48` 测试与研究工具：Web 回归 owner 已拆分并验证，历史论文/D4/配对工具已退役；本轮测试结构
   拆分已完成。后续测试增长仍须遵守行为合同，不得仅移动测试或增加 wrapper 伪造产品债务下降。

每个工作包的共同退出条件是：行为等价证据、聚焦回归、`verify_changed.py --execute` 自动步骤、维护性/
复杂度硬限、告警审查和文档索引同步；缺少真实数据、容量或生产部署证据时，只登记为延期，不得标记为完成。

## 延期证据

真实数据偏差审计、全市场容量、正式全引擎 A/B、配对 RSS、生产发布演练和券商成交校准均不属于已关闭
计划的完成条件。现有离线 fixture 只用于避免明显代码回归，不构成生产容量或资金认证。

## 重开规则

任何硬限例外必须同时给出 owner、原因、降低方案、到期时间和聚焦回归证据，并证明当前无法
进行行为等价拆分。历史已关闭项目不因说明方便而重新进入活动文档；出现真实回归时建立新的
工作包和可复现测试。
