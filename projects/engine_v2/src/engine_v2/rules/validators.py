"""Validation helpers for Engine V2 rule productization."""
from __future__ import annotations

from typing import Any, Iterable, Mapping, Sequence

from engine_v2.core.errors import InvalidEngineRequestError
from engine_v2.rules.models import RuleProfileSpec
from engine_v2.rules.schema import (
    RULE_PROFILE_ALLOWED_ADD_POSITION_MODES,
    RULE_PROFILE_ALLOWED_ADD_SIZING_MODES,
    RULE_PROFILE_ALLOWED_APPROVAL_STATUS,
    RULE_PROFILE_ALLOWED_BUY_TIMING,
    RULE_PROFILE_ALLOWED_DEPTH_MODE,
    RULE_PROFILE_ALLOWED_ENTRY_MODES,
    RULE_PROFILE_ALLOWED_MANAGED_EXIT_MODES,
    RULE_PROFILE_ALLOWED_MISSING_POLICY,
    RULE_PROFILE_ALLOWED_ORDER_TYPES,
    RULE_PROFILE_ALLOWED_PORTFOLIO_POLICIES,
    RULE_PROFILE_ALLOWED_REBALANCE_MODES,
    RULE_PROFILE_ALLOWED_REDUCE_MODES,
    RULE_PROFILE_ALLOWED_RUNTIME_MODE,
    RULE_PROFILE_ALLOWED_RUNTIME_SCOPE,
    RULE_PROFILE_ALLOWED_SELL_TIMING,
    RULE_PROFILE_ALLOWED_TIF,
    RULE_PROFILE_ALLOWED_TIMING,
    RULE_PROFILE_IMPLEMENTED_ADD_POSITION_MODES,
    RULE_PROFILE_IMPLEMENTED_ADD_SIZING_MODES,
    RULE_PROFILE_IMPLEMENTED_ENTRY_MODES,
    RULE_PROFILE_IMPLEMENTED_MANAGED_EXIT_MODES,
    RULE_PROFILE_IMPLEMENTED_PORTFOLIO_POLICIES,
    RULE_PROFILE_IMPLEMENTED_REBALANCE_MODES,
    RULE_PROFILE_IMPLEMENTED_REDUCE_MODES,
    RULE_PROFILE_PORTFOLIO_FIELD_DEFAULTS,
    RULE_PROFILE_REQUIRED_METADATA_FIELDS,
    RULE_PROFILE_SECTION_KEYS,
)


