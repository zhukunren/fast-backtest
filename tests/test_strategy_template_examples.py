from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from strategies.spec import get_strategy_spec
from strategies.strategy_loader import load_strategy_descriptor
from strategies.templates import factor_template, template
from tests_support.panel_native_fixtures import run_panel_strategy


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


@pytest.mark.parametrize(
    "module_name",
    (
        "strategies.templates.examples.market_rank_example",
        "strategies.templates.examples.mean_reversion_example",
        "strategies.templates.examples.minimal_momentum",
        "strategies.templates.examples.moneyflow_example",
    ),
)
def test_panel_examples_accept_multiple_stocks_on_the_same_dates(
    module_name: str,
) -> None:
    descriptor = load_strategy_descriptor(module_name)
    ordered = _multi_stock_frame()
    shuffled = ordered.sample(frac=1.0, random_state=20260807).reset_index(drop=True)

    expected = run_panel_strategy(
        descriptor.strategy,
        ordered,
        spec=descriptor.spec,
        cross_section_specs=descriptor.advanced.cross_section_transforms,
    ).signal_frame()
    actual = run_panel_strategy(
        descriptor.strategy,
        shuffled,
        spec=descriptor.spec,
        cross_section_specs=descriptor.advanced.cross_section_transforms,
    ).signal_frame()

    pd.testing.assert_frame_equal(actual, expected)
    assert len(actual) == len(ordered)
    assert not actual.duplicated(["stock_code", "trade_date"]).any()


def test_moneyflow_example_declares_and_uses_canonical_raw_fields() -> None:
    descriptor = load_strategy_descriptor(
        "strategies.templates.examples.moneyflow_example"
    )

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
        cross_section_specs=descriptor.advanced.cross_section_transforms,
    )
    out = run.signal_frame()

    assert out["buy_signal_raw"].any()
    assert np.isfinite(out.loc[out["buy_signal_raw"], "score"]).all()
    assert "net_mf_rate" in out.columns
    assert "net_amount" not in out.columns
    assert "net_amount_rate" not in out.columns


def test_moneyflow_example_does_not_fallback_to_noncanonical_aliases() -> None:
    descriptor = load_strategy_descriptor(
        "strategies.templates.examples.moneyflow_example"
    )
    frame = _moneyflow_frame().drop(columns="net_mf_amount")
    frame["net_amount"] = 100.0

    with pytest.raises(KeyError, match="net_mf_amount"):
        run_panel_strategy(
            descriptor.strategy,
            frame,
            spec=descriptor.spec,
            cross_section_specs=descriptor.advanced.cross_section_transforms,
        )


@pytest.mark.parametrize(
    ("module", "builder_name", "expected_feature"),
    (
        (template, "feature_engine", "momentum_20"),
        (factor_template, "_add_factor_features", "factor_value"),
    ),
)
def test_reference_template_feature_formula_runs_only_in_feature_stage(
    monkeypatch: pytest.MonkeyPatch,
    module: object,
    builder_name: str,
    expected_feature: str,
) -> None:
    original = getattr(module, builder_name)
    calls = 0

    def counted(frame: pd.DataFrame) -> pd.DataFrame:
        nonlocal calls
        calls += 1
        return original(frame)

    monkeypatch.setattr(module, builder_name, counted)
    strategy = module.Strategy()
    run = run_panel_strategy(
        strategy,
        _multi_stock_frame(),
        spec=get_strategy_spec(module=strategy),
    )

    assert calls == 1
    assert expected_feature in run.feature_names
