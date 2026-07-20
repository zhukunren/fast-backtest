# Project 9-Score Readiness

**更新日期**: 2026-07-17

本评分只覆盖主项目 V1、`src/jshs` 公共包和 Web。V2/V3 分别位于独立的 `projects/engine_v2/` 与 `projects/engine_v3/`，既不加分也不用于抵消 V1 风险。

9 分表示仓库工程质量、离线正确性证据和交付门禁达到成熟水平；不表示策略收益有效、实盘风控完成或真实资金生产认证。

## 已完成的关键边界

- 主项目运行链只使用 V1；公共包 `src/jshs` 保持独立。
- `app` 不依赖 `integrations` 或 `tools`。策略静态分析和源码安全实现归属 `strategies`，`tools` 只保留 CLI/兼容重导出。
- session 配置由 `ContextVar` 隔离；运行状态通过 `BacktestContext`、`EngineServices` 和 `RuntimeCache` 显式传递，不再使用仓库级 session 锁。
- V1 主链已切换为 `Decision -> EngineRequest -> EngineResult -> RunResult`；五个 engine preset 静态装配，旧 runner/result/accessor 和 attrs 账本通道已删除。
- engine id 只有一个稳定元组；净值与评估底层消费显式 accounting policy 和 `AssessmentSource`，不再按 engine 名称分派。
- 后端 artifact catalog、`v1-schema-v2` immutable generation writer/reader、READY/current 原子发布和显式 generation 回切已落地；direct/session scope 分别为 `run_result_only`/`session_complete`。
- 动态 reset registry 与模块导入期自注册已删除；worker/测试边界使用固定、延迟导入的 reset 函数清单。
- 完整 V1 门禁收集 `tests` 与 `web/tests`，不再维护容易漏文件的 Web 测试清单。
- 主 V1 强制 75% 语句/分支联合覆盖率；公共包继续使用 85% 行覆盖率门槛。
- 主 V1 配置、上下文、结果和策略合同使用渐进严格 Mypy；公共包 Mypy 独立执行。
- `constraints-ci.txt` 精确固定直接及活动传递依赖闭包，`audit_ci_constraints.py` 校验安装环境。
- full-gate JSON 记录运行前后 Git SHA、branch、dirty 状态、dirty worktree 内容 hash、UTC 时间、步骤耗时和测试/覆盖率摘要；前后身份不一致会硬失败。
- 维护性审计区分硬红线与存量债务：1200/30 零例外；500 行和复杂度 15 使用不可增长、改善即过期的精确棘轮。
- hotpath baseline 已升级为 schema-v2 自适应批量计时的完整四 case 合同；缺失、损坏、测量协议/参数/case 集不一致和非法测量均 fail closed，不再隐式创建基线。
- ECharts 已拆分为多个按需 chunk，Vite manifest 中任何 JavaScript chunk 超过 500 KB 都会失败。

V1 装配式核心重构的完整验收合同见 `COMPOSABLE_BACKTEST_ENGINE_REFACTOR_2026-07-14.md`；
D0-D3、后端/Web cache generation 协议和 14/14 Web cache 全量重建已完成，真实旧 release
rollback drill 通过。五引擎 32 对 Attempt 3 因三引擎 wall/decision CI `inconclusive` 返回
`status=failed`，因此 D4 仍在进行中。D5 尚未开始。当前事实以 `CURRENT_ARCHITECTURE.md`
为准。

Attempt 3 后的正式协议已增加 panel-backed 本地交易日历 identity、同逻辑 CPU affinity 和
100ms 全机 CPU 有效性 guard；无效环境会整对重试，最多 10 次后 fail closed。该 guard 已有
`slot_broker` 15 对探索 smoke，但尚无新的五引擎正式完成证据。

## 当前验收矩阵

```powershell
python tools/audit_full_release.py
python tools/audit_ci_constraints.py
python -m ruff check app backtest config core data integrations runtime_lifecycle src strategies strategy_library tests tests_support tools trading web
python -m mypy --config-file mypy-v1-contracts.ini
python -m mypy src/jshs
python tools/audit_maintainability.py
python tools/audit_complexity.py
python tools/perf_smoke.py
python tools/hotpath_smoke.py
python tools/full_quality_gate.py --profile ci --include-web-build --json-out output/tools/full_quality_gate/v1_d4_complete_20260717.json
```