def validate_rule_profile_schema(spec: RuleProfileSpec) -> dict[str, Any]:
    metadata = spec.metadata
    for field_name in RULE_PROFILE_REQUIRED_METADATA_FIELDS:
        value = getattr(metadata, field_name)
        if isinstance(value, str):
            if not value.strip():
                raise InvalidEngineRequestError(f"RuleProfileSpec.metadata.{field_name} must be non-empty.")
        elif value is None:
            raise InvalidEngineRequestError(f"RuleProfileSpec.metadata.{field_name} must be provided.")

    if metadata.runtime_scope not in RULE_PROFILE_ALLOWED_RUNTIME_SCOPE:
        raise InvalidEngineRequestError(
            f"RuleProfileSpec.metadata.runtime_scope={metadata.runtime_scope!r} is unsupported."
        )
    if int(metadata.template_version) <= 0:
        raise InvalidEngineRequestError("RuleProfileSpec.metadata.template_version must be positive.")
    if metadata.approval_status not in RULE_PROFILE_ALLOWED_APPROVAL_STATUS:
        raise InvalidEngineRequestError(
            f"RuleProfileSpec.metadata.approval_status={metadata.approval_status!r} is unsupported."
        )
    if metadata.approval_status == "approved":
        if metadata.approved_by is None or not str(metadata.approved_by).strip():
            raise InvalidEngineRequestError(
                "RuleProfileSpec.metadata.approved_by must be provided when approval_status='approved'."
            )
        if metadata.approval_note is None or not str(metadata.approval_note).strip():
            raise InvalidEngineRequestError(
                "RuleProfileSpec.metadata.approval_note must be provided when approval_status='approved'."
            )
    if metadata.approval_status == "draft" and metadata.approved_by not in (None, ""):
        raise InvalidEngineRequestError(
            "RuleProfileSpec.metadata.approved_by must be empty when approval_status='draft'."
        )
    if metadata.approval_status == "draft" and metadata.approval_note not in (None, ""):
        raise InvalidEngineRequestError(
            "RuleProfileSpec.metadata.approval_note must be empty when approval_status='draft'."
        )
    if metadata.approval_status == "deprecated":
        if metadata.approved_by is None or not str(metadata.approved_by).strip():
            raise InvalidEngineRequestError(
                "RuleProfileSpec.metadata.approved_by must be provided when approval_status='deprecated'."
            )
        if metadata.approval_note is None or not str(metadata.approval_note).strip():
            raise InvalidEngineRequestError(
                "RuleProfileSpec.metadata.approval_note must be provided when approval_status='deprecated'."
            )

    _validate_mapping_keys(spec)
    _validate_enum_value(
        section="portfolio",
        field_name="policy",
        value=spec.portfolio.get("policy"),
        allowed=RULE_PROFILE_ALLOWED_PORTFOLIO_POLICIES,
    )
    _validate_enum_value(
        section="portfolio",
        field_name="entry_mode",
        value=_portfolio_field(spec, "entry_mode"),
        allowed=RULE_PROFILE_ALLOWED_ENTRY_MODES,
    )
    _validate_enum_value(
        section="portfolio",
        field_name="sizing_method",
        value=spec.portfolio.get("sizing_method"),
        allowed=("equal_weight",),
    )
    _validate_enum_value(
        section="portfolio",
        field_name="cash_allocation",
        value=spec.portfolio.get("cash_allocation"),
        allowed=("buying_power_equal_weight",),
    )
    _validate_enum_value(
        section="portfolio",
        field_name="entry_capacity_mode",
        value=spec.portfolio.get("entry_capacity_mode"),
        allowed=("fixed_slots", "unbounded"),
    )
    _validate_enum_value(
        section="portfolio",
        field_name="replacement_policy",
        value=spec.portfolio.get("replacement_policy"),
        allowed=("exit_releases_slot", "none"),
    )
    _validate_enum_value(
        section="portfolio",
        field_name="add_position_mode",
        value=_portfolio_field(spec, "add_position_mode"),
        allowed=RULE_PROFILE_ALLOWED_ADD_POSITION_MODES,
    )
    _validate_enum_value(
        section="portfolio",
        field_name="add_sizing_mode",
        value=_portfolio_field(spec, "add_sizing_mode"),
        allowed=RULE_PROFILE_ALLOWED_ADD_SIZING_MODES,
    )
    _validate_enum_value(
        section="portfolio",
        field_name="reduce_mode",
        value=_portfolio_field(spec, "reduce_mode"),
        allowed=RULE_PROFILE_ALLOWED_REDUCE_MODES,
    )
    _validate_enum_value(
        section="portfolio",
        field_name="rebalance_mode",
        value=_portfolio_field(spec, "rebalance_mode"),
        allowed=RULE_PROFILE_ALLOWED_REBALANCE_MODES,
    )
    _validate_enum_value(
        section="portfolio",
        field_name="managed_exit_mode",
        value=_portfolio_field(spec, "managed_exit_mode"),
        allowed=RULE_PROFILE_ALLOWED_MANAGED_EXIT_MODES,
    )
    _require_positive_int(spec.portfolio.get("top_n"), "portfolio.top_n")
    _require_positive_int(spec.portfolio.get("max_positions"), "portfolio.max_positions")
    _require_non_negative_int(_portfolio_field(spec, "max_add_count"), "portfolio.max_add_count")
    _require_non_negative_int(_portfolio_field(spec, "hold_n_days"), "portfolio.hold_n_days")
    _require_non_negative_number(_portfolio_field(spec, "take_profit_pct"), "portfolio.take_profit_pct")
    _require_non_negative_number(_portfolio_field(spec, "stop_loss_pct"), "portfolio.stop_loss_pct")
    _require_non_negative_number(_portfolio_field(spec, "trailing_stop_pct"), "portfolio.trailing_stop_pct")
    _require_non_negative_int(
        _portfolio_field(spec, "cooldown_after_exit_days"),
        "portfolio.cooldown_after_exit_days",
    )
    _require_positive_number(_portfolio_field(spec, "pyramid_step_pct"), "portfolio.pyramid_step_pct")
    _require_positive_number(_portfolio_field(spec, "pyramid_add_pct"), "portfolio.pyramid_add_pct")
    _require_non_negative_number(
        _portfolio_field(spec, "rebalance_tolerance_pct"),
        "portfolio.rebalance_tolerance_pct",
    )
    _require_positive_number(_portfolio_field(spec, "risk_drawdown_pct"), "portfolio.risk_drawdown_pct")
    _require_positive_number(_portfolio_field(spec, "risk_reduce_pct"), "portfolio.risk_reduce_pct")
    if float(_portfolio_field(spec, "risk_reduce_pct")) > 1.0:
        raise InvalidEngineRequestError("portfolio.risk_reduce_pct must be less than or equal to 1.")
    _validate_grid_schema_constraints(spec)
    _validate_pyramid_schema_constraints(spec)
    _validate_rebalance_schema_constraints(spec)
    _validate_risk_overlay_schema_constraints(spec)
    _validate_add_position_schema_constraints(spec)
    _validate_managed_exit_schema_constraints(spec)
    _validate_enum_sequence(
        section="execution",
        field_name="supported_order_types",
        values=spec.execution.get("supported_order_types", ()),
        allowed=RULE_PROFILE_ALLOWED_ORDER_TYPES,
    )
    _validate_enum_sequence(
        section="execution",
        field_name="supported_tif",
        values=spec.execution.get("supported_tif", ()),
        allowed=RULE_PROFILE_ALLOWED_TIF,
    )
    _validate_enum_value(
        section="execution",
        field_name="timing",
        value=spec.execution.get("timing"),
        allowed=RULE_PROFILE_ALLOWED_TIMING,
    )
    _validate_optional_enum_value(
        section="execution",
        field_name="buy_timing",
        value=spec.execution.get("buy_timing"),
        allowed=RULE_PROFILE_ALLOWED_BUY_TIMING,
    )
    _validate_optional_enum_value(
        section="execution",
        field_name="sell_timing",
        value=spec.execution.get("sell_timing"),
        allowed=RULE_PROFILE_ALLOWED_SELL_TIMING,
    )
    _validate_enum_value(
        section="tradability",
        field_name="missing_tradability_policy",
        value=spec.tradability.get("missing_tradability_policy"),
        allowed=RULE_PROFILE_ALLOWED_MISSING_POLICY,
    )
    _validate_enum_value(
        section="short_borrow",
        field_name="missing_borrow_policy",
        value=spec.short_borrow.get("missing_borrow_policy"),
        allowed=RULE_PROFILE_ALLOWED_MISSING_POLICY,
    )
    _validate_enum_value(
        section="liquidity",
        field_name="depth_mode",
        value=spec.liquidity.get("depth_mode"),
        allowed=RULE_PROFILE_ALLOWED_DEPTH_MODE,
    )
    _require_positive_int(spec.execution.get("lot_size"), "execution.lot_size")
    _require_positive_number(spec.execution.get("max_volume_fraction"), "execution.max_volume_fraction")
    _require_non_negative_number(spec.execution.get("slippage_bps"), "execution.slippage_bps")
    _require_non_negative_number(
        spec.fees_taxes.get("commission_rate", 0.0),
        "fees_taxes.commission_rate",
    )
    _require_non_negative_number(
        spec.fees_taxes.get("min_commission", 0.0),
        "fees_taxes.min_commission",
    )
    _require_non_negative_number(
        spec.fees_taxes.get("stamp_duty_rate", 0.0),
        "fees_taxes.stamp_duty_rate",
    )

    return {
        "status": "ok",
        "checked_sections": sorted(RULE_PROFILE_SECTION_KEYS, key=str.casefold),
        "template_id": metadata.template_id,
        "template_version": metadata.template_version,
    }


