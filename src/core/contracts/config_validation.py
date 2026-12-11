from __future__ import annotations

import datetime as dt
import re
from typing import List, Mapping, Tuple

from core.contracts.execution import TARGET_WEIGHT_REQUIREMENTS, TARGET_WEIGHT_RUN_MODES
from core.enums import normalize_portfolio_engine

VALID_FORCE_CLOSE_MODES = ("mark_to_market",)
VALID_SIGNAL_AVAILABLE_AT = ("after_close", "before_close")
AFTER_HOURS_FIXED_PRICE_SELL_PREFIXES = frozenset(("300", "301", "688"))


def _parse_date(value: str) -> dt.date:
    s = str(value).strip()
    if re.fullmatch(r"\d{8}", s):
        return dt.datetime.strptime(s, "%Y%m%d").date()
    return dt.datetime.fromisoformat(s).date()


def _parse_bool(value: object, *, default: bool = False) -> bool:
    if value is None:
        return bool(default)
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def _normalized_universe_prefixes(cfg) -> set[str]:
    raw_prefixes = getattr(getattr(cfg, "backtest", None), "universe_prefixes", ())
    if isinstance(raw_prefixes, str):
        raw_items = re.split(r"[,;\s]+", raw_prefixes)
    else:
        try:
            raw_items = list(raw_prefixes or ())
        except TypeError:
            raw_items = [raw_prefixes]
    return {str(item).strip().upper() for item in raw_items if str(item).strip()}


def _allows_after_hours_fixed_price_sell(cfg) -> bool:
    prefixes = _normalized_universe_prefixes(cfg)
    return bool(prefixes) and prefixes.issubset(AFTER_HOURS_FIXED_PRICE_SELL_PREFIXES)


def after_hours_stock_code_errors(cfg, execution_policy, stock_codes: tuple[str, ...]) -> list[str]:
    run = getattr(cfg, "run", None)
    signal_time = str(getattr(run, "signal_available_at", "after_close") or "after_close")
    if (
        signal_time.strip().lower().replace("-", "_") == "before_close"
        or getattr(execution_policy, "sell_timing", None) != "signal_close"
        or not _parse_bool(getattr(run, "exec_allow_after_hours_fixed_price_sell", False))
    ):
        return []
    invalid = sorted(
        {code for code in stock_codes if str(code).strip()[:3] not in AFTER_HOURS_FIXED_PRICE_SELL_PREFIXES},
        key=lambda code: str(code).casefold(),
    )
    if invalid:
        return [f"after-close signal_close sells require stocks in boards 300,301,688: {invalid[:5]}"]
    return []


def _validate_fixed_rebalance_config(cfg, errors: List[str]) -> None:
    fixed = getattr(cfg, "fixed_rebalance", None)
    if not str(getattr(fixed, "target_weights", "") or "").strip():
        errors.append("fixed_rebalance.target_weights is required when portfolio.engine=fixed_rebalance.")
    symbol_type = str(getattr(fixed, "symbol_type", "stock") or "stock").strip().lower()
    if symbol_type not in {"stock", "index", "etf"}:
        errors.append("fixed_rebalance.symbol_type invalid: expected stock/index/etf.")
    frequency = str(getattr(fixed, "rebalance_frequency", "month_start") or "month_start").strip().lower()
    custom_dates = str(getattr(fixed, "rebalance_dates", "") or "").strip()
    valid_freq = {
        "month_start",
        "monthly",
        "month",
        "quarter_start",
        "quarterly",
        "quarter",
        "q",
        "year_start",
        "yearly",
        "annual",
        "year",
        "y",
        "daily",
        "day",
        "every_day",
        "custom",
        "fixed_dates",
        "dates",
    }
    if frequency not in valid_freq:
        errors.append("fixed_rebalance.rebalance_frequency invalid.")
    if frequency in {"custom", "fixed_dates", "dates"} and not custom_dates:
        errors.append("fixed_rebalance.rebalance_dates is required for custom fixed rebalance dates.")
    for field_name in ("buy_price_col", "sell_price_col"):
        price_col = str(getattr(fixed, field_name, "") or "").strip().lower()
        if price_col not in {"open", "close"}:
            errors.append(
                f"fixed_rebalance.{field_name} invalid: expected open/close; "
                "high/low do not define a causal execution phase."
            )
    mark_price_col = str(getattr(fixed, "mark_price_col", "") or "").strip().lower()
    if mark_price_col not in {"open", "high", "low", "close"}:
        errors.append("fixed_rebalance.mark_price_col invalid: expected open/high/low/close.")


