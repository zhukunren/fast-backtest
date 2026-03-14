import sys
from pathlib import Path
from types import SimpleNamespace

import pandas as pd

# Ensure repo root is on sys.path when running from tests/.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.signal.precheck import precheck_tradable
from core.global_store import create_store
from core.constants import DIRECTION_BUY


def _fake_cfg():
    run = SimpleNamespace(precheck_tradable_topn=True, fast_pipeline=True)
    trade_constraints = SimpleNamespace(
        require_next_bar=True,
        enable_no_trade_day=True,
        enable_limit=False,
        limit_up_pct=0.1,
        limit_down_pct=0.1,
        enable_volume_limit=False,
        max_participation_rate=1.0,
    )
    paths = SimpleNamespace(stock_data=Path("."))
    return SimpleNamespace(run=run, trade_constraints=trade_constraints, paths=paths)


def test_precheck_filters_signal_when_volume_column_missing():
    store = create_store()
    price_df = pd.DataFrame(
        {
            "trade_date": ["2024-01-02", "2024-01-03"],
            "stock_code": ["AAA.SZ", "AAA.SZ"],
            "open": [10.0, 10.0],
            "high": [10.2, 10.0],
            "low": [9.8, 10.0],
            "close": [10.0, 10.0],
            "direction": ["", ""],
        }
    )
    store.prices.stock_data_dict["AAA.SZ"] = price_df

    signals = pd.DataFrame(
        {
            "trade_date": ["2024-01-02"],
            "stock_code": ["AAA.SZ"],
            "direction": [DIRECTION_BUY],
        }
    )

    cfg = _fake_cfg()
    out = precheck_tradable(signals, store=store, cfg=cfg)

    assert out.empty


def main():
    store = create_store()
    price_df = pd.DataFrame(
        {
            "trade_date": ["2024-01-02", "2024-01-03"],
            "stock_code": ["AAA.SZ", "AAA.SZ"],
            "open": [10.0, 10.0],
            "high": [10.2, 10.0],
            "low": [9.8, 10.0],
            "close": [10.0, 10.0],
            "direction": ["", ""],
            "volume": [1000, 0],
        }
    )
    store.prices.stock_data_dict["AAA.SZ"] = price_df

    signals = pd.DataFrame(
        {
            "trade_date": ["2024-01-02"],
            "stock_code": ["AAA.SZ"],
            "direction": [DIRECTION_BUY],
        }
    )

    cfg = _fake_cfg()
    out = precheck_tradable(signals, store=store, cfg=cfg)

    if not out.empty:
        raise AssertionError(f"expected signal to be filtered, got rows={len(out)}")

    test_precheck_filters_signal_when_volume_column_missing()

    print("[OK] signal_precheck no_trade_day")


if __name__ == "__main__":
    main()