def validate_rule_profile_semantics(
    spec: RuleProfileSpec,
    *,
    runtime_mode: str,
) -> dict[str, Any]:
    if runtime_mode not in RULE_PROFILE_ALLOWED_RUNTIME_MODE:
        raise InvalidEngineRequestError(f"runtime_mode={runtime_mode!r} is unsupported.")

    order_types = tuple(spec.execution.get("supported_order_types", ()))
    tif_values = tuple(spec.execution.get("supported_tif", ()))
    if spec.order_controls.get("gtc_enabled", False) and "limit" not in order_types:
        raise InvalidEngineRequestError("GTC-enabled rule profiles must support limit orders.")
    if spec.order_controls.get("modify_enabled", False):
        if "gtc" not in tif_values or "limit" not in order_types:
            raise InvalidEngineRequestError(
                "Modify-enabled rule profiles must support both GTC and limit orders."
            )

    margin_enabled = bool(spec.margin.get("enabled", False))
    margin_fields = (
        "max_margin_loan",
        "margin_interest_daily_rate",
        "intraday_credit_limit",
        "margin_buffer_ratio",
        "long_maintenance_margin_ratio",
        "short_maintenance_margin_ratio",
        "house_maintenance_margin_buffer_ratio",
    )
    if not margin_enabled:
        for field_name in margin_fields:
            if float(spec.margin.get(field_name, 0.0)) != 0.0:
                raise InvalidEngineRequestError(
                    f"margin.enabled=false requires margin.{field_name}=0."
                )

    short_enabled = bool(spec.short_borrow.get("enabled", False))
    short_fields = (
        "short_borrow_daily_rate",
        "short_borrow_available_col",
        "short_locate_available_col",
    )
    if not short_enabled:
        if float(spec.short_borrow.get("short_borrow_daily_rate", 0.0)) != 0.0:
            raise InvalidEngineRequestError(
                "short_borrow.enabled=false requires short_borrow.short_borrow_daily_rate=0."
            )
        for field_name in short_fields[1:]:
            if spec.short_borrow.get(field_name) not in (None, ""):
                raise InvalidEngineRequestError(
                    f"short_borrow.enabled=false requires short_borrow.{field_name}=null."
                )

    if runtime_mode == "long_only" and short_enabled:
        raise InvalidEngineRequestError(
            "runtime_mode='long_only' cannot enable short_borrow rules."
        )

    top_n = int(spec.portfolio.get("top_n", 0))
    max_positions = int(spec.portfolio.get("max_positions", 0))
    allow_position_expansion = bool(spec.portfolio.get("allow_position_expansion", False))
    if not allow_position_expansion and max_positions < top_n:
        raise InvalidEngineRequestError(
            "portfolio.max_positions must be greater than or equal to portfolio.top_n "
            "when portfolio.allow_position_expansion=false."
        )
    if spec.portfolio.get("entry_capacity_mode") == "fixed_slots":
        if spec.portfolio.get("replacement_policy") != "exit_releases_slot":
            raise InvalidEngineRequestError(
                "portfolio.entry_capacity_mode='fixed_slots' requires "
                "portfolio.replacement_policy='exit_releases_slot'."
            )
    _validate_add_position_schema_constraints(spec)
    _validate_grid_schema_constraints(spec)
    _validate_pyramid_schema_constraints(spec)
    _validate_rebalance_schema_constraints(spec)
    _validate_risk_overlay_schema_constraints(spec)
    _validate_managed_exit_schema_constraints(spec)
    _validate_portfolio_policy_entry_mode(spec)

    return {
        "status": "ok",
        "runtime_mode": runtime_mode,
        "margin_enabled": margin_enabled,
        "short_borrow_enabled": short_enabled,
        "portfolio_policy": str(spec.portfolio.get("policy")),
        "portfolio_max_positions": max_positions,
    }