def _validate_dynamic_target_weight_config(cfg, errors: List[str]) -> None:
    run = cfg.run
    run_mode = str(getattr(run, "run_mode", "curve") or "curve").strip().casefold()
    if run_mode not in TARGET_WEIGHT_RUN_MODES:
        errors.append("target_weight requires run.run_mode=curve/assess.")
    for name, expected in TARGET_WEIGHT_REQUIREMENTS.run_settings().items():
        value = getattr(run, name, None)
        actual = _parse_bool(value) if isinstance(expected, bool) else str(value or "").strip().casefold()
        if actual != expected:
            display = int(expected) if isinstance(expected, bool) else expected
            errors.append(f"target_weight requires run.{name}={display}.")


def _validate_portfolio_config(
    cfg,
    errors: List[str],
    warnings: List[str],
    *,
    engine_catalog: Mapping[str, object],
    engine_definition=None,
    execution_profile=None,
    execution=None,
) -> None:
    try:
        engine = normalize_portfolio_engine(cfg.portfolio.engine)
        decision_contract = execution if execution is not None else engine_definition
        empty_reentry_mode = (
            str(getattr(cfg.portfolio, "empty_reentry_mode", "fill_all") or "").strip().lower() or "fill_all"
        )
        slot_assignment_mode = (
            str(getattr(cfg.portfolio, "slot_assignment_mode", "fixed") or "").strip().lower() or "fixed"
        )
        enable_group_diversify = _parse_bool(getattr(cfg.portfolio, "enable_group_diversify", False), default=False)
        diversify_group_by = str(getattr(cfg.portfolio, "diversify_group_by", "none") or "").strip()
        diversify_group_by_norm = diversify_group_by.lower()
        group_cap_fallback = str(getattr(cfg.portfolio, "group_cap_fallback", "relax") or "").strip().lower() or "relax"
        force_close_mode = (
            str(getattr(cfg.portfolio, "force_close_mode", "mark_to_market") or "").strip().lower() or "mark_to_market"
        )
        max_per_group_per_day = int(getattr(cfg.portfolio, "max_per_group_per_day", 0) or 0)
        if engine not in engine_catalog:
            expected = "/".join(engine_catalog)
            errors.append(f"portfolio.engine invalid: {engine!r} (expected {expected})")
        if empty_reentry_mode not in {"fill_all", "staggered"}:
            errors.append(f"portfolio.empty_reentry_mode invalid: {empty_reentry_mode!r} (expected fill_all/staggered)")
        errors.extend(
            portfolio_operation_errors(
                cfg, supports_reentry_rebalance=bool(getattr(execution_profile, "supports_reentry_rebalance", False))
            )
        )
        if slot_assignment_mode not in {"fixed", "round_robin"}:
            errors.append(
                f"portfolio.slot_assignment_mode invalid: {slot_assignment_mode!r} (expected fixed/round_robin)"
            )
        if group_cap_fallback not in {"relax", "strict"}:
            errors.append(f"portfolio.group_cap_fallback invalid: {group_cap_fallback!r} (expected relax/strict)")
        if force_close_mode not in VALID_FORCE_CLOSE_MODES:
            expected = "/".join(VALID_FORCE_CLOSE_MODES)
            errors.append(f"portfolio.force_close_mode invalid: {force_close_mode!r} (expected {expected})")
        if diversify_group_by_norm in {"code_prefix", "market"}:
            errors.append(
                "portfolio.diversify_group_by no longer supports "
                f"{diversify_group_by!r}; use a custom signal column name such as cluster_id."
            )
        if max_per_group_per_day < 0:
            errors.append("portfolio.max_per_group_per_day must be >= 0.")
        if enable_group_diversify and max_per_group_per_day > 0 and diversify_group_by_norm == "none":
            warnings.append(
                "portfolio.enable_group_diversify=1 but diversify_group_by=none; daily group cap is disabled."
            )
        if enable_group_diversify and max_per_group_per_day == 0:
            warnings.append(
                "portfolio.enable_group_diversify=1 but max_per_group_per_day=0; daily group cap is disabled."
            )
        if (not enable_group_diversify) and (diversify_group_by_norm != "none" or max_per_group_per_day > 0):
            warnings.append(
                "portfolio.enable_group_diversify=0; diversify_group_by/max_per_group_per_day/group_cap_fallback are ignored."
            )
        if cfg.portfolio.initial_capital <= 0:
            errors.append("portfolio.initial_capital must be positive.")
        if not (0 <= cfg.portfolio.cash_buffer_pct < 1):
            errors.append("portfolio.cash_buffer_pct must be in [0,1).")
        if not (0 < cfg.portfolio.max_gross_exposure <= 1.0):
            errors.append("portfolio.max_gross_exposure must be in (0,1].")
        if not (0 < cfg.portfolio.max_single_position_pct <= 1.0):
            errors.append("portfolio.max_single_position_pct must be in (0,1].")
        if (
            getattr(decision_contract, "decision_kind", None) == "target_weight"
            and getattr(decision_contract, "decision_source", None) == "config"
        ):
            _validate_fixed_rebalance_config(cfg, errors)
        if (
            getattr(decision_contract, "decision_kind", None) == "target_weight"
            and getattr(decision_contract, "decision_source", None) == "strategy"
        ):
            _validate_dynamic_target_weight_config(cfg, errors)
    except Exception as e:
        errors.append(f"portfolio config invalid: {e}")


