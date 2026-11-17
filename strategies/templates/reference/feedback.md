# 回测反馈与故障定位

Status: canonical feedback reference

## 先判有效性，再判目标

先读本轮明确输出目录中的 `summary.json`：`run_valid`、`invalid_reasons`、`targets_met`、
`iteration_status`，再读 `metrics`、`diagnostics_summary`、`data_inventory`。
`ok=true/status=completed` 仅表示执行完成，不能单独证明有效或达标。无效轮次的 `targets_met` 为 null；
有效且有目标时是 true/false，未请求目标时为 null。Web 还核对固定日期、执行配置和组合参数。

- 无效：先修复编译、导入、接口、配置、因果性、信号归属或行情不变量；绩效不能作为达标证据。
- 有效未达标：区分观察、原因假设和证据缺口，说明主要待改位置后修改同一策略；证据不足可保持原因待验证。
- 有效且全部固定目标首次达标：停止并保留本轮源码和结果。

基础成交、持有、成本及集中度观察在会话结果阶段生成，作者反馈和报告消费同一份数据。
`curve/assess` 均使用各自实际提供的执行表；关闭诊断报告或报告写盘失败不会移除这些观察。
未生成的账本或缺失字段仍保持未知，不从报告样本推断总量。

建议字段 `suggested_decision/suggested_next_action` 是 advisory，不取代真实证据，也不能使无效运行合格。
普通 draft/skipped 运行有效且固定目标达标时，建议统一为 `stop/stop_and_preserve`，原审计和诊断仍保留。
仅显式 promotion 继续使用正式验证建议；未请求目标、无效或未达标运行不会获得该停止建议。
字段状态、CLI 退出码与 worker 失败的完整类别见本页末尾；正式验证要求见 [验证边界](validation.md)。

分阶段反馈有助于区分问题所在，但只应把已采集事实用于判断：

- **输入与特征**：缺列、缺失覆盖、预热、作用域和非法排序值，帮助判断公式是否得到有效输入。
- **择时**：读取 `candidates_before_timing`、`candidates_after_timing` 和 `blocked_candidate_count`
  判断框架过滤强度，具体口径见下节。缺失计数保持 null；过滤减少候选不证明收益改善。
- **选股与组合**：候选优先级、集中度和实际交易样本，帮助区分选股倾向与少数交易贡献。
- **执行与持有**：候选不等于成交；查看持有跨度、拒单/费用/持仓产物，定位交易限制和退出问题。
- **绩效与成本**：收益、回撤、胜率及成本描述最终结果；不能仅凭它们反推某一个条件有效。

默认读取小摘要，问题明确后按需查看对应产物或 `--panel-debug-stock`。完整 panel 计算后投影单股，
不会改变股票池。只有需要证明某阶段独立贡献时才考虑相同固定条件下的对照，观察与原因假设保持区分。

## 指标口径

canonical 实际交易段字段优先于旧别名。Web 把 `actual_segment_trade_count`、
`actual_segment_avg_trade_return`、`annualized_return`、`sharpe` 投影为 `trade_count`、
`avg_trade_return`、`annual_return`、`sharpe_ratio`。动态 target-weight curve 的实际交易活动看 fills，
不能把该模式下为零的评估交易段计数解释成没有成交。
诊断标记 available/partial/not_collected；未采集或无效值保留 null。持有跨度按记录交易日序列计数，
可能包括窗口末估值段。成本金额单位 CNY，成本拖累范围是百分数，不是免成本重跑结果。

择时计数来自普通 panel 的实际信号过滤阶段，单位是股票与日期对应的候选行数。先应用评估窗口和
股票池资格，再比较指数/板块择时及板块成员过滤前后的数量；被过滤数量为二者之差。同一行即使被
多个条件拒绝也只计一次。末日买入剔除、交易日日历过滤、TopN 与执行约束发生在此后，不计入该差值。
`curve/assess` 在关闭详细产物或没有最终候选时仍保留实测计数；没有该阶段的模式及旧运行保持 null，
实测为零才返回 0。策略公式内部的市场条件已包含在原始意图中，不能由这些计数反推其独立贡献。

## 常见作者错误

1. Future information: do not use negative shifts, negative `pct_change` periods, centered rolling windows, or t+1 prices in a t-day signal.
2. Unsorted history: sort by date before time-series operations; panel code must group by stock and restore the original key order.
3. Hand-written standard signals: return aligned conditions through `compute_signal_batch()` or return an aligned `SignalBatch`; never write framework signal columns.
4. Cross-sectional work inside a stock-local transform: use market feature declarations or the panel arrays.
5. Missing ranking output: every `sort_spec` column must exist, be numeric, and have an intentional missing-value policy.
6. Hot-path side effects: do not launch commands, read global configuration, write external files, or fetch remote data from strategy hooks.