def validate_rule_profile_compatibility(
    spec: RuleProfileSpec,
    *,
    runtime_mode: str,
) -> dict[str, Any]:
    del runtime_mode

    for field_name in (
        "required_price_columns",
        "required_calendar_fields",
        "required_corporate_action_fields",
        "required_borrow_fields",
    ):
        values = spec.compatibility.get(field_name, ())
        if not isinstance(values, Iterable) or isinstance(values, (str, bytes)):
            raise InvalidEngineRequestError(f"compatibility.{field_name} must be a sequence.")
        for item in values:
            if not str(item).strip():
                raise InvalidEngineRequestError(f"compatibility.{field_name} cannot contain empty values.")

    if bool(spec.short_borrow.get("enabled", False)):
        required_borrow_fields = tuple(spec.compatibility.get("required_borrow_fields", ()))
        if not required_borrow_fields:
            raise InvalidEngineRequestError(
                "short_borrow.enabled=true requires compatibility.required_borrow_fields."
            )

    return {
        "status": "ok",
        "required_price_columns": list(spec.compatibility.get("required_price_columns", ())),
        "required_borrow_fields": list(spec.compatibility.get("required_borrow_fields", ())),
    }


def _validate_mapping_keys(spec: RuleProfileSpec) -> None:
    section_values = {
        "market": spec.market,
        "execution": spec.execution,
        "tradability": spec.tradability,
        "fees_taxes": spec.fees_taxes,
        "portfolio": spec.portfolio,
        "settlement": spec.settlement,
        "margin": spec.margin,
        "short_borrow": spec.short_borrow,
        "order_controls": spec.order_controls,
        "liquidity": spec.liquidity,
        "observability": spec.observability,
        "compatibility": spec.compatibility,
    }
    for section_name, payload in section_values.items():
        allowed = set(RULE_PROFILE_SECTION_KEYS[section_name])
        unknown = sorted(str(key) for key in payload if str(key) not in allowed)
        if unknown:
            raise InvalidEngineRequestError(
                f"RuleProfileSpec.{section_name} contains unsupported keys: {unknown}."
            )