def _validate_parallel_config(cfg, errors: List[str]) -> None:
    """Reject invalid Supervisor and kernel resource settings before a run."""
    performance = getattr(cfg, "performance", None)
    if performance is None:
        return
    for field_name in ("outer_workers", "kernel_threads"):
        try:
            workers = int(getattr(performance, field_name, 1))
        except Exception as exc:
            errors.append(f"performance.{field_name} invalid: {exc}")
            workers = 1
        if workers == 0 or workers < -1:
            errors.append(f"performance.{field_name} must be >= 1 or -1 (use all available cores).")

    try:
        threshold = int(getattr(performance, "parallel_partition_threshold", 100_000))
    except Exception as exc:
        errors.append(f"performance.parallel_partition_threshold invalid: {exc}")
        threshold = 0
    if threshold < 0:
        errors.append("performance.parallel_partition_threshold must be >= 0.")

    try:
        max_partitions = int(getattr(performance, "parallel_partition_max", 32))
    except Exception as exc:
        errors.append(f"performance.parallel_partition_max invalid: {exc}")
        max_partitions = 2
    if max_partitions < 2:
        errors.append("performance.parallel_partition_max must be >= 2.")


def _validate_backtest_dates(cfg, errors: List[str]) -> None:
    try:
        start = _parse_date(cfg.backtest.start_time)
        end = _parse_date(cfg.backtest.end_time)
        if start > end:
            errors.append(f"start_time > end_time ({cfg.backtest.start_time} > {cfg.backtest.end_time})")
    except Exception as e:
        errors.append(f"invalid backtest date range: {e}")


def _append_runtime_warnings(cfg, errors: List[str], warnings: List[str]) -> None:
    if cfg.run.plot_net_value:
        try:
            import plotly  # noqa: F401
        except Exception:
            warnings.append("plot_net_value=1 but plotly is not installed; plotting will fail.")

    if cfg.run.build_topn_trade_segments_report:
        warnings.append(
            "build_topn_trade_segments_report=1 adds per-signal TopN segment extraction and slows down runs."
        )
    try:
        candidate_factor = float(getattr(cfg.run, "topn_candidate_factor", 1.0))
        if candidate_factor < 1.0:
            errors.append("run.topn_candidate_factor must be >= 1.0.")
    except Exception as e:
        errors.append(f"run.topn_candidate_factor invalid: {e}")


def _validate_transaction_cost(cfg, warnings: List[str], errors: List[str], *, account_model: object) -> None:
    try:
        tc = cfg.transaction_cost
        if tc.commission_rate < 0 or tc.stamp_duty_rate < 0 or tc.slippage_bps < 0:
            errors.append("transaction_cost rates must be non-negative.")
        if tc.min_commission < 0:
            errors.append("transaction_cost min_commission must be non-negative.")
        if tc.enable and account_model == "close_returns" and tc.min_commission > 0:
            warnings.append(
                "transaction_cost enabled with close_returns accounting; min_commission will be approximated."
            )
    except Exception as e:
        warnings.append(f"transaction_cost config invalid: {e}")


def _validate_trade_constraints(cfg, warnings: List[str], errors: List[str]) -> None:
    try:
        constraints = cfg.trade_constraints
        if constraints.limit_up_pct < 0 or constraints.limit_down_pct < 0:
            errors.append("trade_constraints limit pct must be non-negative.")
        if not 0 <= float(getattr(constraints, "limit_buffer_pct", 0.0)) < 0.05:
            errors.append("trade_constraints.limit_buffer_pct must be finite and in [0,0.05).")
        if constraints.enable_limit and not bool(getattr(constraints, "require_pre_close", True)):
            warnings.append(
                "trade_constraints.require_pre_close=0 assumes raw previous close; corporate-action execution is unverified."
            )
        if not 0 <= constraints.max_participation_rate <= 1:
            warnings.append("trade_constraints max_participation_rate should be in [0,1].")
    except Exception as e:
        warnings.append(f"trade_constraints config invalid: {e}")


