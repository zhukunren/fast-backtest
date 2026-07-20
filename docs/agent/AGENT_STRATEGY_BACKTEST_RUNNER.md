# Agent Strategy Backtest Runner

> **Internal worker contract (2026-07-14).** Codex 是唯一主动 agent；新流程从
> `tools/codex_strategy.py` 调用本 runner。本文只定义底层参数和产物，不定义
> 另一个 agent 或决策入口。

本文档冻结 `tools/agent_strategy_backtest.py` 的当前用途和边界。它是 Codex 隔离入口调用的单候选底层 runner，用于把“策略文件 -> 静态检查 -> 主链回测 -> 结构化结果”收口成一条可复现路径。

## 定位

`agent_strategy_backtest.py` 不实现新的回测引擎。它只做编排：

```text
strategy_library/generated/<candidate>.py
-> tools.strategy_static_check
-> app.backtest_session_service.run_backtest_session_with_overrides()
-> backtest.orchestration.run_backtest()
-> backtest.result.RunResult
-> output/agent_strategy_runs/<candidate_run>/
```

默认边界：

- 只接受 `strategy_library/generated/` 下的策略，除非显式传 `--allow-outside-generated`。
- 不修改仓库根目录的 `config.ini`。
- 不修改 `config/config.ini` 或 `config/config.local.ini`。
- 不接受包含 `password/token/secret/api_key` 等敏感字段的 `--override`。
- 通用 `--override mysql.*=...` 仍被拒绝；行情库和补充行情列只能通过受控的
  `--mysql-stock-db`、`--mysql-daily-fields` 参数传入。
- 默认 `panel.source=parquet`，使 agent 高频研究不依赖 MySQL 密码。

重要定位：

- Codex 是 agent 核心，可以阅读完整源码、日志、CSV、run metadata 和所有中间产物。
- 本 runner 写出的 JSON 是稳定索引和证据摘要，不是 Codex 的能力边界。
- `summary.suggested_decision` 是默认建议；Codex 可以在读取更多证据后覆盖该建议，但必须说明原因。
- `--strict-contract` 只建议用于候选晋级、报告或发布前复核，不作为日常策略探索默认门槛。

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
- `--strict-contract` 会把缺失 `name/hypothesis/required_fields/universe_assumption/validation/expected_market_regimes` 等研究契约字段视为不可晋级，但不阻止已完成的回测产物落盘。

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

需要直接读取 MySQL 单股表时，使用一等参数，而不是修改本地 ini：

```powershell
python tools/agent_strategy_backtest.py `
  --module strategy_library.generated.weekly_assess_alpha `
  --start-time 20240101 `
  --end-time 20260717 `
  --panel-source off `
  --mysql-stock-db stock_week_data `
  --mysql-daily-fields amount,pct_chg,pre_close `
  --n-jobs auto `
  --override run.run_mode=assess `
  --min-win-rate 0.65
```

`--mysql-stock-db` 和 `--mysql-daily-fields` 只接受由英文字母、数字、下划线组成的
MySQL identifier；它们不会接收 host、user、password 等连接凭据。省略
`--mysql-daily-fields` 时保留基础配置中的补充行情列，显式传空字符串时清空该列表。

在 `run.run_mode=assess` 下，`--min-win-rate` 使用 assess 总交易口径的胜率：
`收益率为正的交易笔数 / 交易笔数`。为保持 objective 协议兼容，该值也映射到
`metrics.actual_segment_win_rate`；原始 assess 字段同时写入 `assess_*` 和 `topn_*` 指标。

## 产物

默认输出目录：

```text
output/agent_strategy_runs/<module_slug>_<YYYYMMDD_HHMMSS>/
```

核心文件：

- `request.json`：本轮请求、窗口、panel source、目标约束。
- `precheck.json`：策略路径、是否存在、是否位于 `generated`。
- `static_check.json`：策略静态检查完整结果。
- `overrides.json`：传给主链的非敏感运行覆盖。
- `metrics.json`：最终净值、累计收益、最大回撤、胜率、交易数和阶段耗时。
- `assess_summary.json`：仅 assess 运行生成，保存 `summary_df` 的列名与记录；其路径同时出现在 `summary.assess_summary_path` 和 `summary.artifacts.assess_summary_path`。
- `strategy_spec.json`：`portfolio_num_j/i`、`sort_spec`、市场特征和风控声明。
- `contract_check.json`：策略 `STRATEGY_META` 研究契约检查结果。
- `protocol.json`：从主链 run metadata 和协议产物提取的股票池、审计、稳健性、实验登记和 artifact 路径摘要。
- `objective.json`：每条目标约束的实际值、阈值和是否通过。
- `summary.json`：总入口，包含以上关键字段、`run_id/log_path/run_meta_dir`，以及本轮建议性的 `suggested_decision/suggested_next_action`。

运行时主链产物位于：

```text
output/agent_strategy_runs/<module_slug>_<time>/runtime/
```

其中 `runtime/logs/` 和 `runtime/run_meta/` 对应主项目常规日志与元信息。

## 状态语义

`summary.json` 顶层字段：

- `ok=true, status=completed`：主链回测完成。是否满足目标看 `objective.passed`。
- `status=precheck_failed`：策略文件不存在或默认目录边界不满足。
- `status=static_check_failed`：静态检查存在 error，未进入真实回测。
- `status=override_failed`：配置覆盖解析或安全校验失败。
- `status=runtime_exception`：主链执行阶段抛出异常。
- `status=failed`：主链返回空结果。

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

## 与 main.py 的关系

`main.py` 仍是人工直接运行完整项目的主入口。agent runner 的价值是把 `main.py` 背后的同一条 session 主链包成机器可读、目录隔离、默认安全的接口。

未来 agent 演化时，优先把这个 runner 的语义迁移进 `integrations/agent_runtime` 或 MCP tool surface，而不是让 agent 自己拼环境变量、改临时 ini 或直接写长期配置。