def _validate_add_position_schema_constraints(spec: RuleProfileSpec) -> None:
    if _portfolio_field(spec, "add_position_mode") != "disabled":
        return
    if int(_portfolio_field(spec, "max_add_count")) != 0:
        raise InvalidEngineRequestError(
            "portfolio.add_position_mode='disabled' requires portfolio.max_add_count=0."
        )
    if _portfolio_field(spec, "add_sizing_mode") != "same_as_entry":
        raise InvalidEngineRequestError(
            "portfolio.add_position_mode='disabled' requires "
            "portfolio.add_sizing_mode='same_as_entry'."
        )


def _validate_grid_schema_constraints(spec: RuleProfileSpec) -> None:
    policy = str(spec.portfolio.get("policy"))
    if policy != "grid_rebalance":
        return
    if _portfolio_field(spec, "entry_mode") != "grid_rebalance":
        raise InvalidEngineRequestError(
            "portfolio.policy='grid_rebalance' requires portfolio.entry_mode='grid_rebalance'."
        )
    if _portfolio_field(spec, "add_position_mode") != "grid":
        raise InvalidEngineRequestError(
            "portfolio.policy='grid_rebalance' requires portfolio.add_position_mode='grid'."
        )
    if _portfolio_field(spec, "add_sizing_mode") != "fixed_pct":
        raise InvalidEngineRequestError(
            "portfolio.policy='grid_rebalance' requires portfolio.add_sizing_mode='fixed_pct'."
        )
    if _portfolio_field(spec, "reduce_mode") != "grid":
        raise InvalidEngineRequestError(
            "portfolio.policy='grid_rebalance' requires portfolio.reduce_mode='grid'."
        )
    if _portfolio_field(spec, "rebalance_mode") != "grid":
        raise InvalidEngineRequestError(
            "portfolio.policy='grid_rebalance' requires portfolio.rebalance_mode='grid'."
        )
    _require_non_negative_int(_portfolio_field(spec, "max_add_count"), "portfolio.max_add_count")
    _require_positive_number(_portfolio_field(spec, "grid_step_pct"), "portfolio.grid_step_pct")
    _require_positive_number(_portfolio_field(spec, "grid_add_pct"), "portfolio.grid_add_pct")
    _require_positive_number(_portfolio_field(spec, "grid_reduce_pct"), "portfolio.grid_reduce_pct")
    if float(_portfolio_field(spec, "grid_reduce_pct")) > 1.0:
        raise InvalidEngineRequestError("portfolio.grid_reduce_pct must be less than or equal to 1.")


def _validate_pyramid_schema_constraints(spec: RuleProfileSpec) -> None:
    policy = str(spec.portfolio.get("policy"))
    if policy != "pyramid_add":
        return
    if _portfolio_field(spec, "entry_mode") != "pyramid_add":
        raise InvalidEngineRequestError(
            "portfolio.policy='pyramid_add' requires portfolio.entry_mode='pyramid_add'."
        )
    if _portfolio_field(spec, "add_position_mode") != "pyramid":
        raise InvalidEngineRequestError(
            "portfolio.policy='pyramid_add' requires portfolio.add_position_mode='pyramid'."
        )
    if _portfolio_field(spec, "add_sizing_mode") != "fixed_pct":
        raise InvalidEngineRequestError(
            "portfolio.policy='pyramid_add' requires portfolio.add_sizing_mode='fixed_pct'."
        )
    if _portfolio_field(spec, "reduce_mode") != "signal_exit":
        raise InvalidEngineRequestError(
            "portfolio.policy='pyramid_add' requires portfolio.reduce_mode='signal_exit'."
        )
    if _portfolio_field(spec, "rebalance_mode") != "disabled":
        raise InvalidEngineRequestError(
            "portfolio.policy='pyramid_add' requires portfolio.rebalance_mode='disabled'."
        )
    if int(_portfolio_field(spec, "max_add_count")) <= 0:
        raise InvalidEngineRequestError(
            "portfolio.policy='pyramid_add' requires portfolio.max_add_count > 0."
        )
    _require_positive_number(_portfolio_field(spec, "pyramid_step_pct"), "portfolio.pyramid_step_pct")
    _require_positive_number(_portfolio_field(spec, "pyramid_add_pct"), "portfolio.pyramid_add_pct")


