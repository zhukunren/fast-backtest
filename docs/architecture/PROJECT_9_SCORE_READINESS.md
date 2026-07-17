# Project 9-Score Readiness

**更新日期**: 2026-07-17

本评分覆盖主项目 V1、`src/jshs` 公共包和现有 Web 测试/build 工程质量。Web cache 全量重建和 Web-specific integration 发布认证不在本次 D4 scope，不能用测试/build 分数替代。V2/V3 分别位于独立的 `projects/engine_v2/` 与 `projects/engine_v3/`，既不加分也不用于抵消 V1 风险。

9 分表示仓库工程质量、离线正确性证据和交付门禁达到成熟水平；不表示策略收益有效、实盘风控完成或真实资金生产认证。

## 已完成的关键边界

- 主项目运行链只使用 V1；公共包 `src/jshs` 保持独立。
- `app` 不依赖 `integrations` 或 `tools`。策略静态分析和源码安全实现归属 `strategies`，`tools` 只保留 CLI/兼容重导出。
- session 配置由 `ContextVar` 隔离；运行状态通过 `BacktestContext`、`EngineServices` 和 `RuntimeCache` 显式传递，不再使用仓库级 session 锁。
- V1 主链已切换为 `Decision -> EngineRequest -> EngineResult -> RunResult`；五个 engine preset 静态装配，旧 runner/result/accessor 和 attrs 账本通道已删除。
- engine id 只有一个稳定元组；净值与评估底层消费显式 accounting policy 和 `AssessmentSource`，不再按 engine 名称分派。
- 后端 artifact catalog、`v1-schema-v2` immutable generation writer/reader、READY/current 原子发布和显式 generation 回切已落地；direct/session scope 分别为 `run_result_only`/`session_complete`。
- Windows 短暂文件锁使用有界退避重试；持续失败保留旧 current。500-stock 完整旧 release rollback drill 已通过。
- 动态 reset registry 与模块导入期自注册已删除；worker/测试边界使用固定、延迟导入的 reset 函数清单。
- 完整 V1 门禁收集 `tests` 与 `web/tests`，不再维护容易漏文件的 Web 测试清单。
- 主 V1 强制 75% 语句/分支联合覆盖率；公共包继续使用 85% 行覆盖率门槛。
- 主 V1 配置、上下文、结果和策略合同使用渐进严格 Mypy；公共包 Mypy 独立执行。
- `constraints-ci.txt` 精确固定直接及活动传递依赖闭包，`audit_ci_constraints.py` 校验安装环境。
- full-gate JSON 记录运行前后 Git SHA、branch、dirty 状态、dirty worktree 内容 hash、UTC 时间、步骤耗时和测试/覆盖率摘要；前后身份不一致会硬失败。
- 维护性审计区分硬红线与存量债务：1200/30 零例外；500 行和复杂度 15 使用不可增长、改善即过期的精确棘轮。
- hotpath baseline 已升级为 schema-v1 完整四 case 合同；缺失、损坏、参数/case 集不一致和非法测量均 fail closed，不再隐式创建基线。
- ECharts 已拆分为多个按需 chunk，Vite manifest 中任何 JavaScript chunk 超过 500 KB 都会失败。

