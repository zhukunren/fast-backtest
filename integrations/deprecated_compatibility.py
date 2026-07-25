from __future__ import annotations

from types import MappingProxyType
from typing import Any


DEPRECATION_OWNER = "V1 architecture maintainers"
DEPRECATED_SINCE = "2026-07-14"
DEPRECATION_REVIEW_ON = "2027-01-14"
DEPRECATION_EXPIRES_ON = "2027-01-14"
CANONICAL_REPLACEMENTS = (
    "tools/codex_strategy.py",
    "tools/codex_campaign.py",
    "docs/agent/CODEX_ONLY_WORKFLOW.md",
)
DEPRECATION_METADATA = MappingProxyType({
    "status": "deprecated_compatibility",
    "owner": DEPRECATION_OWNER,
    "since": DEPRECATED_SINCE,
    "review_on": DEPRECATION_REVIEW_ON,
    "expires_on": DEPRECATION_EXPIRES_ON,
    "canonical_replacements": CANONICAL_REPLACEMENTS,
})

AGENT_RUNTIME_CLI_COMMANDS = (
    "health",
    "preflight",
    "init-strategy",
    "validate",
    "backtest",
    "offline-smoke",
    "compare-runs",
    "promote",
)
AGENT_RUNTIME_MCP_COMMANDS = (
    "stdio",
    "list-tools",
    "call-tool",
)
AGENT_RUNTIME_MCP_TOOLS = (
    "health",
    "preflight",
    "init_strategy",
    "run_validation",
    "run_backtest",
    "run_offline_smoke",
    "compare_runs",
    "promote_candidate",
)
OPENCLAW_CLI_COMMANDS = (
    "health",
    "validate",
    "backtest",
)
OPENCLAW_WORKFLOW_COMMANDS = (
    "init",
    "run",
    "full",
)
OPENCLAW_HTTP_ROUTES = (
    ("GET", "/health"),
    ("POST", "/validate"),
    ("POST", "/backtest"),
    ("POST", "/workflow/init"),
    ("POST", "/workflow/full"),
)


def build_deprecation_metadata() -> dict[str, Any]:
    return {
        key: value
        for key, value in DEPRECATION_METADATA.items()
        if key != "canonical_replacements"
    } | {
        "canonical_replacements": list(CANONICAL_REPLACEMENTS),
    }


def with_deprecation_metadata(payload: dict[str, Any]) -> dict[str, Any]:
    result = dict(payload)
    result["deprecation"] = build_deprecation_metadata()
    return result


__all__ = [
    "AGENT_RUNTIME_CLI_COMMANDS",
    "AGENT_RUNTIME_MCP_COMMANDS",
    "AGENT_RUNTIME_MCP_TOOLS",
    "CANONICAL_REPLACEMENTS",
    "DEPRECATION_EXPIRES_ON",
    "DEPRECATION_METADATA",
    "DEPRECATION_OWNER",
    "DEPRECATION_REVIEW_ON",
    "DEPRECATED_SINCE",
    "OPENCLAW_CLI_COMMANDS",
    "OPENCLAW_HTTP_ROUTES",
    "OPENCLAW_WORKFLOW_COMMANDS",
    "build_deprecation_metadata",
    "with_deprecation_metadata",
]
