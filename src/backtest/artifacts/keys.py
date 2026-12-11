"""Artifact catalog key constants.

Centralized string literals for all artifact catalog keys used throughout the
backtest system. Using these constants prevents typos and enables IDE
autocomplete at artifact writer/reader call sites.
"""

__all__ = [
    "ARTIFACT_MANIFEST",
    "BACKTEST_SUMMARY",
    "COMPILED_PLAN",
    "DECISION_ARTIFACTS",
    "DIAGNOSTICS",
    "EXPERIMENTS",
    "EXECUTION_LEDGER",
    "EXECUTION_SUMMARY",
    "MARKET_STATE",
    "NET_VALUE",
    "PROCESSED_FRAMES",
    "RESEARCH_AUDIT",
    "ROBUSTNESS_REPORT",
    "RUN_EVENTS",
    "RUN_LOG",
    "RUN_METADATA",
    "SINGLE_PRICE",
    "SINGLE_SIGNAL",
    "SINGLE_TRADES",
    "STRATEGY_SPEC",
    "TARGET_WEIGHT_INTENTS",
    "TARGET_WEIGHT_POSITIONS",
    "TARGET_WEIGHT_PROGRAM",
    "TARGET_WEIGHT_TARGETS",
    "TRADING_FRAMES",
    "WEB_CACHE_BENCHMARK",
    "WEB_CACHE_DAILY_HOLDINGS",
    "WEB_CACHE_MARKET_STATE",
    "WEB_CACHE_META",
    "WEB_CACHE_NET_VALUE",
    "WEB_CACHE_POSITION_CHANGES",
    "WEB_CACHE_POSITIONS",
    "WEB_CACHE_TRADES",
]

# Core backtest artifacts
ARTIFACT_MANIFEST = "artifact_manifest"
BACKTEST_SUMMARY = "backtest_summary"
COMPILED_PLAN = "compiled_plan"
DECISION_ARTIFACTS = "decision_artifacts"
DIAGNOSTICS = "diagnostics"
EXPERIMENTS = "experiments"
EXECUTION_LEDGER = "execution_ledger"
EXECUTION_SUMMARY = "execution_summary"
MARKET_STATE = "market_state"
NET_VALUE = "net_value"
PROCESSED_FRAMES = "processed_frames"
RESEARCH_AUDIT = "research_audit"
ROBUSTNESS_REPORT = "robustness_report"
RUN_EVENTS = "run_events"
RUN_LOG = "run_log"
RUN_METADATA = "run_metadata"

# Single-strategy artifacts
SINGLE_PRICE = "single_price"
SINGLE_SIGNAL = "single_signal"
SINGLE_TRADES = "single_trades"

# Strategy specification
STRATEGY_SPEC = "strategy_spec"
TARGET_WEIGHT_INTENTS = "target_weight_intents"
TARGET_WEIGHT_POSITIONS = "target_weight_positions"
TARGET_WEIGHT_PROGRAM = "target_weight_program"
TARGET_WEIGHT_TARGETS = "target_weight_targets"

# Trading data
TRADING_FRAMES = "trading_frames"

# Web cache artifacts
WEB_CACHE_BENCHMARK = "web_cache_benchmark"
WEB_CACHE_DAILY_HOLDINGS = "web_cache_daily_holdings"
WEB_CACHE_MARKET_STATE = "web_cache_market_state"
WEB_CACHE_META = "web_cache_meta"
WEB_CACHE_NET_VALUE = "web_cache_net_value"
WEB_CACHE_POSITION_CHANGES = "web_cache_position_changes"
WEB_CACHE_POSITIONS = "web_cache_positions"
WEB_CACHE_TRADES = "web_cache_trades"
