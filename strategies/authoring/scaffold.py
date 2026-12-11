"""Compose neutral strategy scaffolds from profile and capability contracts."""

from __future__ import annotations

import ast
import hashlib
import keyword
import pprint
import re
import stat
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, Iterable

from core.strategy_catalog import generated_source_path, research_strategy_directory

from .capabilities import (
    REGISTRY_VERSION,
    SUPPORTED_PROFILES,
    capability_payload,
    resolve_capabilities,
    unavailable_runtime_capabilities,
)
from .requirements import STANDARD_RUNTIME_ID, standard_runtime_payload

SCAFFOLD_SCHEMA_VERSION = "2.0"
PROJECT_ROOT = Path(__file__).resolve().parents[2]
LOCAL_DRAFT_DIR = PROJECT_ROOT / "workspace" / "strategy_drafts"
_PRODUCT_GENERATED_DIR = PROJECT_ROOT / "strategy_library" / "generated"
_RESEARCH_DIR = research_strategy_directory(PROJECT_ROOT)
GENERATED_STRATEGY_DIR = (
    _RESEARCH_DIR if _RESEARCH_DIR.is_dir() and _RESEARCH_DIR.resolve() == _RESEARCH_DIR else _PRODUCT_GENERATED_DIR
)
SKELETON_DIR = Path(__file__).resolve().parent / "skeletons"

_SAFE_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{0,79}$")
_BASE_FIELDS = ["trade_date", "stock_code", "open", "high", "low", "close", "volume"]


def _validate_strategy_name(name: str) -> str:
    normalized = str(name or "").strip()
    if not _SAFE_NAME_RE.fullmatch(normalized) or keyword.iskeyword(normalized):
        raise ValueError(
            "Strategy name must be a lowercase Python module identifier, start with a letter, "
            "and contain at most 80 letters, digits, or underscores"
        )
    return normalized


def _resolve_output_path(name: str, output_path: str | Path | None, *, workspace_draft: bool = False) -> Path:
    configured = Path(LOCAL_DRAFT_DIR if workspace_draft else GENERATED_STRATEGY_DIR)
    root = configured.resolve()
    if workspace_draft and root != configured.absolute():
        raise ValueError("The local strategy draft directory must be inside the checkout without directory links")
    product_target = _PRODUCT_GENERATED_DIR / f"{name}.py"
    research_workspace = not workspace_draft and root == _RESEARCH_DIR
    existing = generated_source_path(product_target, PROJECT_ROOT) if research_workspace else product_target
    if output_path is None:
        target = existing if research_workspace and existing.is_file() else root / f"{name}.py"
    else:
        requested = Path(output_path)
        if workspace_draft and requested.parent == Path("workspace/strategy_drafts"):
            target = root / requested.name
        elif not workspace_draft and (
            requested.is_relative_to("research/strategies") or requested.parent == Path("strategy_library/generated")
        ):
            target = PROJECT_ROOT / requested
        else:
            target = requested if requested.is_absolute() else root / requested
        if (workspace_draft or research_workspace) and target.absolute() != target.resolve():
            raise ValueError(f"Strategy scaffold output must stay inside {root}")
        target = target.resolve()

    if target.suffix.casefold() != ".py":
        raise ValueError("Strategy scaffold output must be a .py file")
    if target.name != f"{name}.py":
        raise ValueError(f"Output filename must match the strategy name: {name}.py")
    known_product = research_workspace and target == product_target
    experiment = (
        research_workspace
        and target.parent.parent == root
        and target.parent.name.isidentifier()
        and not target.parent.name.startswith("_")
    )
    if target.parent != root and not known_product and not experiment:
        raise ValueError(f"Strategy scaffold output must stay inside {root} as a direct child")
    if target.resolve() != target:
        raise ValueError(f"Strategy scaffold output must stay inside {root}")
    if research_workspace and existing.is_file() and target != existing:
        raise ValueError(f"A strategy already owns this module: {existing}")
    return target


def _profile_name(profile: str) -> str:
    normalized = str(profile or "").strip().casefold()
    if normalized not in SUPPORTED_PROFILES:
        raise ValueError(f"Unknown strategy profile {profile!r}; expected {list(SUPPORTED_PROFILES)}")
    return normalized


