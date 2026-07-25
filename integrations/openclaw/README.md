# OpenClaw Integration

> **Deprecated compatibility surface (2026-07-14).** OpenClaw 不再是本仓库的主动
> agent 或推荐编排入口。Codex 是唯一主动 agent；新策略研究使用
> `tools/codex_strategy.py`、`tools/codex_campaign.py` 和
> `docs/agent/CODEX_ONLY_WORKFLOW.md`。本目录只保留旧脚本、示例和 payload 兼容，不再扩展
> workflow、HTTP 或 MCP 能力。

Deprecation owner 是 `V1 architecture maintainers`；since 是 `2026-07-14`，复核与到期日期
均为 `2027-01-14`。

This folder keeps a standalone integration surface for OpenClaw. It does not change the default V1 CLI, and it does not mix the still-incubating V2 CLI into the main entrypoint.

Everything below is retained for compatibility and historical reference. It is
not the current operating procedure.

## Files

- `integrations/openclaw/cli_adapter.py` - machine-friendly CLI bridge for health, validation, and backtest calls
- `integrations/openclaw/strategy_workflow.py` - scaffold -> validate -> backtest workflow for generated strategies
- `integrations/openclaw/local_http_adapter.py` - local HTTP bridge for automation tools that prefer JSON over shell stdout
- `integrations/openclaw/runtime.py` - shared repo-local glue around stable V1 entrypoints

## Why this folder exists

- keep OpenClaw integration isolated from the default runtime chain
- reuse stable V1 entrypoints instead of inventing a second execution stack
- provide machine-readable JSON results for orchestration agents
- avoid coupling OpenClaw work to the Web server or to the V2 incubation track

## CLI bridge

Health:

```powershell
python integrations/openclaw/cli_adapter.py health
```

Validate one strategy:

```powershell
python integrations/openclaw/cli_adapter.py validate `
  --module strategy_library.builtin.offline_smoke
```

Run one backtest:

```powershell
python integrations/openclaw/cli_adapter.py backtest `
  --module strategy_library.builtin.offline_smoke `
  --start-time 20240101 `
  --end-time 20240131
```

Optional config overrides are accepted as repeated `--override key=value` items. JSON literals such as `true`, `false`, numbers, and quoted strings are parsed automatically.

## Strategy workflow

Create or reuse a generated strategy file from the canonical template:

```powershell
python integrations/openclaw/strategy_workflow.py init `
  --strategy-name demo_alpha `
  --template basic
```

Run scaffold -> validate -> backtest in one call:

```powershell
python integrations/openclaw/strategy_workflow.py full `
  --strategy-name demo_alpha `
  --template basic `
  --start-time 20240101 `
  --end-time 20240131
```

兼容调用生成的文件仍落在 `strategy_library/generated/openclaw_<name>.py`；该行为仅为旧脚本
保留，不构成当前策略研究建议。

## Local HTTP bridge

Start the server:

```powershell
python integrations/openclaw/local_http_adapter.py --host 127.0.0.1 --port 8765
```

Routes:

- `GET /health`
- `POST /validate`
- `POST /backtest`
- `POST /workflow/init`
- `POST /workflow/full`

The compatibility server keeps health checks responsive while execution is in
progress. `/validate`, `/backtest`, and `/workflow/full` share one non-blocking
execution slot because the V1 process reset boundary is serialized. A second
execution request receives HTTP `409` with `status=busy`,
`error_code=session_busy`, and `retryable=true`; callers should retry later.

Example request:

```json
{
  "module": "strategy_library.builtin.offline_smoke",
  "start_time": "20240101",
  "end_time": "20240131",
  "overrides": {
    "run.run_mode": "curve"
  }
}
```

## JSON contract

All adapters return JSON to stdout or over HTTP. The contract is intentionally small:

- `ok` - overall boolean result
- `status` - session status such as `completed`, `failed`, or `skipped`
- `reason` - failure reason when available
- `module` - strategy module that was executed
- `run_id` - V1 session run id for backtests
- `summary_preview` / `net_value_preview` - small previews for agent reasoning without dumping full CSVs
- CLI、workflow 和 HTTP JSON 响应顶层均包含统一 `deprecation` 对象；既有
  `status` / `phase` 字段不变

兼容命令和 HTTP route 已由自动化合同冻结；只修复兼容缺陷，不新增命令、route 或工作流。

## Notes

- backtests use the stable V1 session service under `app/backtest_session_service.py`
- validation uses `app/strategy_validation_service.py`
- same-process validation/backtest execution is serialized; use separate worker processes for parallel throughput
- strategy modules still must export `class Strategy(BaseStrategy)`
- this folder is a repo-local adapter layer, not a new engine