元数据的对象/常量形式、可选资格掩码 None 语义和布尔数组要求见 [作者合同](../CONTRACT.md)。

## 产物

默认输出目录：

```text
output/agent_strategy_runs/<module_slug>_<YYYYMMDD_HHMMSS>/
```

核心文件：

- `request.json`：本轮请求、窗口、panel source、目标约束，以及明确的
  `static_check_profile`、`promotion_check`、`skip_static_check`。
- `source_snapshot.json` 与 `strategy_source/<sha256>.py`：运行前自动保存的完整原始源码，包含
  编译或静态检查失败的尝试。内容按 SHA-256 命名；复用输出目录也不会覆盖此前不同内容。
  `summary.json.source_snapshot` 和 `artifacts.strategy_source_path` 指向本轮版本。
  参数、实际执行配置和输入事实继续由 request、strategy_spec、run metadata 与 data_inventory 绑定。
- `precheck.json`：策略路径、是否存在、是否位于 `generated`。
- `static_check.json`：分层源码检查结果；profile 为 `draft`、`promotion` 或 `skipped`，
  并分别记录 `blocking_ok`、`diagnostics_ok`、`compile`、`security`、`blocking_issues` 和
  `promotion_ready`。draft 的 AST error 可以令 `diagnostics_ok=false`，同时保持 `blocking_ok=true`。
- `execution_stages.json`：precheck、security、compile、static diagnostics 和 framework 的阶段状态；
  framework 失败会进一步标明 import、loader、config 或 backtest 阶段。
- `overrides.json`：传给主链的非敏感运行覆盖。
- `metrics.json`：最终净值、累计收益、最大回撤、胜率、交易数和阶段耗时。
- `strategy_spec.json`：`portfolio_num_j/i`、`sort_spec`、市场特征和风控声明。
- `contract_check.json`：策略 `STRATEGY_META` 研究契约检查结果。
- `protocol.json`：从主链 run metadata 和协议产物提取的股票池、审计、稳健性、实验登记和 artifact 路径摘要。
- `objective.json`：每条目标约束的实际值、阈值和是否通过。
- `summary.json`：总入口，包含以上关键字段、`failure_stage/failure_code/error_type`、`stages`、
  `promotion_ready`、`run_id/log_path/run_meta_dir`，以及本轮建议性的
  `suggested_decision/suggested_next_action`。

运行时主链产物位于：

```text
output/agent_strategy_runs/<module_slug>_<time>/runtime/
```

其中 `runtime/logs/` 和 `runtime/run_meta/` 对应主项目常规日志与元信息。

## 状态语义

`summary.json` 顶层字段：

- `ok=true, status=completed`：主链回测完成；有效性看 `run_valid`，目标看 `targets_met`。
- `status=precheck_failed`：策略文件不存在或默认目录边界不满足。
- `status=source_snapshot_failed`：尝试源码无法保存或已有快照内容损坏，未启动回测。
- `status=source_changed_during_run`：运行期间原始源码或快照内容发生变化，本轮无效；保留的尝试源码不能
  作为这次执行结果的认证。先固定源码再重跑。
- `status=security_check_failed`：源码含不允许的构造；所有 profile 都会阻断。
- `status=compile_failed`：Python 编译失败；即使 draft 或 skipped 也不会继续导入。
- `status=promotion_check_failed`：promotion authoring 门禁失败。
- `status=static_check_failed`：静态检查失败。
- `status=override_failed`：配置覆盖解析或安全校验失败。
- `status=framework_import_failed`：runner 无法加载回测框架依赖。
- `status=import_failed` / `loader_failed`：策略模块导入或 loader 合同失败。
- `status=config_failed` / `backtest_failed`：配置校验或真实回测阶段失败。
- `status=runtime_exception`：无法归入上述阶段的主链异常。
- `status=promotion_contract_failed`：回测已产生运行产物，但 promotion 运行期研究合同失败。

通过上层 `tools/codex_strategy.py` 启动时，worker 超时、启动失败、异常退出或成功退出但缺少
`summary.json` 也会合成标准 `summary.json` 与 `static_check.json`，分别使用
`worker_timeout`、`worker_launch_failed`、`worker_process_failed` 或
`worker_artifact_missing` 等状态，避免只有进程返回码而没有可迭代证据。

CLI 退出码沿用运行完成语义；退出码 0 也不能替代上述有效性判断。源码安全、敏感覆盖拒绝和输出隔离不会被 skip/profile 放宽。