def _strategy_meta(name: str, profile: str, selected: set[str]) -> dict[str, Any]:
    dynamic = "target_weight_decision" in selected
    sort_column = "factor_value" if profile == "factor" else "candidate_priority"
    required_fields = list(_BASE_FIELDS)
    meta: dict[str, Any] = {
        "strategy_contract_version": "2.0",
        "execution_mode": "panel",
        "feature_scope": "stock",
        "name": name,
        "required_fields": required_fields,
    }
    if not dynamic:
        meta.update({"sort_spec": [f"-{sort_column}"], "portfolio_num_j": 1, "portfolio_num_i": 1})

    if "research_contract" in selected:
        meta.update(
            {
                "hypothesis": "__REQUIRED__",
                "universe_assumption": {"source": "__REQUIRED__", "locked": "__REQUIRED__", "notes": "__REQUIRED__"},
                "validation": {
                    "train_period": ["__REQUIRED__", "__REQUIRED__"],
                    "test_period": ["__REQUIRED__", "__REQUIRED__"],
                },
                "expected_market_regimes": ["__REQUIRED__"],
            }
        )

    if "extra_price_columns" in selected:
        meta["price_columns"] = ["__REQUIRED__"]
        required_fields.append("__REQUIRED__")

    meta["use_index_timing"] = "index_timing" in selected
    if "index_timing" in selected:
        meta["index_code"] = "__REQUIRED__"
        meta["index_timing_columns"] = ["trade_date", "close", "volume", "high", "low", "open"]

    board_enabled = bool(selected.intersection({"board_membership", "board_timing"}))
    meta["use_board_timing"] = "board_timing" in selected
    meta["require_board_member"] = "board_membership" in selected
    meta["board_index_codes"] = ["__REQUIRED__"] if board_enabled else []
    if "board_timing" in selected:
        meta["board_timing_columns"] = ["trade_date", "close", "volume", "open", "high", "low"]

    risk: dict[str, Any] = {"enable_nv": "nav_risk" in selected, "enable_dd": "drawdown_risk" in selected}
    if "nav_risk" in selected:
        risk.update(
            {
                "nv_warn": "__REQUIRED__",
                "nv_danger": "__REQUIRED__",
                "nv_clear": "__REQUIRED__",
                "nv_ratios": ["__REQUIRED__", "__REQUIRED__", "__REQUIRED__", "__REQUIRED__"],
            }
        )
    if "drawdown_risk" in selected:
        risk.update(
            {
                "warn_dd": "__REQUIRED__",
                "danger_dd": "__REQUIRED__",
                "lock_dd": "__REQUIRED__",
                "dd_ratios": ["__REQUIRED__", "__REQUIRED__", "__REQUIRED__", "__REQUIRED__"],
            }
        )
    meta["risk_control"] = risk

    if "point_in_time_data" in selected:
        meta["auxiliary_data_specs"] = [
            {
                "dataset": "__REQUIRED__",
                "fields": ["__REQUIRED__"],
                "key_columns": ["stock_code"],
                "available_at_column": "available_at",
                "available_at_output_col": "aux_available_at",
                "join_policy": "asof_backward",
                "required": True,
            }
        ]
    if "reference_series" in selected:
        meta["reference_series_specs"] = [
            {
                "name": "__REQUIRED__",
                "symbol": "__REQUIRED__",
                "fields": ["close"],
                "output_prefix": "reference_",
                "join_policy": "asof_backward",
            }
        ]
    if "cross_section" in selected:
        meta["cross_section_specs"] = [
            {"source_col": "__REQUIRED__", "output_col": "__REQUIRED__", "method": "__REQUIRED__"}
        ]
    if "position_policy" in selected:
        meta["position_policy"] = {
            "min_hold_days": "__REQUIRED__",
            "max_hold_days": "__REQUIRED__",
            "stop_loss_return": "__REQUIRED__",
            "take_profit_return": "__REQUIRED__",
            "trailing_drawdown": "__REQUIRED__",
            "cooldown_after_exit_days": "__REQUIRED__",
        }
    if "portfolio_construction" in selected:
        construction = {
            "mode": "target_weight" if dynamic else "top_n",
            "rebalance_frequency": "daily",
            "cash_buffer": 0.0,
            "max_single_weight": None,
            "max_turnover": None,
            "normalize_weights": not dynamic,
        }
        if dynamic:
            construction.update(
                {
                    "allocation_method": "custom",
                    "target_exposure": 1.0,
                    "max_positions": 0,
                    "retry_policy": "next_session",
                    "decision_timing": "close",
                    "execution_timing": "next_open",
                }
            )
        meta["portfolio_construction"] = construction
    if "typed_parameters" in selected:
        meta["strategy_parameter_specs"] = {
            "lookback": {"type": "int", "default": 20, "min": 2, "max": 500, "description": "__REQUIRED__"}
        }
        meta["runtime_parameters"] = {}
    return meta


