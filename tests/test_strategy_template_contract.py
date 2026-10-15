from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from strategies.spec import get_advanced_strategy_spec, get_strategy_spec
from strategies.templates import capability_showcase, factor_template, iterative_template, template
from tests_support.panel_native_fixtures import run_panel_strategy

pytestmark = pytest.mark.unit

KEY_AND_OHLCV = ("trade_date", "stock_code", "open", "high", "low", "close", "volume")


def _panel(*, rows: int = 140) -> pd.DataFrame:
    frames: list[pd.DataFrame] = []
    for stock_code, scale in (("300001.SZ", 1.0), ("600001.SH", 1.4)):
        step = np.arange(rows, dtype="float64")
        close = scale * (10.0 + step * 0.06 + np.sin(step / 5.0) * 0.1)
        open_ = close * (1.0 - 0.003 * np.cos(step / 4.0))
        frames.append(
            pd.DataFrame(
                {
                    "trade_date": pd.bdate_range("2024-01-02", periods=rows),
                    "stock_code": stock_code,
                    "open": open_,
                    "high": np.maximum(open_, close) * 1.02,
                    "low": np.minimum(open_, close) * 0.98,
                    "close": close,
                    "volume": 1_000_000.0 + (step % 13) * 10_000.0,
                }
            )
        )
    return pd.concat(frames, ignore_index=True)


def _canonical(frame: pd.DataFrame) -> pd.DataFrame:
    return frame.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True)


@pytest.mark.parametrize("module", [template, iterative_template, factor_template])
def test_templates_expose_panel_only_strategy_contract(module) -> None:
    strategy = module.Strategy()

    assert module.STRATEGY_META["execution_mode"] == "panel"
    assert module.STRATEGY_META["strategy_contract_version"] == "2.0"
    assert callable(strategy.compute_features)
    assert callable(strategy.compute_signals)
    assert not hasattr(strategy, "trade_function")
    assert not hasattr(strategy, "build_market_features")


@pytest.mark.parametrize("module", [template, iterative_template])
def test_standard_templates_preserve_panel_and_emit_standard_signals(module) -> None:
    source = _panel().sample(frac=1.0, random_state=20260805).reset_index(drop=True)
    expected = _canonical(source)

    run = run_panel_strategy(module.Strategy(), source, spec=get_strategy_spec(module=module))
    features = run.feature_frame()
    signals = run.signal_frame()

    pd.testing.assert_frame_equal(features.loc[:, KEY_AND_OHLCV], expected.loc[:, KEY_AND_OHLCV], check_exact=True)
    pd.testing.assert_frame_equal(signals.loc[:, KEY_AND_OHLCV], expected.loc[:, KEY_AND_OHLCV], check_exact=True)
    assert {"buy_signal_raw", "sell_signal_raw", "direction"} <= set(signals)
    assert signals["buy_signal_raw"].dtype == bool
    assert signals["sell_signal_raw"].dtype == bool


def test_factor_template_features_are_group_isolated_and_prefix_causal() -> None:
    panel = _panel(rows=300)
    spec = get_strategy_spec(module=factor_template)
    full = run_panel_strategy(factor_template.Strategy(), panel, spec=spec).feature_frame()

    first_rows = full.groupby("stock_code", sort=False).head(1)
    assert first_rows["factor_value"].isna().all()

    prefix_dates = sorted(panel["trade_date"].unique())[:200]
    prefix_panel = panel.loc[panel["trade_date"].isin(prefix_dates)].copy()
    prefix = run_panel_strategy(factor_template.Strategy(), prefix_panel, spec=spec).feature_frame()
    full_prefix = full.loc[full["trade_date"].isin(prefix_dates)].reset_index(drop=True)

    pd.testing.assert_frame_equal(
        prefix.loc[:, ["trade_date", "stock_code", "factor_value"]],
        full_prefix.loc[:, ["trade_date", "stock_code", "factor_value"]],
    )


@pytest.mark.parametrize("module_name", ["iterative_template", "capability_showcase"])
def test_production_templates_compile_and_execute_shared_plan(module_name):
    from backtest.engines.decision_program_executor import DecisionProgramExecutor
    from strategies.api import PricePanel, load_strategy_descriptor

    descriptor = load_strategy_descriptor("strategies.templates." + module_name, reload_module=True)
    assert descriptor.plan.shared_plan.feature_plan is not None
    assert not descriptor.plan.author_hook_compatibility
    frame = _canonical(_panel())
    frame["amount"] = frame["close"] * frame["volume"]
    frame["pct_chg"] = frame.groupby("stock_code", sort=False)["close"].pct_change().fillna(0) * 100
    expected = run_panel_strategy(
        descriptor.strategy,
        frame,
        spec=descriptor.spec,
        cross_section_specs=descriptor.advanced.cross_section_transforms,
    )
    actual = DecisionProgramExecutor(
        descriptor=descriptor, strategy=descriptor.strategy, spec=descriptor.spec, profile_timing=False, timings={}
    ).execute(PricePanel.from_frame(frame))
    assert actual.feature_execution_path == "shared"
    np.testing.assert_array_equal(actual.buy_raw, expected.buy_raw)
    np.testing.assert_array_equal(actual.sell_raw, expected.sell_raw)


@pytest.mark.parametrize("module", [iterative_template, capability_showcase])
@pytest.mark.parametrize("copy_on_write", [False, True])
def test_authoring_hooks_share_readonly_inputs_without_copying_wide_panel(module, copy_on_write):
    from strategies.api import PANEL_SORTED_ATTR

    frame = _canonical(_panel())
    frame["amount"] = frame["close"] * frame["volume"]
    frame["pct_chg"] = frame.groupby("stock_code", sort=False)["close"].pct_change().fillna(0) * 100
    # Extra loaded columns must not be replicated by every author hook.
    frame = pd.concat([frame, pd.DataFrame({f"unused_{i}": frame["close"] for i in range(32)})], axis=1)
    frame.index = pd.RangeIndex(100, 100 + len(frame))
    frame.attrs[PANEL_SORTED_ATTR] = True
    original = frame.copy(deep=True)
    with pd.option_context("mode.copy_on_write", copy_on_write):
        features = module._compute_panel_features(frame)
        assert not (set(KEY_AND_OHLCV[2:]) & set(features))
        pd.testing.assert_index_equal(features.index, frame.index)
        if module is capability_showcase:
            # Obtain framework-injected ranks and aggregates through the real adapter.
            source = (
                run_panel_strategy(
                    module.Strategy(),
                    frame,
                    spec=get_strategy_spec(module=module),
                    cross_section_specs=get_advanced_strategy_spec(module=module).cross_section_transforms,
                )
                .signal_frame()
                .drop(columns=["showcase_score", "buy_signal_raw", "sell_signal_raw", "direction"])
            )
        else:
            source = frame
        source.index = pd.RangeIndex(100, 100 + len(source))
        before = source.copy(deep=True)
        buy, sell, output = module._compute_panel_signals(source)
        pd.testing.assert_index_equal(buy.index, source.index)
        pd.testing.assert_index_equal(sell.index, source.index)
        for name in KEY_AND_OHLCV[2:]:
            assert np.shares_memory(output[name].to_numpy(copy=False), source[name].to_numpy(copy=False))
        pd.testing.assert_frame_equal(source, before, check_exact=True)
    pd.testing.assert_frame_equal(frame, original, check_exact=True)
