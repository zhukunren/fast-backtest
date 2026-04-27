"""Shared runtime surface constants for Engine V2 adapter boundaries."""
from __future__ import annotations


RUNTIME_ADAPTER_SURFACE = "v2_internal_non_fixed_runtime_adapter"
RUNTIME_ADAPTER_CONTRACT = "RuntimeAdapterRequest_to_RuntimeAdapterResult"
RUNTIME_ADAPTER_ENTRYPOINT = "engine_v2.adapters.runtime.run_runtime_adapter"
RUNTIME_UNDERLYING_RUNNER = "run_backtest_v2"
RUNTIME_RESULT_COUNT_FIELDS = (
    "order_count",
    "fill_count",
    "event_count",
    "ledger_row_count",
    "position_count",
    "rejection_count",
)
PRODUCTION_RUNTIME_SURFACE = "production_runtime_surface"
DEFAULT_ENTRYPOINT_SURFACE = "default_entrypoint_surface"
MAIN_PROJECT_RUNTIME_CHAIN_SURFACE = "main_project_runtime_chain"
MAIN_PROJECT_CLI_ENTRYPOINT_SURFACE = "main_project_cli_entrypoint"
WEB_SURFACE = "web_surface"
AI_SURFACE = "ai_surface"
BLOCKED_RUNTIME_SURFACES = (
    PRODUCTION_RUNTIME_SURFACE,
    DEFAULT_ENTRYPOINT_SURFACE,
    MAIN_PROJECT_RUNTIME_CHAIN_SURFACE,
    MAIN_PROJECT_CLI_ENTRYPOINT_SURFACE,
    WEB_SURFACE,
    AI_SURFACE,
)


__all__ = [
    "AI_SURFACE",
    "BLOCKED_RUNTIME_SURFACES",
    "DEFAULT_ENTRYPOINT_SURFACE",
    "MAIN_PROJECT_CLI_ENTRYPOINT_SURFACE",
    "MAIN_PROJECT_RUNTIME_CHAIN_SURFACE",
    "PRODUCTION_RUNTIME_SURFACE",
    "RUNTIME_ADAPTER_CONTRACT",
    "RUNTIME_ADAPTER_ENTRYPOINT",
    "RUNTIME_ADAPTER_SURFACE",
    "RUNTIME_RESULT_COUNT_FIELDS",
    "RUNTIME_UNDERLYING_RUNNER",
    "WEB_SURFACE",
]
