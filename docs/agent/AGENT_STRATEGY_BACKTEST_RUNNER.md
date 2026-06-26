# Agent Strategy Backtest Runner

本文档冻结 `tools/agent_strategy_backtest.py` 的当前用途和边界。它是 agent 生成单个候选策略后的默认回测入口，用于把“策略文件 -> 静态检查 -> 主链回测 -> 结构化结果”收口成一条可复现路径。

## 定位

`agent_strategy_backtest.py` 不实现新的回测引擎。它只做编排：

```text
strategy_library/generated/<candidate>.py
-> tools.strategy_static_check
-> app.backtest_session_service.run_backtest_session_with_overrides()
-> backtest.portfolio_runner.run_portfolio_backtest_result()
-> output/agent_strategy_runs/<candidate_run>/
```

默认边界：

- 只接受 `strategy_library/generated/` 下的策略，除非显式传 `--allow-outside-generated`。
- 不读取或写入 `config.ini.ini`。
- 不修改 `config/config.ini` 或 `config/config.local.ini`。
- 不接受包含 `password/token/secret/api_key` 等敏感字段的 `--override`。
- 默认 `panel.source=parquet`，使 agent 高频研究不依赖 MySQL 密码。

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

- `request.json`：本轮请求、窗口、panel source、目标约束。
- `precheck.json`：策略路径、是否存在、是否位于 `generated`。
- `static_check.json`：策略静态检查完整结果。
- `overrides.json`：传给主链的非敏感运行覆盖。
- `metrics.json`：最终净值、累计收益、最大回撤、胜率、交易数和阶段耗时。
- `strategy_spec.json`：`portfolio_num_j/i`、`sort_spec`、市场特征和风控声明。
- `objective.json`：每条目标约束的实际值、阈值和是否通过。
- `summary.json`：总入口，包含以上关键字段和 `run_id/log_path/run_meta_dir`。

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

CLI exit code：

- `0`：`summary.ok=true`。
- `1`：任一失败状态。

## 与 main.py 的关系

`main.py` 仍是人工直接运行完整项目的主入口。agent runner 的价值是把 `main.py` 背后的同一条 session 主链包成机器可读、目录隔离、默认安全的接口。

未来 agent 演化时，优先把这个 runner 的语义迁移进 `integrations/agent_runtime` 或 MCP tool surface，而不是让 agent 自己拼环境变量、改临时 ini 或直接写长期配置。