V1 装配式核心重构的完整验收合同见 `COMPOSABLE_BACKTEST_ENGINE_REFACTOR_2026-07-14.md`；S0-D4 已在 runtime candidate `0aa2cc8` 的 V1 backend scope 完成。真实数据 A/B、配对 elapsed/RSS、500-stock 长窗口、generation 和完整旧 release rollback 均通过。Web cache/integration 由 `D4-SCOPE-001` 排除且未认证。当前事实以 `CURRENT_ARCHITECTURE.md` 为准。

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
python tools/full_quality_gate.py --profile full --include-web-build --json-out output/tools/v1_d4/final/full_quality_gate_release.json
```

`full_quality_gate.py` 的 CI/full profile 已包含完整 V1/Web pytest、75% 联合覆盖率、两套 Mypy、性能、热路径、前端构建和 bundle 审计。单独命令用于定位，不替代最终结构化报告。

## 2026-07-17 实测证据与评分

当前工作树按工程质量口径评为 **9.1/10**：

| 维度 | 得分 | 证据 |
| --- | ---: | --- |
| 架构边界 | 1.9/2.0 | Decision/Engine/RunResult 单轨合同、五 preset、显式 ownership 和后端 atomic generation 已落地；旧双轨模块与 accessor 已删除 |
| 正确性与回归 | 1.8/2.0 | 当前 D5 candidate 完整 V1/Web `1424 passed`；联合覆盖率 `76.5%`；五引擎 canonical 和 500-stock 长窗口通过 |
| 可复现性 | 1.9/2.0 | 63 个精确 pins、活动闭包审计、源码/协议/配置/数据身份、Git/dirty-worktree 绑定报告 |
| 可维护性 | 1.7/2.0 | Ruff 和两套 Mypy 通过；硬热点为零；73 个 500 行文件和 52 个复杂度 15 热点由精确棘轮约束 |
| 交付与性能 | 1.8/2.0 | 五引擎正式矩阵、rollback、perf/hotpath、前端类型/构建和 500 KB bundle 门禁通过；D5 clean gate、annotated tag 和 `local-main` 切换完成 |

提交 `51feaf1` 的 clean gate 保存在 `output/tools/v1_d4/final/full_quality_gate_clean.json`，SHA-256 `f0cad4491e5bffd33832c3811cc7d9627a9557dbfe5a1b2a34d21907b058efc3`：`ok=true`、`status=completed`、`identity_stable=true`，start/end 均为 clean `51feaf1`。最终 tag-bound 文档提交使用 `full_quality_gate_release.json` 重跑同一门禁。`full_quality_gate.json` 保留首次完整门禁的失败事实：candidate identity 稳定，后端步骤全部通过，但尚未执行 `npm ci`，因找不到 `vue-tsc` 在前端构建阶段失败。

关键结果：

- 当前 D5 candidate V1/Web：`1424 passed`；runtime candidate `0aa2cc8` 的冻结 preflight 仍为 `1423 passed`。
- 联合覆盖率 `76.5%`，高于 `75%` 门槛。
- 公共包：`58 passed`、覆盖率 `93%`；wheel/sdist 内容检查和 installed-wheel 三示例 smoke 通过。
- V1 contract Mypy：13 个合同文件通过；公共包 Mypy：8 个文件通过。
- maintainability：硬超限 `0`；500 行债务 `73` 个文件 / `57,118` 行。
- complexity：硬热点 `0`；复杂度 15 热点 `52` 个 / excess `273` / max `29`。
- 正式五引擎 release matrix 在 unchanged 2% elapsed/decision、5% RSS 和 engine 增量预算下通过；`slot`/`broker` 原始 decision 红项保留，只使用严格同输入 donor。完整统计和 SHA 见 `V1_D4_D5_RELEASE_EVIDENCE_2026-07-17.md`。
- hotpath 四个 canonical case 通过；baseline schema、参数和 case-set 拒绝路径由单测覆盖。Decision/Engine/RunResult 切换已由结构和回归门禁覆盖。
- 前端最大 manifest-referenced JavaScript chunk `307,105` bytes，门槛 `500,000` bytes。

## 剩余风险

- session 主链不再持有仓库级锁，但修改模块级可变状态的第三方策略仍需调用方串行化或进程隔离。
- 500 行和复杂度 15 存量债务必须继续下降，不能把当前精确棘轮解释为“债务清零”。
- Web strategy cache 仍使用固定路径/layout；其全量重建耗时、磁盘占用、失败恢复和 Web-specific integration 由 `D4-SCOPE-001` 跟踪，不能概括为已完成。
- 正式原始报告保存在 gitignored `output/`；受跟踪 evidence manifest 固定路径和 SHA，但本地 SHA/mtime 不等同于外部签名或远端 append-only 归档。
- 本地 dirty-worktree 报告可复核当前内容，但不能替代提交后由 CI 产生的 clean release 报告。
