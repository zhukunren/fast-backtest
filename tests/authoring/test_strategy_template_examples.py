from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from strategies.spec import get_advanced_strategy_spec, get_strategy_spec
from strategies.strategy_loader import load_strategy_descriptor
from strategies.templates import capability_showcase, factor_template, template
from tests.support.panel_native_fixtures import run_panel_strategy

pytestmark = pytest.mark.unit


def _moneyflow_frame(rows: int = 30) -> pd.DataFrame:
    close = np.linspace(10.0, 13.0, rows)
    return pd.DataFrame(
        {
            "trade_date": pd.date_range("2024-01-02", periods=rows),
            "stock_code": ["000001.SZ"] * rows,
            "open": close - 0.1,
            "high": close + 0.2,
            "low": close - 0.2,
            "close": close,
            "volume": np.linspace(1_000_000.0, 1_300_000.0, rows),
            "amount": np.linspace(10_000.0, 13_000.0, rows),
            "net_mf_amount": np.linspace(100.0, 160.0, rows),
        }
    )


def _multi_stock_frame(rows: int = 90) -> pd.DataFrame:
    frames: list[pd.DataFrame] = []
    for offset, stock_code in enumerate(("300001.SZ", "600001.SH")):
        frame = _moneyflow_frame(rows)
        frame["stock_code"] = stock_code
        scale = 1.0 + offset * 0.2
        for column in ("open", "high", "low", "close"):
            frame[column] *= scale
        frame["volume"] *= 1.0 + offset * 0.1
        frame["amount"] = frame["close"] * frame["volume"] / 1000.0
        frame["net_mf_amount"] *= 1.0 + offset * 0.15
        frames.append(frame)
    return pd.concat(frames, ignore_index=True)


def _capability_showcase_frame(rows: int = 140) -> pd.DataFrame:
    dates = pd.bdate_range("2024-01-02", periods=rows)
    frames: list[pd.DataFrame] = []
    for offset, stock_code in enumerate(("000001.SZ", "000002.SZ", "600001.SH", "600002.SH")):
        step = np.arange(rows, dtype="float64")
        close = (10.0 + step * 0.08 + np.sin(step / 6.0) * 0.12) * (1.0 + offset * 0.03)
        open_ = close * (1.0 - 0.002 * np.cos(step / 5.0))
        high = np.maximum(open_, close) * 1.02
        low = np.minimum(open_, close) * 0.98
        volume = 1_000_000.0 * (1.0 + offset * 0.15) + (step % 11) * 20_000.0
        amount = close * volume / 1000.0
        pct_chg = pd.Series(close).pct_change().fillna(0.0).to_numpy() * 100.0
        frames.append(
            pd.DataFrame(
                {
                    "trade_date": dates,
                    "stock_code": stock_code,
                    "open": open_,
                    "high": high,
                    "low": low,
                    "close": close,
                    "volume": volume,
                    "amount": amount,
                    "pct_chg": pct_chg,
                }
            )
        )
    return pd.concat(frames, ignore_index=True)


def test_complex_signal_template_preserves_prefix_causality_and_input_ownership():
    module_name = "strategies.templates.examples.complex_signal_example"
    descriptor = load_strategy_descriptor(module_name)
    frame = _capability_showcase_frame()
    frame["float_share"] = frame["stock_code"].map(
        {"000001.SZ": 1000.0, "000002.SZ": 2000.0, "600001.SH": 3000.0, "600002.SH": 4000.0}
    )
    original = frame.copy(deep=True)
    full = run_panel_strategy(
        descriptor.strategy, frame, spec=descriptor.spec, cross_section_specs=descriptor.advanced.cross_section_specs
    ).signal_frame()
    dates = sorted(frame["trade_date"].unique())[:80]
    subset = frame.loc[frame["trade_date"].isin(dates)].copy()
    prefix = run_panel_strategy(
        descriptor.strategy, subset, spec=descriptor.spec, cross_section_specs=descriptor.advanced.cross_section_specs
    ).signal_frame()
    expected = full.loc[full["trade_date"].isin(dates)].reset_index(drop=True)
    pd.testing.assert_frame_equal(prefix, expected)
    pd.testing.assert_frame_equal(frame, original)
    assert {"log_size", "residual", "strength_pct", "market_breadth", "candidate_priority"} <= set(full)
    assert np.isfinite(full.loc[full["buy_signal_raw"], "candidate_priority"]).all()
    assert descriptor.spec.use_index_timing and descriptor.risk_control.enable_dd