def _strategy_semantics(profile: str, selected: set[str]) -> dict[str, Any]:
    semantics: dict[str, Any] = {"strategy_type": profile, "market": "A_share", "timeframe": "daily"}
    if "research_contract" in selected:
        semantics.update(
            {"holding_period": "__REQUIRED__", "primary_signals": ["__REQUIRED__"], "risk_profile": "__REQUIRED__"}
        )
    if "target_weight_decision" in selected:
        semantics["portfolio_semantics"] = "absolute_target_weight"
    return semantics


def _strategy_description(selected: set[str]) -> dict[str, str]:
    if "research_contract" not in selected:
        return {}
    return {
        "entry": "__REQUIRED__",
        "exit": "__REQUIRED__",
        "ranking": "__REQUIRED__",
        "market_features": "__REQUIRED__",
        "risk": "__REQUIRED__",
        "data_assumptions": "__REQUIRED__",
    }


def _feature_source_hooks(profile: str) -> str:
    if profile == "panel":
        return ""
    engine = "factor_engine" if profile == "factor" else "feature_engine"
    return f"""def _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame:
    return {engine}(df)"""


def _timing_hooks(selected: set[str]) -> str:
    hooks = []
    if "index_timing" in selected:
        hooks.append("""def build_index_timing_signal(index_df: pd.DataFrame) -> pd.Series:
    # <editable id="index_timing">
    raise NotImplementedError("__REQUIRED__: implement a causal aligned index timing signal")
    # </editable>""")
    if "board_timing" in selected:
        hooks.append("""def build_board_timing_signal(board_df: pd.DataFrame) -> pd.Series:
    # <editable id="board_timing">
    raise NotImplementedError("__REQUIRED__: implement a causal aligned board timing signal")
    # </editable>""")
    return "\n\n\n".join(hooks)


def _literal(value: Any) -> str:
    return pprint.pformat(value, width=100, sort_dicts=False)


def _advanced_hooks(selected: set[str]) -> str:
    if "target_weight_decision" not in selected:
        return ""
    return """def build_target_weights(context):
    # <editable id="target_weight_decision">
    raise NotImplementedError("__REQUIRED__: return symbol-to-target-weight mapping")
    # </editable>"""


def _dynamic_feature_hooks(profile: str) -> str:
    if profile == "panel":
        return """def _compute_features(panel: PanelView) -> FeatureBatch:
    # <editable id="panel_features">
    raise NotImplementedError(
        "__REQUIRED__: return a causal bool eligible array aligned to the full panel"
    )
    # </editable>"""
    function_name = "factor_engine" if profile == "factor" else "feature_engine"
    output_hint = "factor/eligibility" if profile == "factor" else "eligibility/score"
    return f"""def {function_name}(df: pd.DataFrame) -> pd.DataFrame:
    # <editable id="target_weight_features">
    df = df.copy()
    grouped = df.groupby("stock_code", sort=False)
    _ = grouped
    raise NotImplementedError(
        "__REQUIRED__: produce a causal bool eligible column and optional {output_hint} columns"
    )
    # </editable>"""


def _imports(profile: str, selected: set[str]) -> str:
    dynamic = "target_weight_decision" in selected
    libraries = ["import numpy as np"] if profile == "panel" else []
    if profile != "panel" or selected.intersection({"index_timing", "board_timing"}):
        libraries.append("import pandas as pd")
    names = ["BaseStrategy", "FeatureBatch", "PanelView"]
    if not dynamic:
        names.append("SignalBatch")
    if profile != "panel":
        names.append("compute_feature_batch")
        if not dynamic:
            names.append("compute_signal_batch")
    if "index_timing" in selected:
        names.append("build_index_time_ok")
    if "board_timing" in selected:
        names.append("build_board_time_ok as _build_board_time_ok")
    if "typed_parameters" in selected:
        names.append("resolve_declared_parameters")
    plain = sorted(
        (name for name in names if " as " not in name), key=lambda name: (name[0].islower(), name.casefold())
    )
    public = "from strategies.api import (\n    " + ",\n    ".join(plain) + ",\n)"
    for name in sorted((name for name in names if " as " in name), key=str.casefold):
        public += "\nfrom strategies.api import " + name
    return "\n".join(libraries) + "\n\n" + public


def _panel_hooks(profile: str) -> str:
    if profile == "panel":
        return "\n\n\n".join((_read_skeleton("panel_features.py.tmpl"), _read_skeleton("panel_signals.py.tmpl")))
    return ""