`full_quality_gate.py` 的 CI/full profile 已包含完整 V1/Web pytest、75% 联合覆盖率、两套 Mypy、性能、热路径、前端构建和 bundle 审计。单独命令用于定位，不替代最终结构化报告。

## 2026-07-17 实测证据与评分

当前工作树按工程质量口径评为 **9.1/10**：

| 维度 | 得分 | 证据 |
| --- | ---: | --- |
| 架构边界 | 1.9/2.0 | Decision/Engine/RunResult 单轨合同、五 preset、显式 ownership 和后端 atomic generation 已落地；旧双轨模块与 accessor 已删除 |
| 正确性与回归 | 1.8/2.0 | 完整 V1/Web suite 和五引擎正式语义门禁通过；语句/分支联合覆盖率高于 `75%` |
| 可复现性 | 1.9/2.0 | 63 个精确 pins、活动闭包审计、源码/协议/配置/数据身份、Git/dirty-worktree 绑定报告 |
| 可维护性 | 1.7/2.0 | Ruff 和两套 Mypy 通过；硬热点为零；68 个 500 行文件和 42 个复杂度 15 热点由精确棘轮约束 |
| 交付与性能 | 1.8/2.0 | full gate、perf/hotpath、前端类型/构建和 500 KB bundle 门禁通过 |

结构化门禁报告：`output/tools/full_quality_gate/v1_d4_complete_20260717.json`。本地报告必须同时满足 `status=completed` 与 `identity_stable=true`，明确标记 dirty worktree 并用内容 hash 绑定；提交后的 release/CI 证据必须重新生成 clean 报告。

该工程 full-gate 报告已完成，但它不覆盖独立的 D4 正式性能协议；Attempt 3 的正式报告仍为
`status=failed`，不能用 full gate 的 `completed` 状态替代。

关键结果：

- V1/Web：完整 suite 通过；精确计数记录在结构化 full-gate 报告中。
- 联合覆盖率高于 `75%` 门槛；精确值记录在结构化 full-gate 报告中。
- 公共包：`58 passed`、覆盖率 `93%`；wheel/sdist 内容检查和 installed-wheel 三示例 smoke 通过。
- V1 contract Mypy：13 个合同文件通过；公共包 Mypy：8 个文件通过。
- maintainability：硬超限 `0`；500 行债务 `68` 个文件 / `53,253` 行。
- complexity：硬热点 `0`；复杂度 15 热点 `42` 个 / excess `221` / max `29`。
- perf 聚焦 7 次复测中位数 `0.038s`，相对 `0.054s` baseline 在 20% 容忍预算内；完整子进程树中位峰值 RSS `90.3 MiB`，相对约 `90.1 MiB` baseline 在 5% 预算内。
- hotpath 四个 canonical case 通过；baseline schema、参数和 case-set 拒绝路径由单测覆盖。Decision/Engine/RunResult 切换已由结构和回归门禁覆盖。
- 前端最大 manifest-referenced JavaScript chunk `307,105` bytes，门槛 `500,000` bytes。

## 剩余风险

- session 主链不再持有仓库级锁，但修改模块级可变状态的第三方策略仍需调用方串行化或进程隔离。
- 500 行和复杂度 15 存量债务必须继续下降，不能把当前精确棘轮解释为“债务清零”。
- D4 Attempt 3 已完成 32 对，身份、语义、确定性、五引擎 RSS 和 engine/result 增量均通过；
  `broker`、`fixed_rebalance` 整体通过，但 `legacy`、`slot`、`slot_broker` 的 wall 与 gated
  decision CI 为 `inconclusive`，正式报告 `status=failed`。D4 仍为 `in progress`。
- 新 guard 的 `slot_broker` 15 对探索 smoke 中，paired wall/decision 中位比分别为
  `0.9740`/`0.9922`，CI 上界为 `0.9882`/`1.0055`，CV 为 `0.0178`/`0.0175`；5 对发生重试，
  最高到第 3 次。单 engine `smoke_only` 结果不能完成 D4。
- Web strategy cache 已切换 READY/current 协议并完成 14/14 真实策略全量重建；测得 `1085.47s`、`25,261,630 bytes` generation 和 `8,317,964,288 bytes` 进程树峰值 RSS。
- 真实旧 release rollback drill 已验证旧 release 不读写 schema-v2 且候选 generation hash 不变。
- 本地 dirty-worktree 报告可复核当前内容，但不能替代提交后由 CI 产生的 clean release 报告。
