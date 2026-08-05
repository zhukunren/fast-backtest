from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from strategies.strategy_loader import load_strategy_descriptor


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

    features = descriptor.strategy.build_panel_features(_moneyflow_frame())
    out = descriptor.strategy.build_panel_signals(features)

    assert out["direction"].eq("buy").any()
    assert np.isfinite(out.loc[out["direction"].eq("buy"), "score"]).all()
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
        descriptor.strategy.build_panel_features(frame)
