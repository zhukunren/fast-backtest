# Agent Strategy Backtest Runner

> **Internal worker contract (2026-07-27).** Codex 是唯一主动 agent；新流程从
> `tools/codex_strategy.py` 调用本 runner。本文只定义底层参数和产物，不定义
> 另一个 agent 或决策入口。

本文档冻结 `tools/agent_strategy_backtest.py` 的当前用途和边界。它是 Codex 隔离入口调用的单候选
底层 runner，用于把“策略文件 -> 分层检查 -> 真实主链 -> 分阶段结果”收口成一条可复现路径。

## 定位

`agent_strategy_backtest.py` 不实现新的回测引擎。它只做编排：

```text
strategy_library/generated/<candidate>.py
-> path / output precheck
-> source security + compile (always blocking)
-> AST authoring diagnostics (draft by default)
-> app.backtest_session_service.run_backtest_session_with_overrides()
-> strategy import -> loader -> config -> backtest
-> backtest.orchestration.run_backtest()
-> backtest.result.RunResult
-> output/agent_strategy_runs/<candidate_run>/
```

默认边界：

- 只接受 `strategy_library/generated/` 下的策略，除非显式传 `--allow-outside-generated`。
- 默认使用 `draft` profile。AST authoring 问题写入 `static_check.json`，不阻断进入真实框架；
  compile 或源码安全失败仍会在对应阶段硬阻断并落盘。
- `--promotion` 才使用严格 authoring 和研究合同检查；sealed holdout 也强制该 profile。
- 不读取或写入 `config.ini.ini`。
- 不修改 `config/config.ini` 或 `config/config.local.ini`。
- 不接受包含 `password/token/secret/api_key` 等敏感字段的 `--override`。
- 默认 `panel.source=parquet`，使 agent 高频研究不依赖 MySQL 密码。

重要定位：

- Codex 是 agent 核心，可以阅读完整源码、日志、CSV、run metadata 和所有中间产物。
- 本 runner 写出的 JSON 是稳定索引和证据摘要，不是 Codex 的能力边界。
- `summary.suggested_decision` 是默认建议；Codex 可以在读取更多证据后覆盖该建议，但必须说明原因。
- draft 候选可以暂时缺少研究合同或在 compile、import、loader、signal、config、backtest 阶段失败；
  这些结果是迭代证据，不是 promotion 证据。
- `research_contract` 是按需 authoring 能力。准备晋级时必须补齐研究字段并使用 `--promotion`；
  `--strict-contract` 保留为 promotion-grade authoring 与运行期合同检查的兼容别名。
- `--legacy-static-check` 只用于显式复跑历史策略或配合 `--allow-outside-generated`
  做兼容审计；它不会由 runner 自动启用，也不应作为新 `generated` 候选的常规入口。
- `--skip-static-check` 只跳过 AST 诊断，不能跳过 compile 或源码安全检查。它与 `--promotion`、
  `--legacy-static-check` 互斥。

## 推荐命令

```powershell
python tools/agent_strategy_backtest.py `
  --module strategy_library.generated.agent_demo_alpha `
  --start-time 20240101 `
  --end-time 20260626 `
  --panel-source parquet `
  --n-jobs auto `
  --min-return 4.0 `
  --max-drawdown 0.35 `
  --min-win-rate 0.55 `
  --min-slots 2x2
```

含义：

- `--min-return 4.0` 表示累计收益率至少 +400%，即最终净值至少 5.0。
- `--max-drawdown 0.35` 表示最大回撤不超过 35%。
- `--min-win-rate 0.55` 表示实际交易段胜率至少 55%。
- `--min-slots 2x2` 表示 `portfolio_num_j >= 2` 且 `portfolio_num_i >= 2`。
- 不传 profile 选项时使用 `static_check_profile=draft`。authoring error 会成为诊断，不会单独阻止
  runner 尝试 compile 和真实框架；后续失败按实际阶段报告。
- `--promotion` 同时启用严格 authoring 与运行期研究合同检查。`--strict-contract` 是兼容别名；
  promotion 合同失败仍保留已生成的诊断产物。
- 历史兼容复跑必须显式加 `--legacy-static-check`；即使使用
  `--allow-outside-generated`，runner 也不会静默降级为 legacy profile。
- 调试时可显式加 `--skip-static-check`。该路径仍会写出 profile 为 `skipped` 的
  `static_check.json`；它只省略 AST 报告，security 与 compile 状态仍必须通过。

准备 promotion 证据时显式运行：

```powershell
python tools/agent_strategy_backtest.py `
  --module strategy_library.generated.agent_demo_alpha `
  --start-time 20240101 `
  --end-time 20260626 `
  --panel-source parquet `
  --n-jobs auto `
  --promotion