def _runtime_wiring(profile: str, selected: set[str]) -> str:
    dynamic = "target_weight_decision" in selected
    feature_body = (
        "        return _compute_features(panel)"
        if profile == "panel"
        else "        return compute_feature_batch(panel, _compute_panel_features, strategy_meta=self.STRATEGY_META)"
    )
    timing_wrappers = []
    bindings = []
    if "index_timing" in selected:
        timing_wrappers.append("""def build_time_ok(stock_code: str) -> pd.DataFrame:
    return build_index_time_ok(
        strategy_meta=STRATEGY_META,
        build_index_timing_signal=build_index_timing_signal,
        stock_code=stock_code,
    )""")
        bindings.append("    build_time_ok = staticmethod(build_time_ok)")
    if "board_timing" in selected:
        timing_wrappers.append("""def build_board_time_ok(board_code: str) -> pd.DataFrame:
    return _build_board_time_ok(
        strategy_meta=STRATEGY_META,
        build_board_timing_signal=build_board_timing_signal,
        board_code=board_code,
    )""")
        bindings.append("    build_board_time_ok = staticmethod(build_board_time_ok)")
    if dynamic:
        decision_methods = "    build_target_weights = staticmethod(build_target_weights)"
    else:
        signal_body = (
            "        return _compute_signals(panel)"
            if profile == "panel"
            else "        return compute_signal_batch(panel, _compute_panel_signals)"
        )
        decision_methods = f"    def compute_signals(self, panel: PanelView) -> SignalBatch:\n{signal_body}"
        if bindings:
            decision_methods += "\n\n" + "\n".join(bindings)
    prefix = "\n\n\n".join(timing_wrappers)
    if prefix:
        prefix += "\n\n\n"
    return f"""{prefix}class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION

    def compute_features(self, panel: PanelView) -> FeatureBatch:
{feature_body}

{decision_methods}"""


def _parameter_binding(selected: set[str]) -> str:
    if "typed_parameters" not in selected:
        return ""
    return "PARAMETERS = resolve_declared_parameters(STRATEGY_META)"


def _read_skeleton(name: str) -> str:
    path = SKELETON_DIR / name
    return path.read_text(encoding="utf-8").rstrip()


def _render_strategy(name: str, profile: str, capabilities: tuple[str, ...]) -> str:
    selected = set(capabilities)
    dynamic = "target_weight_decision" in selected
    base = _read_skeleton("base.py.tmpl")
    profile_hooks = (
        _dynamic_feature_hooks(profile)
        if dynamic
        else ""
        if profile == "panel"
        else _read_skeleton(f"{profile}.py.tmpl")
    )
    replacements = {
        "{{PROFILE}}": profile,
        "{{REGISTRY_VERSION}}": REGISTRY_VERSION,
        "{{CAPABILITY_LIST}}": ", ".join(capabilities),
        "{{IMPORTS}}": _imports(profile, selected),
        "{{STRATEGY_META}}": _literal(_strategy_meta(name, profile, selected)),
        "{{PARAMETER_BINDING}}": _parameter_binding(selected),
        "{{STRATEGY_SEMANTICS}}": _literal(_strategy_semantics(profile, selected)),
        "{{STRATEGY_DESCRIPTION}}": _literal(_strategy_description(selected)),
        "{{PROFILE_HOOKS}}": profile_hooks,
        "{{PANEL_HOOKS}}": "" if dynamic else _panel_hooks(profile),
        "{{FEATURE_SOURCE_HOOKS}}": _feature_source_hooks(profile),
        "{{TIMING_HOOKS}}": "" if dynamic else _timing_hooks(selected),
        "{{ADVANCED_HOOKS}}": _advanced_hooks(selected),
        "{{RUNTIME_WIRING}}": _runtime_wiring(profile, selected),
    }
    rendered = base
    for token, value in replacements.items():
        rendered = rendered.replace(token, value)
    unresolved = sorted(set(re.findall(r"\{\{[A-Z_]+\}\}", rendered)), key=str.casefold)
    if unresolved:
        raise RuntimeError(f"Unresolved scaffold template tokens: {unresolved}")
    rendered = rendered.rstrip() + "\n"
    ast.parse(rendered, filename=f"{name}.py")
    return rendered


def _recipe_paths(capabilities: tuple[str, ...]) -> list[str]:
    recipes: set[str] = set()
    for capability_id in capabilities:
        record = capability_payload(capability_id)
        raw_recipes = record.get("recipes") or [record.get("recipe", "")]
        if isinstance(raw_recipes, str):
            raw_recipes = [raw_recipes]
        if isinstance(raw_recipes, (list, tuple, set)):
            recipes.update(str(recipe).strip() for recipe in raw_recipes if str(recipe).strip())
    return sorted(recipes, key=str.casefold)


