"""Machine-readable capability registry for Codex-authored strategies."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable


REGISTRY_VERSION = "1.2"
SCHEMA_VERSION = "1.0"
SUPPORTED_PROFILES = ("factor", "panel", "rule")
COMMON_FAILURES_RECIPE = "strategies/authoring/recipes/common_failures.md"


@dataclass(frozen=True, slots=True)
class Capability:
    capability_id: str
    title: str
    summary: str
    profiles: tuple[str, ...]
    default_profiles: tuple[str, ...] = ()
    hooks: tuple[str, ...] = ()
    author_hooks: tuple[str, ...] = ()
    framework_surfaces: tuple[str, ...] = ()
    meta_keys: tuple[str, ...] = ()
    depends_on: tuple[str, ...] = ()
    requires_any: tuple[str, ...] = ()
    conflicts_with: tuple[str, ...] = ()
    prerequisites: tuple[str, ...] = ()
    recipe: str = ""

    def to_payload(self) -> dict[str, Any]:
        recipes = sorted(
            {item for item in (self.recipe, COMMON_FAILURES_RECIPE) if item},
            key=str.casefold,
        )
        return {
            "id": self.capability_id,
            "title": self.title,
            "summary": self.summary,
            "profiles": list(self.profiles),
            "default_profiles": list(self.default_profiles),
            "hooks": list(self.hooks),
            "author_hooks": list(self.author_hooks),
            "framework_surfaces": list(self.framework_surfaces),
            "meta_keys": list(self.meta_keys),
            "depends_on": list(self.depends_on),
            "requires_any": list(self.requires_any),
            "conflicts_with": list(self.conflicts_with),
            "prerequisites": list(self.prerequisites),
            "recipe": self.recipe,
            "recipes": recipes,
        }


_ALL_PROFILES = SUPPORTED_PROFILES
_CAPABILITIES = (
    Capability(
        capability_id="board_membership",
        title="Board membership",
        summary="Restrict new-buy candidates to explicit board constituents.",
        profiles=_ALL_PROFILES,
        hooks=(),
        meta_keys=("require_board_member", "board_index_codes"),
        prerequisites=("Set at least one explicit board_index_codes value.",),
        recipe="strategies/authoring/recipes/capability_selection.md",
    ),
    Capability(
        capability_id="board_timing",
        title="Board timing",
        summary="Filter new buys with a causal signal built from explicit board indices.",
        profiles=_ALL_PROFILES,
        hooks=("build_board_timing_signal", "build_board_time_ok"),
        author_hooks=("build_board_timing_signal",),
        framework_surfaces=("build_board_time_ok",),
        meta_keys=("use_board_timing", "board_index_codes", "board_timing_columns"),
        prerequisites=(
            "Set at least one explicit board_index_codes value.",
            "Return a boolean Series aligned to the board input index.",
        ),
        recipe="strategies/authoring/recipes/capability_selection.md",
    ),
    Capability(
        capability_id="drawdown_risk",
        title="Drawdown risk scaling",
        summary="Enable engine-owned drawdown-based scaling for new positions.",
        profiles=_ALL_PROFILES,
        meta_keys=(
            "risk_control.enable_dd",
            "risk_control.warn_dd",
            "risk_control.danger_dd",
            "risk_control.lock_dd",
            "risk_control.dd_ratios",
        ),
        prerequisites=(
            "Choose finite thresholds with lock_dd <= danger_dd <= warn_dd <= 0.",
            "Provide four non-negative dd_ratios in normal, warning, danger, lock order.",
        ),
        recipe="strategies/authoring/recipes/risk_controls.md",
    ),
    Capability(
        capability_id="extra_price_columns",
        title="Extra price columns",
        summary="Request optional source columns in addition to the base daily price frame.",
        profiles=_ALL_PROFILES,
        meta_keys=("price_columns", "required_fields"),
        prerequisites=("Confirm every requested column exists in the configured data source.",),
        recipe="strategies/authoring/recipes/data_fields.md",
    ),
    Capability(
        capability_id="index_timing",
        title="Index timing",
        summary="Filter new buys with a causal index-level timing signal.",
        profiles=_ALL_PROFILES,
        hooks=("build_index_timing_signal", "build_time_ok"),
        author_hooks=("build_index_timing_signal",),
        framework_surfaces=("build_time_ok",),
        meta_keys=("use_index_timing", "index_code", "index_timing_columns"),
        prerequisites=("Choose an index code and return a boolean Series aligned to its input index.",),
        recipe="strategies/authoring/recipes/capability_selection.md",
    ),
    Capability(
        capability_id="market_breadth",
        title="Market breadth",
        summary="Aggregate per-stock source features by date and inject market-level columns.",
        profiles=_ALL_PROFILES,
        hooks=("market_feature_sources", "build_market_features"),
        author_hooks=("market_feature_sources",),
        framework_surfaces=("build_market_features_hook", "build_market_features"),
        meta_keys=("use_market_features", "market_aggregate_specs"),
        prerequisites=(
            "Each source_col is causal and computable from one stock at a time.",
            "Use a derived source name; keys, OHLCV, standard signals, and framework-internal columns are reserved.",
            "Each output_col is unique and is not a source or rank output column.",
            "Choose agg from mean, sum, median, count, min, max, or std.",
            "Aggregates coerce to numeric and exclude NaN; count counts non-NaN rows. Emit explicit 0/1 values when a breadth ratio needs the full available-row denominator.",
        ),
        recipe="strategies/authoring/recipes/capability_selection.md",
    ),
    Capability(
        capability_id="market_passthrough",
        title="Market feature passthrough",
        summary="Inject declared per-stock market-source columns without ranking or aggregation.",
        profiles=_ALL_PROFILES,
        hooks=("market_feature_sources", "build_market_features"),
        author_hooks=("market_feature_sources",),
        framework_surfaces=("build_market_features_hook", "build_market_features"),
        meta_keys=("use_market_features", "market_feature_passthrough_cols"),
        requires_any=("market_breadth", "market_rank"),
        prerequisites=(
            "Declare only columns returned by market_feature_sources().",
            "Use author-owned derived names; keys, OHLCV, standard signals, and framework-internal columns are reserved.",
        ),
        recipe="strategies/authoring/recipes/capability_selection.md",
    ),
    Capability(
        capability_id="market_rank",
        title="Cross-sectional market rank",
        summary="Rank causal per-stock source features across the same trade date.",
        profiles=_ALL_PROFILES,
        hooks=("market_feature_sources", "build_market_features"),
        author_hooks=("market_feature_sources",),
        framework_surfaces=("build_market_features_hook", "build_market_features"),
        meta_keys=("use_market_features", "market_rank_specs"),
        prerequisites=(
            "Use a source feature rather than the final TopN priority column.",
            "Use derived source/output names; keys, OHLCV, standard signals, and framework-internal columns are reserved.",
            "Do not compute a cross-sectional rank inside a single-stock frame.",
        ),
        recipe="strategies/authoring/recipes/capability_selection.md",
    ),
    Capability(
        capability_id="nav_risk",
        title="NAV risk scaling",
        summary="Enable engine-owned NAV-level scaling for new positions.",
        profiles=_ALL_PROFILES,
        meta_keys=(
            "risk_control.enable_nv",
            "risk_control.nv_warn",
            "risk_control.nv_danger",
            "risk_control.nv_clear",
            "risk_control.nv_ratios",
        ),
        prerequisites=(
            "Choose finite thresholds with 0 <= nv_clear <= nv_danger <= nv_warn.",
            "Provide four non-negative nv_ratios in normal, warning, danger, clear order.",
        ),
        recipe="strategies/authoring/recipes/risk_controls.md",
    ),
    Capability(
        capability_id="panel_features",
        title="Panel features",
        summary="Build causal whole-market features while preserving panel keys, rows, order, and prices.",
        profiles=("panel",),
        default_profiles=("panel",),
        hooks=("build_panel_features",),
        author_hooks=("build_panel_features",),
        framework_surfaces=("TemplateRuntime.create_strategy_class",),
        prerequisites=(
            "Preserve every trade_date and stock_code row in its original order.",
            "Sort by stock_code and trade_date before grouped shift or rolling operations.",
        ),
        recipe="strategies/authoring/recipes/signal_lifecycle.md",
    ),
    Capability(
        capability_id="panel_signals",
        title="Panel signals",
        summary="Generate raw signal intent on a full panel through the public signal guardrail.",
        profiles=("panel",),
        default_profiles=("panel",),
        hooks=("build_panel_signals",),
        author_hooks=("build_panel_signals",),
        framework_surfaces=("TemplateRuntime.create_strategy_class", "finalize_signals"),
        prerequisites=(
            "Return all key rows in their original order.",
            "Call trading.signal_guardrails.finalize_signals() instead of writing signal columns.",
            "Set runtime override panel.use_signal_hook=true (INI: [panel] use_panel_signal_hook=1; environment: PRICE_PANEL_USE_PANEL_SIGNAL_HOOK=1).",
            "Provide a full price-panel source; otherwise the runner uses the per-stock fallback.",
        ),
        recipe="strategies/authoring/recipes/signal_lifecycle.md",
    ),
    Capability(
        capability_id="research_contract",
        title="Research contract",
        summary="Record a falsifiable hypothesis, data assumptions, regimes, and an IS/OOS plan.",
        profiles=_ALL_PROFILES,
        default_profiles=(),
        meta_keys=(
            "name",
            "hypothesis",
            "required_fields",
            "universe_assumption",
            "validation",
            "expected_market_regimes",
            "sort_spec",
            "portfolio_num_j",
            "portfolio_num_i",
        ),
        prerequisites=(
            "Complete promotion placeholders before promotion or sealed validation.",
            "Choose positive integer portfolio_num_j and portfolio_num_i values; TopN is their product.",
            "Complete STRATEGY_SEMANTICS and STRATEGY_DESCRIPTION so they describe the implemented candidate.",
        ),
        recipe="strategies/authoring/recipes/data_fields.md",
    ),
    Capability(
        capability_id="time_series_rules",
        title="Single-stock time-series rules",
        summary="Build causal per-stock features, entry/exit intent, and TopN priority.",
        profiles=_ALL_PROFILES,
        default_profiles=_ALL_PROFILES,
        hooks=("build_strategy_signals", "trade_function"),
        author_hooks=(
            "feature_engine",
            "entry_exit_rules",
            "priority_score",
            "factor_engine",
            "factor_entry_exit_rules",
            "stock_feature_engine",
            "stock_entry_exit_rules",
            "stock_priority_score",
        ),
        framework_surfaces=("build_strategy_signals", "trade_function"),
        prerequisites=("Sort by trade_date before shift, rolling, or pct_change operations.",),
        recipe="strategies/authoring/recipes/signal_lifecycle.md",
    ),
)

_REGISTRY = {item.capability_id: item for item in _CAPABILITIES}
if tuple(sorted(_REGISTRY, key=str.casefold)) != tuple(item.capability_id for item in _CAPABILITIES):
    raise RuntimeError("Capability registry must be sorted by capability id.")

_PROFILE_DEFAULTS = {
    profile: tuple(
        item.capability_id
        for item in _CAPABILITIES
        if profile in item.default_profiles
    )
    for profile in SUPPORTED_PROFILES
}


def _require_profile(profile: str) -> str:
    normalized = str(profile or "").strip().casefold()
    if normalized not in SUPPORTED_PROFILES:
        raise ValueError(
            f"Unknown strategy profile {profile!r}; expected one of {list(SUPPORTED_PROFILES)}"
        )
    return normalized


def _requested_ids(requested: Iterable[str] | str | None) -> tuple[str, ...]:
    if requested is None:
        return ()
    raw_items = requested.split(",") if isinstance(requested, str) else requested
    normalized = {
        str(item).strip().casefold()
        for item in raw_items
        if str(item).strip()
    }
    unknown = sorted(normalized - set(_REGISTRY), key=str.casefold)
    if unknown:
        raise ValueError(f"Unknown strategy capabilities: {unknown}")
    return tuple(sorted(normalized, key=str.casefold))


def list_capabilities() -> tuple[str, ...]:
    """Return stable, sorted capability identifiers."""
    return tuple(sorted(_REGISTRY, key=str.casefold))


def capability_payload(capability_id: str | None = None) -> dict[str, Any]:
    """Return a JSON-serializable registry payload or one capability record."""
    if capability_id is None:
        return {
            "schema_version": SCHEMA_VERSION,
            "registry_version": REGISTRY_VERSION,
            "profiles": {
                profile: {"default_capabilities": list(_PROFILE_DEFAULTS[profile])}
                for profile in SUPPORTED_PROFILES
            },
            "capabilities": [_REGISTRY[item].to_payload() for item in list_capabilities()],
        }

    normalized = str(capability_id or "").strip().casefold()
    capability = _REGISTRY.get(normalized)
    if capability is None:
        raise ValueError(f"Unknown strategy capability: {capability_id!r}")
    payload = capability.to_payload()
    payload["registry_version"] = REGISTRY_VERSION
    return payload


def resolve_capabilities(
    profile: str,
    requested: Iterable[str] | str | None = (),
    excluded: Iterable[str] | str | None = (),
) -> tuple[str, ...]:
    """Resolve profile defaults and hard dependencies, then validate constraints."""
    normalized_profile = _require_profile(profile)
    requested_ids = set(_requested_ids(requested))
    excluded_ids = set(_requested_ids(excluded))
    overlap = sorted(requested_ids & excluded_ids, key=str.casefold)
    if overlap:
        raise ValueError(f"Capabilities cannot be both requested and excluded: {overlap}")
    selected = set(_PROFILE_DEFAULTS[normalized_profile])
    selected.update(requested_ids)
    unavailable_exclusions = sorted(excluded_ids - selected, key=str.casefold)
    if unavailable_exclusions:
        raise ValueError(
            "Cannot exclude capabilities that are not selected by the profile or request: "
            f"{unavailable_exclusions}"
        )
    required_defaults = {"time_series_rules"}
    required_exclusions = sorted(excluded_ids & required_defaults, key=str.casefold)
    if required_exclusions:
        raise ValueError(f"Cannot exclude required authoring capabilities: {required_exclusions}")
    selected.difference_update(excluded_ids)

    if normalized_profile == "panel" and not selected.intersection({"panel_features", "panel_signals"}):
        raise ValueError("Panel profile requires panel_features or panel_signals")

    changed = True
    while changed:
        changed = False
        for capability_id in tuple(selected):
            capability = _REGISTRY[capability_id]
            if normalized_profile not in capability.profiles:
                raise ValueError(
                    f"Capability {capability_id!r} is not available for profile "
                    f"{normalized_profile!r}; supported profiles: {list(capability.profiles)}"
                )
            for dependency in capability.depends_on:
                if dependency in excluded_ids:
                    raise ValueError(
                        f"Capability {capability_id!r} requires excluded dependency {dependency!r}"
                    )
                if dependency not in selected:
                    selected.add(dependency)
                    changed = True

    for capability_id in sorted(selected, key=str.casefold):
        capability = _REGISTRY[capability_id]
        if normalized_profile not in capability.profiles:
            raise ValueError(
                f"Dependency {capability_id!r} is not available for profile {normalized_profile!r}"
            )
        if capability.requires_any and not selected.intersection(capability.requires_any):
            raise ValueError(
                f"Capability {capability_id!r} requires at least one of "
                f"{list(capability.requires_any)}"
            )
        conflicts = sorted(selected.intersection(capability.conflicts_with), key=str.casefold)
        if conflicts:
            raise ValueError(f"Capability {capability_id!r} conflicts with {conflicts}")

    return tuple(sorted(selected, key=str.casefold))


__all__ = [
    "REGISTRY_VERSION",
    "SCHEMA_VERSION",
    "SUPPORTED_PROFILES",
    "capability_payload",
    "list_capabilities",
    "resolve_capabilities",
]