def _validate_rebalance_schema_constraints(spec: RuleProfileSpec) -> None:
    policy = str(spec.portfolio.get("policy"))
    if policy != "rebalance_to_target":
        return
    if _portfolio_field(spec, "entry_mode") != "rebalance_to_target":
        raise InvalidEngineRequestError(
            "portfolio.policy='rebalance_to_target' requires portfolio.entry_mode='rebalance_to_target'."
        )
    if _portfolio_field(spec, "add_position_mode") != "disabled":
        raise InvalidEngineRequestError(
            "portfolio.policy='rebalance_to_target' requires portfolio.add_position_mode='disabled'."
        )
    if int(_portfolio_field(spec, "max_add_count")) != 0:
        raise InvalidEngineRequestError(
            "portfolio.policy='rebalance_to_target' requires portfolio.max_add_count=0."
        )
    if _portfolio_field(spec, "add_sizing_mode") != "same_as_entry":
        raise InvalidEngineRequestError(
            "portfolio.policy='rebalance_to_target' requires portfolio.add_sizing_mode='same_as_entry'."
        )
    if _portfolio_field(spec, "reduce_mode") != "partial_reduce":
        raise InvalidEngineRequestError(
            "portfolio.policy='rebalance_to_target' requires portfolio.reduce_mode='partial_reduce'."
        )
    if _portfolio_field(spec, "rebalance_mode") != "signal_triggered":
        raise InvalidEngineRequestError(
            "portfolio.policy='rebalance_to_target' requires portfolio.rebalance_mode='signal_triggered'."
        )
    _require_non_negative_number(
        _portfolio_field(spec, "rebalance_tolerance_pct"),
        "portfolio.rebalance_tolerance_pct",
    )


def _validate_risk_overlay_schema_constraints(spec: RuleProfileSpec) -> None:
    policy = str(spec.portfolio.get("policy"))
    if policy != "risk_overlay_reduce":
        return
    if _portfolio_field(spec, "entry_mode") != "batch_topn":
        raise InvalidEngineRequestError(
            "portfolio.policy='risk_overlay_reduce' requires portfolio.entry_mode='batch_topn'."
        )
    if _portfolio_field(spec, "add_position_mode") != "disabled":
        raise InvalidEngineRequestError(
            "portfolio.policy='risk_overlay_reduce' requires portfolio.add_position_mode='disabled'."
        )
    if int(_portfolio_field(spec, "max_add_count")) != 0:
        raise InvalidEngineRequestError(
            "portfolio.policy='risk_overlay_reduce' requires portfolio.max_add_count=0."
        )
    if _portfolio_field(spec, "add_sizing_mode") != "same_as_entry":
        raise InvalidEngineRequestError(
            "portfolio.policy='risk_overlay_reduce' requires portfolio.add_sizing_mode='same_as_entry'."
        )
    if _portfolio_field(spec, "reduce_mode") != "risk_overlay":
        raise InvalidEngineRequestError(
            "portfolio.policy='risk_overlay_reduce' requires portfolio.reduce_mode='risk_overlay'."
        )
    if _portfolio_field(spec, "rebalance_mode") != "disabled":
        raise InvalidEngineRequestError(
            "portfolio.policy='risk_overlay_reduce' requires portfolio.rebalance_mode='disabled'."
        )
    _require_positive_number(_portfolio_field(spec, "risk_drawdown_pct"), "portfolio.risk_drawdown_pct")
    _require_positive_number(_portfolio_field(spec, "risk_reduce_pct"), "portfolio.risk_reduce_pct")
    if float(_portfolio_field(spec, "risk_reduce_pct")) > 1.0:
        raise InvalidEngineRequestError("portfolio.risk_reduce_pct must be less than or equal to 1.")


