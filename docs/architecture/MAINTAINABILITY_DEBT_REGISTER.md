# Maintainability Debt Register

Status: active
Last verified: 2026-08-20

本登记只保存当前预算、下一优先级和重开规则。已完成的清债流水由 Git 保存；当前结构事实
见 `CURRENT_ARCHITECTURE.md`，最终证据恢复协议见
`V1_DEBT_ARCHITECTURE_CLOSEOUT_2026-07-25.md`。

## 当前棘轮

| 指标 | 当前预算 | 规则 |
| --- | ---: | --- |
| 超过 1200 行的受控 Python 文件 | 0 | 普通框架硬红线；不含 Codex 策略生产面 |
| 圈复杂度超过 30 的受控函数 | 0 | 普通框架硬红线；不含 Codex 策略生产面 |
| 500 行存量 | 48 个 / 36,088 行 | 2026-08-28 兼容退役与 gate/Web/trading 职责拆分后的精确基线；删除冗余运行时 owner 后继续下降；只能下降；不含 Codex 策略生产面 |
| 复杂度 15 存量 | 38 个 / excess 134 / max 26 | 2026-08-28 allocator/broker 状态拆分后的精确基线；只能下降；不含 Codex 策略生产面 |
| `legacy + curve` 本地运行时模块数 | 117 | 上限只能下降；可选模式 denylist 为零例外 |

500 行存量、复杂度热点数和最大值由 `WP-00` 在 clean commit
`3298a3bc7b62ea75ade5d3bd8ad1187976ff1a08` 上重新验证。主证据为
`output/tools/full_quality_gate/v1-debt-baseline-3298a3b.json`：`1534 passed`、combined
coverage `76.59%`、`identity_stable=true`；维护性和复杂度结构化证据位于同目录的
`v1-debt-maintainability-3298a3b.json` 与 `v1-debt-complexity-3298a3b.json`。复杂度 excess
在 `WP-10` 将 batch shared-cache cleanup 分支收口到 owner 后降至 `214`；`WP-13` 将重复的
logger cleanup 和 runtime-flags snapshot scope 下沉到共享基础设施后，500 行存量总行数降至
`53,049`；`WP-20` 将 `web/export_holdings.py` 拆为三个低于 500 行的职责模块后，存量降至
`67` 个 / `51,948` 行；`WP-21` 将 `web/library_insights.py` 拆为四个低于 500 行的职责
模块后，存量降至 `66` 个 / `50,919` 行。对应 clean SHA 和验证证据由 Git 历史保存。
`WP-22` 将 `app/run_protocol_artifacts.py` 拆为四个协议实现模块和稳定编排入口后，存量降至
`65` 个 / `49,998` 行；`WP-23` 将 `data/market_data.py` 收口为低于 500 行的 facade 后，
存量降至 `64` 个 / `49,035` 行。对应 clean SHA 和验证证据由 Git 历史保存。上述工作包当时按
逐提交精确棘轮执行；当前更新节奏以下方现行批量对账规则为准，预算仍不得因恶化而提高。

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
`tools/coverage_grouping.py` 的独立 V1 精确合同逐项一致。普通产品改动不主动调整这两处；专门治理时
必须成对修改，不能单独降低 JSON、保留旧合同或把 floor 置零。

`WP-41` 将 7 个重叠 Web 策略的所有权固定到根 `strategy_library`，以 LF-normalized SHA-256
manifest、只读 CI check、全条目预检、原子替换和失败逆序回滚消除人工双改。6 个 generated
source/snapshot 保持原样，`codex_focus_medium_frontier_ge2` Web 快照同步到 builtin canonical
source；5 个 Web-only 策略与 admin uploads 明确不受管理。发布器为 491 行，500 行、复杂度和
运行时模块棘轮均未变化。

`WP-42` 的 Agent/OpenClaw/MCP 兼容入口已在本轮破坏性清债中删除；旧 CLI、tool、workflow、HTTP
route、协议文档和专用合同测试不再属于活动源码面。研究注册表直接归属 `core.experiment_registry`，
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

