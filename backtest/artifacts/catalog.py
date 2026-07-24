"""Backend artifact catalog for schema-v2 generation publication."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import PurePosixPath
from types import MappingProxyType
from typing import Mapping

from core.artifact_schema import ARTIFACT_SCHEMA_VERSION


@dataclass(frozen=True, slots=True)
class ArtifactCatalogEntry:
    owner: str
    schema_version: int
    writer: str
    reader: str
    generation_rule: str = "immutable_copy"


_REPORTING_WRITER = "backtest.reporting"
_GENERATION_READER = "backtest.artifacts.resolve_current_generation"
_PROTOCOL_WRITER = "app.run_protocol_artifacts"
_WEB_CACHE_WRITER = "web.library_runtime"
_WEB_CACHE_READER = "web.cache_generation"

ARTIFACT_CATALOG: Mapping[str, ArtifactCatalogEntry] = MappingProxyType(
    {
        "artifact_manifest": ArtifactCatalogEntry(
            owner="app.session_metadata",
            schema_version=ARTIFACT_SCHEMA_VERSION,
            writer=_PROTOCOL_WRITER,
            reader=_GENERATION_READER,
        ),
        "backtest_summary": ArtifactCatalogEntry(
            owner="backtest.reporting",
            schema_version=ARTIFACT_SCHEMA_VERSION,
            writer=_REPORTING_WRITER,
            reader=_GENERATION_READER,
        ),
        "compiled_plan": ArtifactCatalogEntry(
            owner="app.session_metadata",
            schema_version=ARTIFACT_SCHEMA_VERSION,
            writer=_PROTOCOL_WRITER,
            reader=_GENERATION_READER,
        ),
        "decision_artifacts": ArtifactCatalogEntry(
            owner="backtest.decisions",
            schema_version=ARTIFACT_SCHEMA_VERSION,
            writer=_REPORTING_WRITER,
            reader=_GENERATION_READER,
        ),
        "diagnostics": ArtifactCatalogEntry(
            owner="app.diagnostics_service",
            schema_version=ARTIFACT_SCHEMA_VERSION,
            writer="app.diagnostics_service",
            reader=_GENERATION_READER,
        ),
        "experiments": ArtifactCatalogEntry(
            owner="core.experiment_registry",
            schema_version=ARTIFACT_SCHEMA_VERSION,
            writer="core.experiment_registry",
            reader=_GENERATION_READER,
        ),
        "execution_ledger": ArtifactCatalogEntry(
            owner="backtest.result",
            schema_version=ARTIFACT_SCHEMA_VERSION,
            writer=_REPORTING_WRITER,
            reader=_GENERATION_READER,
        ),
        "execution_summary": ArtifactCatalogEntry(
            owner="backtest.result",
            schema_version=ARTIFACT_SCHEMA_VERSION,
            writer=_REPORTING_WRITER,
            reader=_GENERATION_READER,
        ),
        "market_state": ArtifactCatalogEntry(
            owner="backtest.reporting",
            schema_version=ARTIFACT_SCHEMA_VERSION,
            writer=_REPORTING_WRITER,
            reader=_GENERATION_READER,
        ),
        "net_value": ArtifactCatalogEntry(
            owner="backtest.result",
            schema_version=ARTIFACT_SCHEMA_VERSION,
            writer=_REPORTING_WRITER,
            reader=_GENERATION_READER,
        ),
        "processed_frames": ArtifactCatalogEntry(
            owner="backtest.result",
            schema_version=ARTIFACT_SCHEMA_VERSION,
            writer=_REPORTING_WRITER,
            reader=_GENERATION_READER,
        ),
        "research_audit": ArtifactCatalogEntry(
            owner="app.session_metadata",
            schema_version=ARTIFACT_SCHEMA_VERSION,
            writer=_PROTOCOL_WRITER,
            reader=_GENERATION_READER,
        ),
        "robustness_report": ArtifactCatalogEntry(
            owner="app.diagnostics_service",
            schema_version=ARTIFACT_SCHEMA_VERSION,
            writer=_PROTOCOL_WRITER,
            reader=_GENERATION_READER,
        ),
        "run_events": ArtifactCatalogEntry(
            owner="core.run_events",
            schema_version=ARTIFACT_SCHEMA_VERSION,
            writer="core.run_events",
            reader="core.run_events",
            generation_rule="external_append_only",
        ),
        "run_log": ArtifactCatalogEntry(
            owner="core.logging",
            schema_version=ARTIFACT_SCHEMA_VERSION,
            writer="core.logging",
            reader="core.logging",
            generation_rule="external_append_only",
        ),
        "run_metadata": ArtifactCatalogEntry(
            owner="app.session_metadata",
            schema_version=ARTIFACT_SCHEMA_VERSION,
            writer="core.run_metadata",
            reader=_GENERATION_READER,
        ),
        "single_price": ArtifactCatalogEntry(
            owner="backtest.reporting",
            schema_version=ARTIFACT_SCHEMA_VERSION,
            writer="backtest.reporting.single_stock_outputs",
            reader=_GENERATION_READER,
        ),
        "single_signal": ArtifactCatalogEntry(
            owner="backtest.reporting",
            schema_version=ARTIFACT_SCHEMA_VERSION,
            writer="backtest.reporting.single_stock_outputs",
            reader=_GENERATION_READER,
        ),
        "single_trades": ArtifactCatalogEntry(
            owner="backtest.reporting",
            schema_version=ARTIFACT_SCHEMA_VERSION,
            writer="backtest.reporting.single_stock_outputs",
            reader=_GENERATION_READER,
        ),
        "strategy_spec": ArtifactCatalogEntry(
            owner="core.strategy_spec",
            schema_version=ARTIFACT_SCHEMA_VERSION,
            writer="core.strategy_spec",
            reader=_GENERATION_READER,
        ),
        "trading_frames": ArtifactCatalogEntry(
            owner="backtest.result",
            schema_version=ARTIFACT_SCHEMA_VERSION,
            writer=_REPORTING_WRITER,
            reader=_GENERATION_READER,
        ),
        "web_cache_daily_holdings": ArtifactCatalogEntry(
            owner="web.strategy_library",
            schema_version=ARTIFACT_SCHEMA_VERSION,
            writer=_WEB_CACHE_WRITER,
            reader=_WEB_CACHE_READER,
        ),
        "web_cache_market_state": ArtifactCatalogEntry(
            owner="web.strategy_library",
            schema_version=ARTIFACT_SCHEMA_VERSION,
            writer=_WEB_CACHE_WRITER,
            reader=_WEB_CACHE_READER,
        ),
        "web_cache_meta": ArtifactCatalogEntry(
            owner="web.strategy_library",
            schema_version=ARTIFACT_SCHEMA_VERSION,
            writer=_WEB_CACHE_WRITER,
            reader=_WEB_CACHE_READER,
        ),
        "web_cache_net_value": ArtifactCatalogEntry(
            owner="web.strategy_library",
            schema_version=ARTIFACT_SCHEMA_VERSION,
            writer=_WEB_CACHE_WRITER,
            reader=_WEB_CACHE_READER,
        ),
        "web_cache_position_changes": ArtifactCatalogEntry(
            owner="web.strategy_library",
            schema_version=ARTIFACT_SCHEMA_VERSION,
            writer=_WEB_CACHE_WRITER,
            reader=_WEB_CACHE_READER,
        ),
        "web_cache_positions": ArtifactCatalogEntry(
            owner="web.strategy_library",
            schema_version=ARTIFACT_SCHEMA_VERSION,
            writer=_WEB_CACHE_WRITER,
            reader=_WEB_CACHE_READER,
        ),
        "web_cache_trades": ArtifactCatalogEntry(
            owner="web.strategy_library",
            schema_version=ARTIFACT_SCHEMA_VERSION,
            writer=_WEB_CACHE_WRITER,
            reader=_WEB_CACHE_READER,
        ),
    }
)

_NAME_SUFFIX_RULES = (
    ("_artifact_manifest.json", "artifact_manifest"),
    ("_compiled_plan.json", "compiled_plan"),
    ("_audit_research.json", "research_audit"),
    ("_robustness.json", "robustness_report"),
    ("_diagnostics.json", "diagnostics"),
)
_ROOT_FILE_RULES = {
    "backtest_summary.csv": "backtest_summary",
    "market_state.json": "market_state",
    "strategy_spec.json": "strategy_spec",
}
_CATEGORY_RULES = {
    "return_date": "trading_frames",
    "return_date_with_returns": "processed_frames",
}


def catalog_entry(key: str) -> ArtifactCatalogEntry:
    try:
        return ARTIFACT_CATALOG[str(key)]
    except KeyError as exc:
        raise ValueError(f"artifact catalog key is not registered: {key!r}") from exc


def _net_value_catalog_key(name: str) -> str:
    if name == "merged_net_value_with_sum.csv":
        return "net_value"
    if name in {"portfolio_orders.csv", "portfolio_fills.csv", "portfolio_daily_state.csv"}:
        return "execution_ledger"
    return "execution_summary"


def _category_catalog_key(category: str, name: str) -> str | None:
    if category == "signal_data":
        return "single_signal" if name.endswith("_signal.csv") else "decision_artifacts"
    if category == "stock_data" and name.endswith("_data.csv"):
        return "single_price"
    if category == "trade_data" and name.endswith("_trades.csv"):
        return "single_trades"
    if category == "net_value_unique_date":
        return _net_value_catalog_key(name)
    return _CATEGORY_RULES.get(category)


def infer_catalog_key(relative_path: str) -> str:
    path = PurePosixPath(str(relative_path).replace("\\", "/"))
    name = path.name.casefold()
    parts = tuple(part.casefold() for part in path.parts)

    for suffix, catalog_key in _NAME_SUFFIX_RULES:
        if name.endswith(suffix):
            return catalog_key
    if name.startswith("run_events_") and name.endswith(".jsonl"):
        return "run_events"
    if parts and parts[0] == "run_meta" and name.endswith(".json"):
        return "run_metadata"
    if parts and parts[0] == "logs":
        return "run_log"
    if parts and parts[0] == "experiments":
        return "experiments"
    root_rule = _ROOT_FILE_RULES.get(name)
    if root_rule is not None:
        return root_rule
    category_rule = _category_catalog_key(parts[0] if parts else "", name)
    if category_rule is not None:
        return category_rule
    raise ValueError(f"artifact path has no catalog entry: {relative_path!r}")


__all__ = [
    "ARTIFACT_CATALOG",
    "ArtifactCatalogEntry",
    "catalog_entry",
    "infer_catalog_key",
]