def _validate_managed_exit_schema_constraints(spec: RuleProfileSpec) -> None:
    mode = str(_portfolio_field(spec, "managed_exit_mode"))
    hold_n_days = int(_portfolio_field(spec, "hold_n_days"))
    take_profit_pct = float(_portfolio_field(spec, "take_profit_pct"))
    stop_loss_pct = float(_portfolio_field(spec, "stop_loss_pct"))
    if mode == "disabled":
        if hold_n_days != 0:
            raise InvalidEngineRequestError(
                "portfolio.managed_exit_mode='disabled' requires portfolio.hold_n_days=0."
            )
        if take_profit_pct != 0.0:
            raise InvalidEngineRequestError(
                "portfolio.managed_exit_mode='disabled' requires portfolio.take_profit_pct=0."
            )
        if stop_loss_pct != 0.0:
            raise InvalidEngineRequestError(
                "portfolio.managed_exit_mode='disabled' requires portfolio.stop_loss_pct=0."
            )
        return
    if mode == "hold_n_days" and hold_n_days <= 0:
        raise InvalidEngineRequestError(
            "portfolio.managed_exit_mode='hold_n_days' requires portfolio.hold_n_days > 0."
        )
    if mode == "take_profit_stop_loss" and take_profit_pct <= 0 and stop_loss_pct <= 0:
        raise InvalidEngineRequestError(
            "portfolio.managed_exit_mode='take_profit_stop_loss' requires take_profit_pct or stop_loss_pct."
        )
    if mode == "hold_n_days_or_take_profit_stop_loss":
        if hold_n_days <= 0:
            raise InvalidEngineRequestError(
                "portfolio.managed_exit_mode='hold_n_days_or_take_profit_stop_loss' requires "
                "portfolio.hold_n_days > 0."
            )
        if take_profit_pct <= 0 and stop_loss_pct <= 0:
            raise InvalidEngineRequestError(
                "portfolio.managed_exit_mode='hold_n_days_or_take_profit_stop_loss' requires "
                "take_profit_pct or stop_loss_pct."
            )


def _validate_portfolio_policy_entry_mode(spec: RuleProfileSpec) -> None:
    policy = str(spec.portfolio.get("policy"))
    entry_mode = str(_portfolio_field(spec, "entry_mode"))
    allowed_pairs = {
        "topn_equal_weight": "batch_topn",
        "score_weighted_topn": "batch_topn",
        "sequential_entry": "sequential_entry",
        "grid_rebalance": "grid_rebalance",
        "pyramid_add": "pyramid_add",
        "rebalance_to_target": "rebalance_to_target",
        "risk_overlay_reduce": "batch_topn",
    }
    expected_entry_mode = allowed_pairs.get(policy)
    if expected_entry_mode is None:
        return
    if entry_mode != expected_entry_mode:
        raise InvalidEngineRequestError(
            f"portfolio.policy={policy!r} requires portfolio.entry_mode={expected_entry_mode!r}."
        )


def _portfolio_field(spec: RuleProfileSpec, field_name: str) -> Any:
    return spec.portfolio.get(field_name, RULE_PROFILE_PORTFOLIO_FIELD_DEFAULTS.get(field_name))


def _validate_enum_value(*, section: str, field_name: str, value: Any, allowed: Sequence[str]) -> None:
    if value is None:
        raise InvalidEngineRequestError(f"RuleProfileSpec.{section}.{field_name} must be provided.")
    if str(value) not in allowed:
        raise InvalidEngineRequestError(
            f"RuleProfileSpec.{section}.{field_name}={value!r} is unsupported."
        )


def _validate_optional_enum_value(*, section: str, field_name: str, value: Any, allowed: Sequence[str]) -> None:
    if value is None:
        return
    normalized = str(value)
    if field_name.endswith("timing") and normalized == "close":
        normalized = "signal_close"
    if normalized not in allowed:
        raise InvalidEngineRequestError(
            f"RuleProfileSpec.{section}.{field_name}={value!r} is unsupported."
        )