def scaffold_strategy(
    name: str,
    profile: str = "rule",
    capabilities: Iterable[str] | str | None = (),
    excluded_capabilities: Iterable[str] | str | None = (),
    output_path: str | Path | None = None,
    force: bool = False,
    runtime_id: str = STANDARD_RUNTIME_ID,
    allow_unavailable_runtime: bool = False,
    portfolio_engine: str | None = None,
    run_mode: str | None = None,
    execution=None,
    *,
    workspace_draft: bool = False,
) -> dict[str, Any]:
    """Generate one neutral strategy module and return its reproducible manifest."""
    strategy_name = _validate_strategy_name(name)
    normalized_profile = _profile_name(profile)
    resolved_capabilities = resolve_capabilities(normalized_profile, capabilities, excluded_capabilities)
    runtime_payload = standard_runtime_payload(
        runtime_id, portfolio_engine=portfolio_engine, run_mode=run_mode, execution=execution
    )
    normalized_runtime_id = str(runtime_payload["id"])
    unavailable = unavailable_runtime_capabilities(
        resolved_capabilities,
        runtime_id=normalized_runtime_id,
        portfolio_engine=portfolio_engine,
        run_mode=run_mode,
        execution=execution,
    )
    if not isinstance(allow_unavailable_runtime, bool):
        raise TypeError("allow_unavailable_runtime must be a bool")
    if unavailable and not allow_unavailable_runtime:
        raise ValueError(
            f"runtime {normalized_runtime_id!r} cannot execute selected capabilities: {unavailable}; "
            "set allow_unavailable_runtime=True only for schema or programmatic-runtime work"
        )
    if not isinstance(workspace_draft, bool):
        raise TypeError("workspace_draft must be a bool")
    target = _resolve_output_path(strategy_name, output_path, workspace_draft=workspace_draft)
    source = _render_strategy(strategy_name, normalized_profile, resolved_capabilities)

    if not isinstance(force, bool):
        raise TypeError("force must be a bool")
    existed = target.exists()
    if existed and not force:
        raise FileExistsError(f"Strategy scaffold already exists: {target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    if force:
        # Publish a new inode. An existing file may also be linked to a separate strategy.
        with TemporaryDirectory(prefix=".scaffold-", dir=target.parent) as staging:
            replacement = Path(staging) / target.name
            replacement.write_text(source, encoding="utf-8", newline="\n")
            try:
                permissions = target.stat(follow_symlinks=False).st_mode
            except FileNotFoundError:
                pass
            else:
                replacement.chmod(stat.S_IMODE(permissions))
            replacement.replace(target)
    else:
        with target.open("x", encoding="utf-8", newline="\n") as handle:
            handle.write(source)

    namespace = "workspace.strategy_drafts" if workspace_draft else "strategy_library.generated"
    module_name = f"{namespace}.{strategy_name}"
    digest = hashlib.sha256(source.encode("utf-8")).hexdigest()
    manifest = {
        "schema_version": SCAFFOLD_SCHEMA_VERSION,
        "registry_version": REGISTRY_VERSION,
        "name": strategy_name,
        "profile": normalized_profile,
        "runtime_id": normalized_runtime_id,
        "portfolio_engine": str(portfolio_engine or "").strip().casefold(),
        "run_mode": str(run_mode or "").strip().casefold(),
        "runtime_unavailable_capabilities": {key: list(value) for key, value in unavailable.items()},
        "module": module_name,
        "capabilities": list(resolved_capabilities),
        "excluded_capabilities": list(
            sorted(
                {
                    str(item).strip().casefold()
                    for item in (
                        excluded_capabilities.split(",")
                        if isinstance(excluded_capabilities, str)
                        else excluded_capabilities or ()
                    )
                    if str(item).strip()
                },
                key=str.casefold,
            )
        ),
        "recipes": _recipe_paths(resolved_capabilities),
        "reference_examples": [
            f"strategies/templates/examples/capabilities/{item}.py" for item in resolved_capabilities
        ],
        "placeholders": ["__REQUIRED__", "NotImplementedError"],
        "generated_file": target.name,
        "sha256": digest,
    }
    return {
        "schema_version": SCAFFOLD_SCHEMA_VERSION,
        "status": "overwritten" if existed else "created",
        "created": not existed,
        "overwritten": existed,
        "path": str(target),
        "module": module_name,
        "manifest": manifest,
    }


__all__ = ["GENERATED_STRATEGY_DIR", "SCAFFOLD_SCHEMA_VERSION", "scaffold_strategy"]
