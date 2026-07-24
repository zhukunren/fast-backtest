from __future__ import annotations

from types import SimpleNamespace

import pandas as pd

from backtest.reporting.single_stock_outputs import write_single_stock_outputs


def test_write_single_stock_outputs_persists_all_frames(tmp_path) -> None:
    cfg = SimpleNamespace(
        paths=SimpleNamespace(
            signal_data=tmp_path / "signals",
            stock_data=tmp_path / "prices",
            trade_data=tmp_path / "trades",
        )
    )
    signal_payload = pd.DataFrame([{"trade_date": "2024-01-02", "direction": "buy"}])
    price_df = pd.DataFrame([{"trade_date": "2024-01-02", "close": 10.0}])
    trades_df = pd.DataFrame([{"trade_date": "2024-01-03", "side": "buy"}])

    write_single_stock_outputs(
        cfg=cfg,
        stock_code="AAA.SZ",
        signal_payload=signal_payload,
        price_df=price_df,
        trades_df=trades_df,
    )

    assert pd.read_csv(tmp_path / "signals" / "AAA.SZ_signal.csv").to_dict("records") == signal_payload.to_dict("records")
    assert pd.read_csv(tmp_path / "prices" / "AAA.SZ_data.csv").to_dict("records") == price_df.to_dict("records")
    assert pd.read_csv(tmp_path / "trades" / "AAA.SZ_trades.csv").to_dict("records") == trades_df.to_dict("records")