最终门禁首次执行暴露 `core/run_metadata.py` Git porcelain 状态分支依赖 dirty/clean 套件顺序；
确定性覆盖 `??`、staged、unstaged 和 `MM` 后，本轮 fresh coverage 将精确 floor 收紧为：
overall `79.88 / 65.75 / 76.21`，contracts `77.33 / 61.93 / 73.46`，data/cache
`81.12 / 68.71 / 77.86`，execution/netvalue/trading `85.74 / 67.36 / 80.98`，
orchestration/allocation `85.11 / 68.28 / 80.75`，strategies runtime/static
`45.66 / 54.76 / 47.86`，Web backend `80.01 / 66.25 / 76.28`；未降低任何门槛。

2026-07-27 的 QI-40 将 Web 请求/路由职责、固定调仓合同、配置校验和行情 panel 过滤解析器
收口到各自 owner，并采用 `tools/maintainability_scope.py` 统一两个审计器的范围。当前受控存量为
`49` 个 / `38,406` 行，复杂度为 `31` 个 / excess `135` / max `29`，硬热点仍为 `0 / 0`。
本轮按 `tools/maintainability_scope.py` 将 Codex 策略生产面从 size/complexity 棘轮中显式移除；
豁免只覆盖模板、authoring、策略静态检查、具体策略、canonical Codex 策略工具及其专项测试，
不覆盖普通策略运行框架或共享 helper。该范围仍接受源码安全、因果性、schema、信号、coverage、
性能和研究治理门禁。

具体策略实现明确不属于体积债务：`strategy_library/{builtin,custom,generated,validated}/**` 和
`web/strategy_library/**/strategy.py` 不受行数、圈复杂度、函数/指标复杂度或公共 helper 提取要求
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
迁入独立的低于 500 行 owner 后，随后删除 Agent/OpenClaw/MCP 及 backtest/tools 兼容面，500 行存量降至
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

本轮完整 Python 套件为 `2429 passed / 2 skipped`，coverage 产品清单为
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
python -m pytest tests/test_runtime_import_footprint.py -q
```

硬红线不得恶化，普通修复也不得通过提高预算变绿。精确存量预算只在专门债务治理或正式 release
对账时批量更新；普通产品改动不因偶然指标改善同步修改工具常量和本表。

## 当前优先级

早期 V1 架构清债、Artifact Schema / Engine Registry 和 7-product cutover 计划均已完成并从活动树
删除。后续独立迁移已把合同扩展并验证到全部 27 个活动 Web 策略和全部 69 个活动 V1 运行模块。

当前未实现的策略能力不是旧版迁移缺口：PIT/reference 只有程序化 provider 可运行；
`position_policy`、`portfolio_construction` 和策略 `build_target_weights` 仍仅有 schema/校验能力，标准
V1 session 会 fail closed。若未来启用，必须建立明确的数据或 engine owner，不能恢复旧 helper、逐股
fallback 或在 fixed-rebalance 中增加第二套隐式解释路径。single/assess、resolved config、typed cash、
release-control 与生产部署分别按现有独立合同维护，也不纳入独立 V2/V3。

不得用拆分测试文件、增加薄 wrapper 或复制实现来抵消产品代码债务。第三方策略修改模块全局
状态时仍需调用方串行化或进程隔离；框架不以仓库级全局锁掩盖该边界。

## 延期证据

真实数据偏差审计、全市场容量、正式全引擎 A/B、配对 RSS、生产发布演练和券商成交校准均不属于已关闭
计划的完成条件。现有离线 fixture 只用于避免明显代码回归，不构成生产容量或资金认证。

## 重开规则

任何预算例外必须同时给出 owner、原因、降低方案、到期时间和聚焦回归证据，并证明当前无法
进行行为等价拆分。历史已关闭项目不因说明方便而重新进入活动文档；出现真实回归时建立新的
工作包和可复现测试。
