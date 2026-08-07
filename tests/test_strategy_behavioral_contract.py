from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from backtest.panel_native import FeatureBatch, SignalBatch
from strategies.advanced import AdvancedStrategySpec
from strategies.authoring.behavioral import (
    BehavioralCheck,
    BehavioralProbeInputs,
    BehavioralReport,
    probe_strategy_behavior,
)


pytestmark = pytest.mark.unit


def _panel_frame() -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    for stock_code, offset in (("AAA.SZ", 0.0), ("BBB.SZ", 10.0)):
        for day in range(1, 5):
            close = offset + float(day)
            rows.append(
                {
                    "trade_date": pd.Timestamp(f"2024-01-0{day}"),
                    "stock_code": stock_code,
                    "open": close,
                    "high": close + 0.5,
                    "low": close - 0.5,
                    "close": close,
                    "volume": 100.0 + day,
                }
            )
    return pd.DataFrame(rows)


def _descriptor(strategy: object) -> SimpleNamespace:
    return SimpleNamespace(
        strategy=strategy,
        advanced=AdvancedStrategySpec(),
        spec=SimpleNamespace(use_market_features=False),
    )


class _CausalPanelStrategy:
    STRATEGY_META = {"execution_mode": "panel"}

    def compute_features(self, panel) -> FeatureBatch:
        close = np.asarray(panel.column("close"), dtype=float)
        return FeatureBatch(columns={"score": close.copy()})

    def compute_signals(self, panel) -> SignalBatch:
        score = np.asarray(panel.column("score"), dtype=float)
        return SignalBatch(
            buy_raw=score > 2.0,
            sell_raw=np.zeros(panel.row_count, dtype=bool),
            columns={},
        )


class _FutureLeakingPanelStrategy(_CausalPanelStrategy):
    def compute_features(self, panel) -> FeatureBatch:
        close = np.asarray(panel.column("close"), dtype=float)
        return FeatureBatch(columns={"score": np.full(panel.row_count, close[-1])})


class _CausalSingleStrategy:
    STRATEGY_META = {"execution_mode": "single"}

    def __init__(self) -> None:
        self.reset_count = 0

    def reset_runtime_state(self) -> None:
        self.reset_count += 1

    def build_single_signals(self, frame: pd.DataFrame) -> pd.DataFrame:
        out = frame.copy()
        out["buy_raw"] = out["close"].gt(2.0)
        return out


class _FutureLeakingSingleStrategy(_CausalSingleStrategy):
    def build_single_signals(self, frame: pd.DataFrame) -> pd.DataFrame:
        out = frame.copy()
        out["future_value"] = float(out["close"].iloc[-1])
        return out


class _FailingFeatureStrategy(_CausalPanelStrategy):
    def compute_features(self, panel) -> FeatureBatch:
        raise RuntimeError("feature failure")


class _FailingSignalStrategy(_CausalPanelStrategy):
    def compute_signals(self, panel) -> SignalBatch:
        raise RuntimeError("signal failure")


def _probe(strategy: object, frame: pd.DataFrame):
    return probe_strategy_behavior(
        _descriptor(strategy),
        BehavioralProbeInputs(
            single_stock_frame=frame.loc[frame["stock_code"].eq("AAA.SZ")].copy(),
            panel_frame=frame,
            prefix_rows=4,
        ),
    )


def test_behavioral_probe_passes_order_invariance_and_prefix_causality() -> None:
    report = _probe(_CausalPanelStrategy(), _panel_frame().sample(frac=1.0, random_state=7))
    statuses = {check.code: check.status for check in report.checks}

    assert report.ok is True
    assert statuses["panel_signal_order_invariance"] == "pass"
    assert statuses["panel_signal_prefix_causality"] == "pass"


def test_behavioral_probe_reports_explicit_prefix_causality_diagnostic() -> None:
    report = _probe(_FutureLeakingPanelStrategy(), _panel_frame())
    check = next(item for item in report.checks if item.code == "panel_signal_prefix_causality")

    assert report.ok is False
    assert check.status == "fail"
    assert "AssertionError" in check.message
    assert "score" in check.message


def test_behavioral_report_serializes_pass_fail_and_skipped_counts() -> None:
    report = BehavioralReport(
        (
            BehavioralCheck("a", "pass"),
            BehavioralCheck("b", "fail", "diagnostic"),
            BehavioralCheck("c", "skipped"),
        )
    )

    assert report.ok is False
    assert report.to_dict() == {
        "schema_version": "1.0",
        "ok": False,
        "checks": [
            {"code": "a", "status": "pass", "message": ""},
            {"code": "b", "status": "fail", "message": "diagnostic"},
            {"code": "c", "status": "skipped", "message": ""},
        ],
        "summary": {"pass": 1, "fail": 1, "skipped": 1},
    }


def test_behavioral_probe_handles_fixed_empty_and_unsupported_modes() -> None:
    fixed = SimpleNamespace(STRATEGY_META={"execution_mode": "fixed_rebalance"})
    fixed_report = probe_strategy_behavior(
        _descriptor(fixed),
        BehavioralProbeInputs(single_stock_frame=pd.DataFrame()),
    )
    assert fixed_report.ok is True
    assert fixed_report.checks[0].code == "fixed_rebalance_contract"

    empty_report = probe_strategy_behavior(
        _descriptor(_CausalPanelStrategy()),
        BehavioralProbeInputs(single_stock_frame=pd.DataFrame()),
    )
    assert empty_report.checks[0] == BehavioralCheck(
        "single_stock_input", "fail", "input is empty"
    )

    unsupported = SimpleNamespace(STRATEGY_META={"execution_mode": "intraday"})
    unsupported_report = probe_strategy_behavior(
        _descriptor(unsupported),
        BehavioralProbeInputs(single_stock_frame=_panel_frame().iloc[:2]),
    )
    assert unsupported_report.checks[0].code == "execution_mode"
    assert unsupported_report.ok is False


