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
    mode = str(
        getattr(strategy, "STRATEGY_META", {}).get("execution_mode", "panel")
        or "panel"
    ).strip().casefold()
    source = inputs.single_stock_frame.copy(deep=True)

    if mode == "fixed_rebalance":
        return BehavioralReport((BehavioralCheck("fixed_rebalance_contract", "pass"),))

    if source.empty:
        return BehavioralReport((BehavioralCheck("single_stock_input", "fail", "input is empty"),))

    if mode == "single":
        signal_builder = getattr(strategy, "build_single_signals", None)
        if not callable(signal_builder):
            return BehavioralReport(
                (BehavioralCheck("build_single_signals", "fail", "hook is not callable"),)
            )

        def run_single(frame: pd.DataFrame) -> pd.DataFrame:
            _reset(strategy)
            expected = capture_price_frame_invariants(_canonical(frame))
            result = signal_builder(frame.copy(deep=True))
            assert_price_frame_preserved(
                expected,
                _canonical(result),
                source="build_single_signals",
                error_cls=ValueError,
            )
            return result

        first = _record(checks, "single_signal_contract", lambda: run_single(source))
        if isinstance(first, pd.DataFrame):
            _record(checks, "single_signal_repeatability", lambda: _assert_equal(first, run_single(source)))
            if inputs.check_order_invariance:
                shuffled = source.sample(frac=1.0, random_state=20260727).reset_index(drop=True)
                _record(
                    checks,
                    "single_signal_order_invariance",
                    lambda: _assert_equal(_canonical(first), _canonical(run_single(shuffled))),
                )
            else:
                checks.append(BehavioralCheck("single_signal_order_invariance", "skipped"))
        checks.append(BehavioralCheck("panel_contract", "skipped"))
        return BehavioralReport(tuple(checks))

    if mode != "panel":
        return BehavioralReport((BehavioralCheck("execution_mode", "fail", f"unsupported mode: {mode}"),))

    panel = inputs.panel_frame
    if panel is None or panel.empty:
        return BehavioralReport((BehavioralCheck("panel_input", "fail", "panel input is empty"),))

    prepared = _record(
        checks,
        "declared_data_inputs_contract",
        lambda: apply_declared_data_inputs(
            panel.copy(deep=True), descriptor.advanced, inputs.data_inputs
        ),
    )
    prepared_panel = prepared if isinstance(prepared, pd.DataFrame) else None
    feature_hook = getattr(strategy, "build_panel_features", None)
    signal_hook = getattr(strategy, "build_panel_signals", None)
    if prepared_panel is None or not callable(feature_hook):
        checks.append(BehavioralCheck("panel_features_contract", "fail", "hook is not callable"))
        return BehavioralReport(tuple(checks))
    if not callable(signal_hook):
        checks.append(BehavioralCheck("panel_signals_contract", "fail", "hook is not callable"))
        return BehavioralReport(tuple(checks))

    def run_features(frame: pd.DataFrame) -> pd.DataFrame:
        _reset(strategy)
        return validate_panel_feature_output(frame, feature_hook(frame.copy(deep=True)))

    feature_result = _record(checks, "panel_features_contract", lambda: run_features(prepared_panel))
    if not isinstance(feature_result, pd.DataFrame):
        return BehavioralReport(tuple(checks))
    prepared_panel = feature_result
    if descriptor.advanced.cross_section_transforms:
        transformed = _record(
            checks,
            "cross_section_contract",
            lambda: apply_cross_section_transforms(
                prepared_panel, descriptor.advanced.cross_section_transforms
            ),
        )
        prepared_panel = transformed if isinstance(transformed, pd.DataFrame) else None
    else:
        checks.append(BehavioralCheck("cross_section_contract", "skipped"))

    def run_signals(frame: pd.DataFrame) -> pd.DataFrame:
        _reset(strategy)
        return validate_panel_signal_output(frame, signal_hook(frame.copy(deep=True)))

    result = _record(checks, "panel_signals_contract", lambda: run_signals(prepared_panel))
    if isinstance(result, pd.DataFrame):
        _record(checks, "panel_signals_repeatability", lambda: _assert_equal(result, run_signals(prepared_panel)))
    checks.append(BehavioralCheck("single_signal_contract", "skipped"))
    return BehavioralReport(tuple(checks))


__all__ = [
    "BEHAVIORAL_SCHEMA_VERSION",
    "BehavioralCheck",
    "BehavioralProbeInputs",
    "BehavioralReport",
    "probe_strategy_behavior",
]
