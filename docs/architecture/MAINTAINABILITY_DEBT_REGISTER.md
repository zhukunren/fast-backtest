# Maintainability Debt Register

Status: active
Last verified: 2026-07-25

本登记只保存当前预算、下一优先级和重开规则。已完成的清债流水由 Git 保存；当前结构事实
见 `CURRENT_ARCHITECTURE.md`。

## 当前棘轮

| 指标 | 当前预算 | 规则 |
| --- | ---: | --- |
| 超过 1200 行的 Python 文件 | 0 | 硬红线，不允许例外 |
| 圈复杂度超过 30 的函数 | 0 | 硬红线，不允许例外 |
| 500 行存量 | 63 个 / 48,413 行 | 精确棘轮，只能下降 |
| 复杂度 15 存量 | 37 个 / excess 164 / max 29 | 精确棘轮，只能下降 |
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
存量降至 `64` 个 / `49,035` 行。对应 clean SHA 和验证证据由 Git 历史保存。dirty worktree 的
即时测量仍不属于 release evidence；改善时同步下调本表和工具常量，恶化时修复代码，不得把
预算抬到新的实测值。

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

`WP-40` 建立六组 coverage 清单；当前 321 个 tracked 产品 Python 文件归为 290 个六组成员和
31 个具名排除项；fresh overall combined ratchet 为 `31,050 / 41,101 = 75.55%`，全局 75% 门槛未降低，
下一目标保持 80%。六组 combined baseline 分别为 contracts `73.07%`、data/cache `77.82%`、
execution/netvalue/trading `79.61%`、orchestration/allocation `80.75%`、strategies runtime/static
`47.86%`、Web backend `75.35%`。15 个代表文件进入不含 `ignore_errors`/批量 `type: ignore`
的渐进 Mypy；500 行、复杂度和运行时模块棘轮均未变化。

`WP-41` 将 7 个重叠 Web 策略的所有权固定到根 `strategy_library`，以 LF-normalized SHA-256
manifest、只读 CI check、全条目预检、原子替换和失败逆序回滚消除人工双改。6 个 generated
source/snapshot 保持原样，`codex_focus_medium_frontier_ge2` Web 快照同步到 builtin canonical
source；5 个 Web-only 策略与 admin uploads 明确不受管理。发布器为 491 行，500 行、复杂度和
运行时模块棘轮均未变化。

`WP-42` 保留 callable 的 Agent/OpenClaw/MCP 兼容入口，并以不可变中央元数据记录 owner、since、
复核/到期日期和 canonical replacements；既有 `status` / `phase` 不变。CLI、tool、workflow 与
HTTP route 集合精确冻结，受 Git 跟踪的全部非测试 Python 不得新增静态或 literal dynamic
兼容导入。该包未增加兼容能力，500 行、复杂度和运行时模块棘轮均未变化。

`WP-43` 为 immutable full-gate 报告增加 opt-in `--require-topn-slice` 校验；启用后缺失
`topn_slice` 的报告不能成为证据。`grouped_coverage_audit`、`v1_progressive_type_check` 和
`strategy_snapshot_publication` 已属于 required steps，不重复执行第二套门禁。最终候选仍必须满足
同一 full SHA、起止 clean、identity stable、Web build 与成对 TopN gate/report 校验。

最终门禁首次执行暴露 `core/run_metadata.py` Git porcelain 状态分支依赖 dirty/clean 套件顺序；
确定性覆盖 `??`、staged、unstaged 和 `MM` 后，overall statement/branch/combined floor 收紧至
`79.25 / 64.99 / 75.54`，contracts 收紧至 `77.00 / 61.33 / 73.07`，未降低任何门槛。

```powershell
python tools/audit_maintainability.py
python tools/audit_complexity.py
python -m pytest tests/test_runtime_import_footprint.py -q
```

指标改善后，旧预算会被视为过期，必须在同一变更中下调；普通修复不得通过提高预算变绿。

## 当前优先级

本轮 V1 架构清债无 pending 工作包。继续保持当前精确棘轮；新债务或回归按下述规则重开，
不恢复已完成计划。

不得用拆分测试文件、增加薄 wrapper 或复制实现来抵消产品代码债务。第三方策略修改模块全局
状态时仍需调用方串行化或进程隔离；框架不以仓库级全局锁掩盖该边界。

## 延期证据

真实数据偏差审计、正式全引擎 A/B、配对 RSS 和券商成交校准标记为
`deferred_external_data`。现有离线 fixture 可验证工程不变量，但不能替代这些证据或资金生产认证。

## 重开规则

任何预算例外必须同时给出 owner、原因、降低方案、到期时间和聚焦回归证据，并证明当前无法
进行行为等价拆分。历史已关闭项目不因说明方便而重新进入活动文档；出现真实回归时建立新的
工作包和可复现测试。