def test_single_strategy_probe_covers_invariance_causality_and_reset() -> None:
    strategy = _CausalSingleStrategy()
    frame = _panel_frame().loc[lambda value: value["stock_code"].eq("AAA.SZ")]
    report = probe_strategy_behavior(
        _descriptor(strategy),
        BehavioralProbeInputs(single_stock_frame=frame.sample(frac=1.0, random_state=3)),
    )
    statuses = {check.code: check.status for check in report.checks}

    assert report.ok is True
    assert statuses["single_signal_contract"] == "pass"
    assert statuses["single_signal_repeatability"] == "pass"
    assert statuses["single_signal_order_invariance"] == "pass"
    assert statuses["single_signal_prefix_causality"] == "pass"
    assert statuses["panel_contract"] == "skipped"
    assert strategy.reset_count >= 4


def test_single_strategy_probe_reports_missing_hook_and_future_leakage() -> None:
    missing_hook = SimpleNamespace(STRATEGY_META={"execution_mode": "single"})
    frame = _panel_frame().loc[lambda value: value["stock_code"].eq("AAA.SZ")]
    missing_report = probe_strategy_behavior(
        _descriptor(missing_hook),
        BehavioralProbeInputs(single_stock_frame=frame),
    )
    assert missing_report.checks[0].code == "build_single_signals"

    leaking_report = probe_strategy_behavior(
        _descriptor(_FutureLeakingSingleStrategy()),
        BehavioralProbeInputs(single_stock_frame=frame),
    )
    leaking_check = next(
        check for check in leaking_report.checks if check.code == "single_signal_prefix_causality"
    )
    assert leaking_check.status == "fail"
    assert "AssertionError" in leaking_check.message


def test_single_strategy_probe_can_skip_optional_invariance_checks() -> None:
    frame = _panel_frame().loc[lambda value: value["stock_code"].eq("AAA.SZ")].iloc[:1]
    report = probe_strategy_behavior(
        _descriptor(_CausalSingleStrategy()),
        BehavioralProbeInputs(
            single_stock_frame=frame,
            check_order_invariance=False,
            check_prefix_causality=False,
        ),
    )
    statuses = {check.code: check.status for check in report.checks}
    assert statuses["single_signal_order_invariance"] == "skipped"
    assert statuses["single_signal_prefix_causality"] == "skipped"


def test_panel_probe_reports_missing_inputs_and_hooks() -> None:
    single = _panel_frame().loc[lambda value: value["stock_code"].eq("AAA.SZ")]
    missing_panel = probe_strategy_behavior(
        _descriptor(_CausalPanelStrategy()),
        BehavioralProbeInputs(single_stock_frame=single),
    )
    assert missing_panel.checks[0].code == "panel_input"

    missing_feature = SimpleNamespace(STRATEGY_META={"execution_mode": "panel"})
    feature_report = probe_strategy_behavior(
        _descriptor(missing_feature),
        BehavioralProbeInputs(single_stock_frame=single, panel_frame=_panel_frame()),
    )
    assert feature_report.checks[-1].code == "panel_features_contract"
    assert feature_report.checks[-1].status == "fail"

    missing_signal = SimpleNamespace(
        STRATEGY_META={"execution_mode": "panel"},
        compute_features=_CausalPanelStrategy().compute_features,
    )
    signal_report = probe_strategy_behavior(
        _descriptor(missing_signal),
        BehavioralProbeInputs(single_stock_frame=single, panel_frame=_panel_frame()),
    )
    assert signal_report.checks[-1].code == "panel_signals_contract"
    assert signal_report.checks[-1].status == "fail"


@pytest.mark.parametrize(
    ("strategy", "failed_code", "message"),
    [
        (_FailingFeatureStrategy(), "panel_features_contract", "feature failure"),
        (_FailingSignalStrategy(), "panel_signals_contract", "signal failure"),
    ],
)
def test_panel_probe_returns_explicit_hook_failure_diagnostics(
    strategy: object,
    failed_code: str,
    message: str,
) -> None:
    report = _probe(strategy, _panel_frame())
    check = next(item for item in report.checks if item.code == failed_code)
    assert check.status == "fail"
    assert message in check.message


def test_panel_probe_can_skip_order_and_prefix_checks() -> None:
    frame = _panel_frame().loc[lambda value: value["trade_date"].eq(pd.Timestamp("2024-01-01"))]
    single = frame.loc[lambda value: value["stock_code"].eq("AAA.SZ")]
    report = probe_strategy_behavior(
        _descriptor(_CausalPanelStrategy()),
        BehavioralProbeInputs(
            single_stock_frame=single,
            panel_frame=frame,
            check_order_invariance=False,
            check_prefix_causality=True,
        ),
    )
    statuses = {check.code: check.status for check in report.checks}
    assert statuses["panel_signal_order_invariance"] == "skipped"
    assert statuses["panel_signal_prefix_causality"] == "skipped"