```

如果需要覆盖非敏感配置，使用 dotted key：

```powershell
python tools/agent_strategy_backtest.py `
  --module strategy_library.generated.agent_demo_alpha `
  --start-time 20240101 `
  --end-time 20260626 `
  --override run.build_topn_trade_segments_report=true `
  --override portfolio.engine="slot_broker"
```

不要通过 override 传密码、token 或 secret。MySQL/TuShare 凭据应由外层人工环境或数据构建任务提供，不进入 agent runner 产物。

## 产物

默认输出目录：

```text
output/agent_strategy_runs/<module_slug>_<YYYYMMDD_HHMMSS>/
```

核心文件：

- `request.json`：本轮请求、窗口、panel source、目标约束，以及明确的
  `static_check_profile`、`promotion_check`、`legacy_static_check`、`skip_static_check`。
- `precheck.json`：策略路径、是否存在、是否位于 `generated`。
- `static_check.json`：分层源码检查结果；profile 为 `draft`、`promotion`、`legacy` 或 `skipped`，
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

- `ok=true, status=completed`：主链回测完成。是否满足目标看 `objective.passed`。
- `status=precheck_failed`：策略文件不存在或默认目录边界不满足。
- `status=security_check_failed`：源码含不允许的构造；所有 profile 都会阻断。
- `status=compile_failed`：Python 编译失败；即使 draft 或 skipped 也不会继续导入。
- `status=promotion_check_failed`：promotion authoring 门禁失败。
- `status=static_check_failed`：legacy 兼容静态检查失败。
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

`summary.json` 还会给出面向 AI 迭代的建议：

- `suggested_decision=iterate`：回测完成但目标约束未满足，应修改策略逻辑后复跑。
- `suggested_decision=reject`：候选不可晋级，常见原因是合同失败、审计失败、路径或运行失败。
- `suggested_decision=watch`：目标可能已过，但审计、合同或稳健性仍有 warning，需先读取 `protocol.json` 和完整 audit artifact。
- `suggested_decision=promote_candidate`：目标与协议检查均通过，可进入人工晋级复核，不代表自动写入 `validated`。

该建议字段语义是 advisory。流程应读取：

- `suggested_decision`：runner 的建议值。
- `suggested_decision_reason` / `suggested_decision_reasons`：建议原因。
- `suggested_next_action`：runner 的建议动作。
- `decision_authority=advisory`：说明 runner 没有替代 Codex 的源码和产物分析。
- `codex_override_allowed=true`：Codex 可基于源码、日志、CSV、run metadata 或其它证据覆盖建议。
- `evidence_policy`：声明 JSON 是 `stable_index`，源码、日志、CSV、run metadata 和 JSON 都是一等证据。

CLI exit code：

- `0`：`summary.ok=true`。
- `1`：任一失败状态。

正常探索候选的 `request.static_check_profile` 和 `summary.static_check.profile` 默认均为 `draft`。
该结果用于迭代，不可作为晋级证据。晋级候选必须显式得到 `promotion` profile 的 check/backtest
结果并完成 formal validation；`legacy` 与 `skipped` 只具兼容或调试意义。源码安全、敏感 override
拒绝和输出目录隔离不会因任何 profile 或 skip 选项而放宽。

## 与 main.py 的关系

`main.py` 仍是人工直接运行完整项目的主入口。agent runner 的价值是把 `main.py` 背后的同一条 session 主链包成机器可读、目录隔离、默认安全的接口。

本 runner 继续作为 `tools/codex_strategy.py` 的底层 worker。不得把活动工作流迁入已弃用的
`integrations/agent_runtime`、`integrations/openclaw` 或 MCP surface，也不得让调用方自行拼接
环境变量、临时 ini 或长期配置来绕过该入口。