def test_complex_target_weights_use_actual_account_and_keep_absolute_limits():
    from types import SimpleNamespace

    from strategies.templates.examples import complex_target_weight_example as example

    frame = pd.DataFrame(
        {
            "stock_code": ["300001.SZ", "300002.SZ", "300003.SZ", "300004.SZ"],
            "eligible": [True] * 4,
            "strength_pct": [0.2, 0.21, 0.22, 0.23],
            "market_breadth": [0.7] * 4,
            "volatility": [0.02] * 4,
        }
    )
    context = SimpleNamespace(
        market_slice=frame, actual_weights={"300004.SZ": 0.1}, last_target_weights={"300001.SZ": 1.0}
    )
    weights = example.build_target_weights(context)
    assert set(weights) == {"300001.SZ", "300002.SZ", "300004.SZ"}
    assert sum(weights.values()) == pytest.approx(0.6) and max(weights.values()) <= 0.25
    assert example.Strategy().STRATEGY_META["portfolio_construction"]["allocation_method"] == "custom"
    assert "sort_spec" not in example.STRATEGY_META and not hasattr(example.Strategy(), "compute_signals")
    context.market_slice = frame.assign(eligible=False)
    assert example.build_target_weights(context) == {}


@pytest.mark.parametrize(
    "name",
    [
        "cross_section",
        "extra_price_columns",
        "panel_features",
        "panel_signals",
        "time_series_rules",
        "typed_parameters",
    ],
)
def test_capability_signal_examples_emit_aligned_finite_intent(name):
    descriptor = load_strategy_descriptor("strategies.templates.examples.capabilities." + name)
    frame = _multi_stock_frame()
    original = frame.copy(deep=True)
    result = run_panel_strategy(
        descriptor.strategy, frame, spec=descriptor.spec, cross_section_specs=descriptor.advanced.cross_section_specs
    ).signal_frame()
    assert result["buy_signal_raw"].any()
    assert np.isfinite(result.loc[result["buy_signal_raw"], "candidate_priority"]).all()
    assert len(result) == len(frame)
    pd.testing.assert_frame_equal(frame, original)


@pytest.mark.parametrize(
    "module_name",
    (
        "strategies.templates.examples.market_rank_example",
        "strategies.templates.examples.mean_reversion_example",
        "strategies.templates.examples.minimal_momentum",
        "strategies.templates.examples.moneyflow_example",
    ),
)
def test_panel_examples_accept_multiple_stocks_on_the_same_dates(module_name: str) -> None:
    descriptor = load_strategy_descriptor(module_name)
    ordered = _multi_stock_frame()
    shuffled = ordered.sample(frac=1.0, random_state=20260807).reset_index(drop=True)

    expected = run_panel_strategy(
        descriptor.strategy, ordered, spec=descriptor.spec, cross_section_specs=descriptor.advanced.cross_section_specs
    ).signal_frame()
    actual = run_panel_strategy(
        descriptor.strategy, shuffled, spec=descriptor.spec, cross_section_specs=descriptor.advanced.cross_section_specs
    ).signal_frame()

    pd.testing.assert_frame_equal(actual, expected)
    assert len(actual) == len(ordered)
    assert not actual.duplicated(["stock_code", "trade_date"]).any()


