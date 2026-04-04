import os
import sys
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
import pytest

# Ensure repo root is on sys.path when running from tests/.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.signal.processor import run_signal_pipeline


pytestmark = pytest.mark.integration


class DummyStrategy:
    STRATEGY_META = {
        "sort_spec": [("score", False)],
        "portfolio_num_j": 1,
        "portfolio_num_i": 2,
        "use_index_timing": False,
        "use_board_timing": False,
        "require_board_member": False,
    }


@contextmanager
def _with_test_env():
    keys = ["FAST_PIPELINE"]
    old = {k: os.environ.get(k) for k in keys}
    os.environ["FAST_PIPELINE"] = "1"
    from config import get_config

    get_config(reload=True)
    try:
        yield
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        get_config(reload=True)


def main():
    strategy = DummyStrategy()
    signal_frames: dict[str, pd.DataFrame] = {}

    df_a = pd.DataFrame(
        {
            "trade_date": ["2024-01-02", "2024-01-03"],
            "stock_code": ["AAA.SZ", "AAA.SZ"],
            "direction": ["buy", "buy"],
            "score": [10.0, 1.0],
        }
    )
    df_b = pd.DataFrame(
        {
            "trade_date": ["2024-01-02", "2024-01-03"],
            "stock_code": ["BBB.SZ", "BBB.SZ"],
            "direction": ["buy", "buy"],
            "score": [5.0, 2.0],
        }
    )
    df_c = pd.DataFrame(
        {
            "trade_date": ["2024-01-02"],
            "stock_code": ["CCC.SZ"],
            "direction": ["buy"],
            "score": [7.0],
        }
    )

    signal_frames["AAA.SZ"] = df_a
    signal_frames["BBB.SZ"] = df_b
    signal_frames["CCC.SZ"] = df_c

    trade_days = [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")]

    with _with_test_env():
        with patch("backtest.signal.processor.get_trade_days", return_value=trade_days):
            from config import get_config
            from core.strategy_spec import get_strategy_spec

            cfg = get_config()
            spec = get_strategy_spec(module=strategy)
            result = run_signal_pipeline(
                        signal_frames=dict(signal_frames),
                return_data=True,
                cfg=cfg,
                spec=spec,
            )

    df_topn = result.topn_df
    out_days = result.trade_days

    if out_days != trade_days:
        raise AssertionError(f"trade_days mismatch: {out_days} vs {trade_days}")
    if df_topn is None or df_topn.empty:
        raise AssertionError("df_topn should not be empty")

    day1 = df_topn.loc[df_topn["trade_date"] == pd.Timestamp("2024-01-02"), "stock_code"].tolist()
    day2 = df_topn.loc[df_topn["trade_date"] == pd.Timestamp("2024-01-03"), "stock_code"].tolist()
    if set(day1) != {"AAA.SZ", "CCC.SZ"}:
        raise AssertionError(f"day1 topn mismatch: {day1}")
    if set(day2) != {"AAA.SZ", "BBB.SZ"}:
        raise AssertionError(f"day2 topn mismatch: {day2}")

    stored = result.topn_df
    if stored is None or len(stored) != len(df_topn):
        raise AssertionError("merged_signals_df result length mismatch")

    print("[OK] signal_processor TopN")


def test_run_signal_pipeline_rejects_candidate_factor_below_one():
    strategy = DummyStrategy()
    signal_frames: dict[str, pd.DataFrame] = {}
    signal_frames["AAA.SZ"] = pd.DataFrame(
        {
            "trade_date": ["2024-01-02"],
            "stock_code": ["AAA.SZ"],
            "direction": ["buy"],
            "score": [10.0],
        }
    )
    trade_days = [pd.Timestamp("2024-01-02")]
    cfg = SimpleNamespace(
        run=SimpleNamespace(
            topn_candidate_factor=0.0,
            quiet=False,
            precheck_tradable_topn=False,
            fast_pipeline=True,
            signal_read_fail_ratio=0.0,
        ),
        backtest=SimpleNamespace(start_time="20240101", end_time="20240131"),
        tushare=SimpleNamespace(trade_cal_start="", trade_cal_end="", exchange=""),
        paths=SimpleNamespace(signal_data=Path("output/signal_data")),
        trade_constraints=SimpleNamespace(require_next_bar=True),
    )

    with patch("backtest.signal.processor.get_trade_days", return_value=trade_days):
        from core.strategy_spec import get_strategy_spec

        spec = get_strategy_spec(module=strategy)
        with pytest.raises(Exception, match=r"topn_candidate_factor=.*必须 >= 1.0"):
            run_signal_pipeline(
                        signal_frames=dict(signal_frames),
                return_data=True,
                cfg=cfg,
                spec=spec,
            )


if __name__ == "__main__":
    main()
