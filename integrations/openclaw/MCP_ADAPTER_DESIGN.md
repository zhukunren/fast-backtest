# OpenClaw MCP Adapter Design

This note describes the lowest-risk path from the current local HTTP bridge to a future MCP-compatible integration. The current implementation intentionally ships the HTTP bridge first because it needs no extra dependency and can reuse the same shared runtime helpers.

## Current state

Today the repo now provides:

- a CLI bridge in `integrations/openclaw/cli_adapter.py`
- a workflow helper in `integrations/openclaw/strategy_workflow.py`
- a local HTTP bridge in `integrations/openclaw/local_http_adapter.py`
- shared runtime helpers in `integrations/openclaw/runtime.py`

That is enough for OpenClaw or any local orchestrator that can:

- execute shell commands
- parse JSON from stdout
- or call localhost HTTP endpoints

## Why MCP is deferred

A native MCP server would add at least one more protocol/runtime surface. In this repo, that should happen only after the tool contract is frozen by real OpenClaw usage. Shipping the HTTP bridge first keeps complexity down and avoids creating an adapter that nobody actually uses.

## Stable tool surface to preserve

Any future MCP server should expose the same semantic tools as the current HTTP bridge:

1. `health`
2. `validate_strategy`
3. `run_backtest`
4. `init_strategy`
5. `full_strategy_workflow`

The tool inputs should stay close to the current JSON payloads so the runtime helpers do not need a second translation layer.

## Recommended MCP shape

### Tool: `health`

Input: none

Output: same payload as `GET /health`

### Tool: `validate_strategy`

Input:

```json
{
  "module": "strategy_library.generated.openclaw_demo_alpha",
  "protocol_path": "",
  "output_root": ""
}
```

### Tool: `run_backtest`

Input:

```json
{
  "module": "strategy_library.generated.openclaw_demo_alpha",
  "start_time": "20240101",
  "end_time": "20240131",
  "overrides": {
    "run.run_mode": "curve"
  }
}
```

### Tool: `init_strategy`

Input:

```json
{
  "strategy_name": "demo_alpha",
  "template": "basic",
  "overwrite": false
}
```

### Tool: `full_strategy_workflow`

Input:

```json
{
  "strategy_name": "demo_alpha",
  "template": "basic",
  "overwrite": false,
  "start_time": "20240101",
  "end_time": "20240131",
  "overrides": {}
}
```

## Implementation rule

If an MCP server is added later, it should call `integrations/openclaw/runtime.py` directly and must not re-implement:

- strategy scaffolding
- validation report mapping
- backtest result summarization
- override parsing

That keeps HTTP, CLI, and MCP on top of the same small glue layer.

## Rollout suggestion

1. use the CLI bridge first for agent prompting and shell-based automation
2. if OpenClaw prefers HTTP, use the local HTTP bridge next
3. only add a true MCP server after the tool names and payloads stop changing

This preserves the project rule for this debt line: new integration capability is allowed only when it does not add extra complexity to the main runtime chain.