def _validate_execution_policy(cfg, errors: List[str]) -> None:
    try:
        from core.contracts.execution import get_execution_policy

        get_execution_policy(cfg)
        signal_available_at = (
            str(getattr(cfg.run, "signal_available_at", "after_close") or "").strip().lower().replace("-", "_")
            or "after_close"
        )
        if signal_available_at not in VALID_SIGNAL_AVAILABLE_AT:
            expected = "/".join(VALID_SIGNAL_AVAILABLE_AT)
            errors.append(f"run.signal_available_at invalid: {signal_available_at!r} (expected {expected})")
        elif signal_available_at != "before_close":
            buy_timing = str(getattr(cfg.run, "exec_buy_timing", "")).strip().lower()
            sell_timing = str(getattr(cfg.run, "exec_sell_timing", "")).strip().lower()
            if buy_timing == "signal_close":
                errors.append(
                    "exec_buy_timing/exec_sell_timing=signal_close requires "
                    "run.signal_available_at=before_close; after-close signals must use "
                    "next_open for buys to avoid lookahead."
                )
            if sell_timing == "signal_close":
                allow_after_hours = _parse_bool(
                    getattr(cfg.run, "exec_allow_after_hours_fixed_price_sell", False), default=False
                )
                if not allow_after_hours:
                    errors.append(
                        "exec_buy_timing/exec_sell_timing=signal_close requires "
                        "run.signal_available_at=before_close unless "
                        "run.exec_allow_after_hours_fixed_price_sell=1 is explicitly enabled."
                    )
                elif not _allows_after_hours_fixed_price_sell(cfg):
                    errors.append(
                        "run.exec_allow_after_hours_fixed_price_sell=1 requires a non-empty "
                        "backtest.universe_prefixes subset of 300,301,688; unrestricted or "
                        "mixed stock pools cannot use after-close signal_close sells."
                    )
    except Exception as e:
        errors.append(f"invalid execution policy: {e}")


def portfolio_operation_errors(cfg, *, supports_reentry_rebalance: bool) -> list[str]:
    if (
        _parse_bool(getattr(getattr(cfg, "portfolio", None), "rebalance_on_reentry", False))
        and not supports_reentry_rebalance
    ):
        return [
            "portfolio.rebalance_on_reentry requires explicitly declared support in the selected execution profile."
        ]
    return []


def panel_price_adjustment_errors(cfg, *, account_model: object) -> list[str]:
    """Reject synthetic prices in share ledgers at every preparation boundary."""
    errors: list[str] = []
    adjustment = getattr(getattr(cfg, "panel", None), "price_adjustment", "none")
    if adjustment not in {"none", "hfq"}:
        errors.append("panel.price_adjustment must be one of: none, hfq.")
    elif adjustment == "hfq":
        if account_model not in {"single_stock", "close_returns"}:
            errors.append(
                "panel.price_adjustment=hfq requires close_returns or single_stock accounting; "
                "cash/share ledgers require raw execution prices and explicit corporate actions."
            )
        if _parse_bool(getattr(getattr(cfg, "trade_constraints", None), "enable_volume_limit", False)):
            errors.append("panel.price_adjustment=hfq requires trade_constraints.enable_volume_limit=0.")
    return errors


def validate_config(cfg, *, engine_catalog: Mapping[str, object], execution=None) -> Tuple[List[str], List[str]]:
    errors: List[str] = []
    warnings: List[str] = []
    engine = normalize_portfolio_engine(getattr(getattr(cfg, "portfolio", None), "engine", "legacy"))
    entry = engine_catalog.get(engine)
    definition = getattr(entry, "definition", entry)
    account_model = getattr(definition, "account_model", None)
    run_mode = str(getattr(cfg.run, "run_mode", "curve")).strip().casefold()
    profile = execution.profile if execution is not None else getattr(definition, "profiles", {}).get(run_mode)
    _validate_backtest_dates(cfg, errors)
    _append_runtime_warnings(cfg, errors, warnings)
    _validate_parallel_config(cfg, errors)
    _validate_transaction_cost(cfg, warnings, errors, account_model=account_model)
    _validate_portfolio_config(
        cfg,
        errors,
        warnings,
        engine_catalog=engine_catalog,
        engine_definition=definition,
        execution_profile=profile,
        execution=execution,
    )
    _validate_trade_constraints(cfg, warnings, errors)
    _validate_execution_policy(cfg, errors)
    errors.extend(
        panel_price_adjustment_errors(
            cfg,
            account_model=(
                execution.calculation.account_model
                if execution is not None
                else "single_stock"
                if run_mode == "single"
                else account_model
            ),
        )
    )
    return errors, warnings