def _validate_enum_sequence(
    *,
    section: str,
    field_name: str,
    values: Any,
    allowed: Sequence[str],
) -> None:
    if not isinstance(values, Iterable) or isinstance(values, (str, bytes)):
        raise InvalidEngineRequestError(f"RuleProfileSpec.{section}.{field_name} must be a sequence.")
    normalized = tuple(str(item) for item in values)
    if not normalized:
        raise InvalidEngineRequestError(f"RuleProfileSpec.{section}.{field_name} must be non-empty.")
    unsupported = [item for item in normalized if item not in allowed]
    if unsupported:
        raise InvalidEngineRequestError(
            f"RuleProfileSpec.{section}.{field_name} contains unsupported values: {unsupported}."
        )


def _require_positive_int(value: Any, field_name: str) -> None:
    try:
        normalized = int(value)
    except (TypeError, ValueError) as exc:
        raise InvalidEngineRequestError(f"{field_name} must be an integer.") from exc
    if normalized <= 0:
        raise InvalidEngineRequestError(f"{field_name} must be positive.")


def _require_non_negative_int(value: Any, field_name: str) -> None:
    try:
        normalized = int(value)
    except (TypeError, ValueError) as exc:
        raise InvalidEngineRequestError(f"{field_name} must be an integer.") from exc
    if normalized < 0:
        raise InvalidEngineRequestError(f"{field_name} must be non-negative.")


def _require_positive_number(value: Any, field_name: str) -> None:
    try:
        normalized = float(value)
    except (TypeError, ValueError) as exc:
        raise InvalidEngineRequestError(f"{field_name} must be numeric.") from exc
    if normalized <= 0:
        raise InvalidEngineRequestError(f"{field_name} must be positive.")


def _require_non_negative_number(value: Any, field_name: str) -> None:
    try:
        normalized = float(value)
    except (TypeError, ValueError) as exc:
        raise InvalidEngineRequestError(f"{field_name} must be numeric.") from exc
    if normalized < 0:
        raise InvalidEngineRequestError(f"{field_name} must be non-negative.")


__all__ = [
    "enforce_runtime_surface_approval",
    "validate_rule_profile_compatibility",
    "validate_rule_profile_schema",
    "validate_rule_profile_semantics",
]


def enforce_runtime_surface_approval(
    spec: RuleProfileSpec,
    *,
    surface: str,
) -> None:
    if spec.metadata.approval_status == "deprecated":
        raise PermissionError(
            f"RuleProfileSpec {spec.metadata.template_id!r} is deprecated and cannot be used on {surface}."
        )
    if spec.metadata.approval_status != "approved":
        raise PermissionError(
            f"RuleProfileSpec {spec.metadata.template_id!r} must be approved before use on {surface}."
        )
    _require_production_compilable_portfolio_rules(spec)


def _require_production_compilable_portfolio_rules(spec: RuleProfileSpec) -> None:
    if not spec.portfolio:
        return

    checks = (
        ("policy", spec.portfolio.get("policy"), RULE_PROFILE_IMPLEMENTED_PORTFOLIO_POLICIES),
        ("entry_mode", _portfolio_field(spec, "entry_mode"), RULE_PROFILE_IMPLEMENTED_ENTRY_MODES),
        (
            "add_position_mode",
            _portfolio_field(spec, "add_position_mode"),
            RULE_PROFILE_IMPLEMENTED_ADD_POSITION_MODES,
        ),
        (
            "add_sizing_mode",
            _portfolio_field(spec, "add_sizing_mode"),
            RULE_PROFILE_IMPLEMENTED_ADD_SIZING_MODES,
        ),
        ("reduce_mode", _portfolio_field(spec, "reduce_mode"), RULE_PROFILE_IMPLEMENTED_REDUCE_MODES),
        (
            "rebalance_mode",
            _portfolio_field(spec, "rebalance_mode"),
            RULE_PROFILE_IMPLEMENTED_REBALANCE_MODES,
        ),
        (
            "managed_exit_mode",
            _portfolio_field(spec, "managed_exit_mode"),
            RULE_PROFILE_IMPLEMENTED_MANAGED_EXIT_MODES,
        ),
    )
    for field_name, value, allowed in checks:
        if value is None:
            continue
        if str(value) not in allowed:
            allowed_text = ", ".join(allowed)
            raise PermissionError(
                f"RuleProfileSpec.portfolio.{field_name}={value!r} is not production-compilable; "
                f"implemented values: {allowed_text}."
            )