def test_moneyflow_example_declares_and_uses_canonical_raw_fields() -> None:
    descriptor = load_strategy_descriptor("strategies.templates.examples.moneyflow_example")

    assert descriptor.spec.price_columns == ("amount", "net_mf_amount")
    assert descriptor.spec.required_fields == (
        "trade_date",
        "stock_code",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "amount",
        "net_mf_amount",
    )
    assert descriptor.requirements.ready is True

    run = run_panel_strategy(
        descriptor.strategy,
        _moneyflow_frame(),
        spec=descriptor.spec,
        cross_section_specs=descriptor.advanced.cross_section_specs,
    )
    out = run.signal_frame()

    assert out["buy_signal_raw"].any()
    assert np.isfinite(out.loc[out["buy_signal_raw"], "score"]).all()
    assert "net_mf_rate" in out.columns
    assert "net_amount" not in out.columns
    assert "net_amount_rate" not in out.columns


def test_moneyflow_example_does_not_fallback_to_noncanonical_aliases() -> None:
    descriptor = load_strategy_descriptor("strategies.templates.examples.moneyflow_example")
    frame = _moneyflow_frame().drop(columns="net_mf_amount")
    frame["net_amount"] = 100.0

    with pytest.raises(KeyError, match="net_mf_amount"):
        run_panel_strategy(
            descriptor.strategy,
            frame,
            spec=descriptor.spec,
            cross_section_specs=descriptor.advanced.cross_section_specs,
        )


def test_capability_showcase_exposes_complete_v1_panel_wiring() -> None:
    descriptor = load_strategy_descriptor("strategies.templates.capability_showcase")
    spec = get_strategy_spec(module=capability_showcase)
    advanced = get_advanced_strategy_spec(module=capability_showcase)

    assert descriptor.requirements.ready is True
    assert spec.feature_scope == "stock"
    assert spec.price_columns == ("amount", "pct_chg")
    assert len(advanced.cross_section_specs) == 8
    assert sum(item.method == "rank" for item in advanced.cross_section_specs) == 4
    assert set(advanced.parameters) == {
        "momentum_lookback",
        "fast_window",
        "slow_window",
        "entry_rank_cutoff",
        "market_breadth_floor",
        "min_breakout_count",
        "signal_mode",
    }
    assert {"cross_section", "typed_parameters", "extra_price_columns"} <= set(descriptor.requirements.capabilities)

    source = _capability_showcase_frame()
    shuffled = source.sample(frac=1.0, random_state=20260904).reset_index(drop=True)
    expected = run_panel_strategy(
        descriptor.strategy, source, spec=spec, cross_section_specs=advanced.cross_section_specs
    ).signal_frame()
    actual = run_panel_strategy(
        descriptor.strategy, shuffled, spec=spec, cross_section_specs=advanced.cross_section_specs
    ).signal_frame()

    pd.testing.assert_frame_equal(actual, expected)
    assert len(actual) == len(source)
    assert not actual.duplicated(["stock_code", "trade_date"]).any()
    assert {"amount", "pct_chg", "mf_momentum", "mf_liquidity", "mf_low_volatility"} <= set(actual)
    assert {
        "momentum_rank",
        "liquidity_rank",
        "low_volatility_rank",
        "market_up_ratio",
        "market_breakout_count",
        "mf_volume_ratio",
        "mf_return_5",
        "cs_momentum_pct",
        "cs_liquidity_z",
        "cs_momentum_neutral",
        "showcase_score",
    } <= set(actual)
    assert actual["buy_signal_raw"].dtype == bool
    assert actual["sell_signal_raw"].dtype == bool
    assert actual.loc[actual["buy_signal_raw"], "showcase_score"].map(np.isfinite).all()


@pytest.mark.parametrize(
    ("module", "builder_name", "expected_feature"),
    ((template, "feature_engine", "momentum_20"), (factor_template, "_add_factor_features", "factor_value")),
)
def test_reference_template_feature_formula_runs_only_in_feature_stage(
    monkeypatch: pytest.MonkeyPatch, module: object, builder_name: str, expected_feature: str
) -> None:
    original = getattr(module, builder_name)
    calls = 0

    def counted(frame: pd.DataFrame) -> pd.DataFrame:
        nonlocal calls
        calls += 1
        return original(frame)

    monkeypatch.setattr(module, builder_name, counted)
    strategy = module.Strategy()
    run = run_panel_strategy(strategy, _multi_stock_frame(), spec=get_strategy_spec(module=strategy))

    assert calls == 1
    assert expected_feature in run.feature_names
