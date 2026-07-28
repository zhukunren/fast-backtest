"""Optional behavioral probes for loaded daily strategies."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Callable

import pandas as pd

from core.invariants import assert_price_frame_preserved, capture_price_frame_invariants
from strategies.cross_section import apply_cross_section_transforms
from strategies.point_in_time import StrategyDataInputs, apply_declared_data_inputs

if TYPE_CHECKING:
    from strategies.descriptor import LoadedStrategyDescriptor


BEHAVIORAL_SCHEMA_VERSION = "1.0"


@dataclass(frozen=True, slots=True)
class BehavioralProbeInputs:
    single_stock_frame: pd.DataFrame
    panel_frame: pd.DataFrame | None = None
    prefix_rows: int | None = None
    check_order_invariance: bool = True
    check_prefix_causality: bool = True
    panel_single_equivalence_columns: tuple[str, ...] = ()
    data_inputs: StrategyDataInputs | Mapping[str, Any] | None = None


@dataclass(frozen=True, slots=True)
class BehavioralCheck:
    code: str
    status: str
    message: str = ""

    def to_dict(self) -> dict[str, str]:
        return {"code": self.code, "status": self.status, "message": self.message}


@dataclass(frozen=True, slots=True)
class BehavioralReport:
    checks: tuple[BehavioralCheck, ...]

    @property
    def ok(self) -> bool:
        return not any(check.status == "fail" for check in self.checks)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": BEHAVIORAL_SCHEMA_VERSION,
            "ok": self.ok,
            "checks": [check.to_dict() for check in self.checks],
            "summary": {
                "pass": sum(check.status == "pass" for check in self.checks),
                "fail": sum(check.status == "fail" for check in self.checks),
                "skipped": sum(check.status == "skipped" for check in self.checks),
            },
        }


def _reset(strategy: object) -> None:
    reset = getattr(strategy, "reset_runtime_state", None)
    if callable(reset):
        reset()


def _canonical(frame: pd.DataFrame) -> pd.DataFrame:
    keys = [name for name in ("stock_code", "trade_date") if name in frame.columns]
    if not keys:
        return frame.reset_index(drop=True)
    return frame.sort_values(keys, kind="mergesort").reset_index(drop=True)


def _assert_equal(left: pd.DataFrame, right: pd.DataFrame) -> None:
    pd.testing.assert_frame_equal(
        left,
        right,
        check_dtype=True,
        check_exact=True,
        check_like=False,
    )


def _record(
    checks: list[BehavioralCheck],
    code: str,
    fn: Callable[[], object],
) -> object | None:
    try:
        value = fn()
    except Exception as exc:
        checks.append(BehavioralCheck(code, "fail", f"{type(exc).__name__}: {exc}"))
        return None
    checks.append(BehavioralCheck(code, "pass"))
    return value


def probe_strategy_behavior(
    descriptor: LoadedStrategyDescriptor,
    inputs: BehavioralProbeInputs,
) -> BehavioralReport:
    from strategies.panel import validate_panel_feature_output, validate_panel_signal_output

    strategy = descriptor.strategy
    checks: list[BehavioralCheck] = []
    source = inputs.single_stock_frame.copy(deep=True)
    if source.empty:
        return BehavioralReport((BehavioralCheck("single_stock_input", "fail", "input is empty"),))
    trade = getattr(strategy, "trade_function", None)
    if not callable(trade):
        return BehavioralReport((BehavioralCheck("trade_function", "fail", "hook is not callable"),))

    def run_trade(frame: pd.DataFrame) -> pd.DataFrame:
        _reset(strategy)
        expected_frame = _canonical(frame)
        expected = capture_price_frame_invariants(expected_frame)
        result = trade(frame.copy(deep=True))
        canonical_result = _canonical(result)
        assert_price_frame_preserved(
            expected,
            canonical_result,
            source="trade_function",
            error_cls=ValueError,
        )
        return result

    first = _record(checks, "single_stock_contract", lambda: run_trade(source))
    if isinstance(first, pd.DataFrame):
        def repeatability() -> None:
            _assert_equal(first, run_trade(source))

        _record(checks, "single_stock_repeatability", repeatability)

        if inputs.check_order_invariance:
            def order_invariance() -> None:
                shuffled = source.sample(frac=1.0, random_state=20260727).reset_index(drop=True)
                _assert_equal(_canonical(first), _canonical(run_trade(shuffled)))

            _record(checks, "single_stock_order_invariance", order_invariance)
        else:
            checks.append(BehavioralCheck("single_stock_order_invariance", "skipped"))

        if inputs.check_prefix_causality and len(source) > 1:
            def prefix_causality() -> None:
                rows = inputs.prefix_rows or max(1, int(len(source) * 0.7))
                rows = min(max(1, rows), len(source) - 1)
                ordered = source.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
                prefix_result = _canonical(run_trade(ordered.iloc[:rows].copy()))
                full_result = _canonical(run_trade(ordered))
                prefix_dates = set(prefix_result["trade_date"])
                full_prefix = full_result.loc[
                    full_result["trade_date"].isin(prefix_dates)
                ].reset_index(drop=True)
                common = [name for name in prefix_result.columns if name in full_prefix.columns]
                _assert_equal(prefix_result.loc[:, common], full_prefix.loc[:, common])

            _record(checks, "single_stock_prefix_causality", prefix_causality)
        else:
            checks.append(BehavioralCheck("single_stock_prefix_causality", "skipped"))

    panel = inputs.panel_frame
    prepared_panel: pd.DataFrame | None = None
    if panel is not None:
        prepared = _record(
            checks,
            "declared_data_inputs_contract",
            lambda: apply_declared_data_inputs(
                panel.copy(deep=True),
                descriptor.advanced,
                inputs.data_inputs,
            ),
        )
        prepared_panel = prepared if isinstance(prepared, pd.DataFrame) else None
    else:
        checks.append(BehavioralCheck("declared_data_inputs_contract", "skipped"))

    panel_signals: pd.DataFrame | None = None
    panel_feature_hook = getattr(strategy, "build_panel_features", None)
    if prepared_panel is not None and callable(panel_feature_hook):
        def panel_features() -> pd.DataFrame:
            _reset(strategy)
            result = validate_panel_feature_output(
                prepared_panel,
                panel_feature_hook(prepared_panel.copy(deep=True)),
            )
            _reset(strategy)
            repeated = validate_panel_feature_output(
                prepared_panel,
                panel_feature_hook(prepared_panel.copy(deep=True)),
            )
            _assert_equal(result, repeated)
            return result

        feature_result = _record(
            checks,
            "panel_features_contract_repeatability",
            panel_features,
        )
        if isinstance(feature_result, pd.DataFrame):
            prepared_panel = feature_result
    else:
        checks.append(BehavioralCheck("panel_features_contract_repeatability", "skipped"))

    if prepared_panel is not None and descriptor.advanced.cross_section_transforms:
        transformed = _record(
            checks,
            "cross_section_contract",
            lambda: apply_cross_section_transforms(
                prepared_panel,
                descriptor.advanced.cross_section_transforms,
            ),
        )
        prepared_panel = transformed if isinstance(transformed, pd.DataFrame) else None
    else:
        checks.append(BehavioralCheck("cross_section_contract", "skipped"))

    panel_signal_hook = getattr(strategy, "build_panel_signals", None)
    if prepared_panel is not None and callable(panel_signal_hook):
        def panel_signal_check() -> pd.DataFrame:
            _reset(strategy)
            result = validate_panel_signal_output(
                prepared_panel,
                panel_signal_hook(prepared_panel.copy(deep=True)),
            )
            _reset(strategy)
            repeated = validate_panel_signal_output(
                prepared_panel,
                panel_signal_hook(prepared_panel.copy(deep=True)),
            )
            _assert_equal(result, repeated)
            return result

        result = _record(checks, "panel_signals_contract_repeatability", panel_signal_check)
        panel_signals = result if isinstance(result, pd.DataFrame) else None
    else:
        checks.append(BehavioralCheck("panel_signals_contract_repeatability", "skipped"))

    equivalence_columns = inputs.panel_single_equivalence_columns
    if prepared_panel is not None and panel_signals is not None and equivalence_columns:
        def panel_single_equivalence() -> None:
            per_stock = pd.concat(
                [
                    run_trade(group.reset_index(drop=True))
                    for _, group in prepared_panel.groupby("stock_code", sort=False)
                ],
                ignore_index=True,
            )
            columns = ["trade_date", "stock_code", *equivalence_columns]
            missing = [
                name
                for name in columns
                if name not in per_stock.columns or name not in panel_signals.columns
            ]
            if missing:
                raise ValueError(f"equivalence columns missing: {missing}")
            _assert_equal(
                _canonical(per_stock.loc[:, columns]),
                _canonical(panel_signals.loc[:, columns]),
            )

        _record(checks, "panel_single_equivalence", panel_single_equivalence)
    else:
        checks.append(BehavioralCheck("panel_single_equivalence", "skipped"))

    return BehavioralReport(tuple(checks))


__all__ = [
    "BEHAVIORAL_SCHEMA_VERSION",
    "BehavioralCheck",
    "BehavioralProbeInputs",
    "BehavioralReport",
    "probe_strategy_behavior",
]
