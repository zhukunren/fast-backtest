import sys
from contextlib import contextmanager
from pathlib import Path

import pandas as pd
import pytest
from tests_support import temporary_env

# Ensure repo root is on sys.path when running from tests/.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.allocation.allocator import build_trade_segments
from backtest.pipeline_result import AllocationBuildResult
from core.execution_policy import get_execution_policy
from core.strategy_spec import get_strategy_spec


pytestmark = pytest.mark.integration


class DummyStrategy:
    STRATEGY_META = {
        "sort_spec": [("score", False)],
        "portfolio_num_j": 1,
        "portfolio_num_i": 1,
        "use_index_timing": False,
        "use_board_timing": False,
        "require_board_member": False,
    }


@contextmanager
def _with_test_env():
    with temporary_env({"FAST_PIPELINE": "1"}):
        yield


def main():
    strategy = DummyStrategy()
    price_frames: dict[str, pd.DataFrame] = {}

    trade_days = [
        pd.Timestamp("2024-01-02"),
        pd.Timestamp("2024-01-03"),
        pd.Timestamp("2024-01-04"),
        pd.Timestamp("2024-01-05"),
    ]

    signal_df = pd.DataFrame(
        {
            "trade_date": [trade_days[0], trade_days[-1]],
            "stock_code": ["AAA.SZ", "AAA.SZ"],
            "direction": ["buy", "buy"],
            "score": [1.0, 0.5],
        }
    )

    price_df = pd.DataFrame(
        {
            "trade_date": trade_days,
            "stock_code": ["AAA.SZ"] * len(trade_days),
            "open": [10.0, 10.5, 10.2, 10.1],
            "high": [10.6, 10.8, 10.4, 10.3],
            "low": [9.9, 10.2, 10.0, 10.0],
            "close": [10.4, 10.3, 10.1, 10.2],
            "volume": [1000, 1100, 1200, 1300],
            "direction": ["buy", "", "sell", ""],
        }
    )

    price_frames["AAA.SZ"] = price_df

    with _with_test_env():
        from config import get_config

        cfg = get_config()
        spec = get_strategy_spec(module=strategy)
        policy = get_execution_policy(cfg)
        out = build_trade_segments(
            price_frames=price_frames,
            signal_df=signal_df,
            trade_days=trade_days,
            trade_func=lambda df: df,
            execution_policy=policy,
            cfg=cfg,
            spec=spec,
        )

    assert isinstance(out, AllocationBuildResult)
    df_out = out.trading_dfs.get("df_1_1")
    if df_out is None or df_out.empty:
        raise AssertionError("df_1_1 should not be empty")

    out_days = pd.to_datetime(df_out["trade_date"]).tolist()
    if out_days != trade_days:
        raise AssertionError(f"trade_date mismatch: {out_days} vs {trade_days}")

    codes = df_out["stock_code"].tolist()
    if codes[:3] != ["AAA.SZ", "AAA.SZ", "AAA.SZ"]:
        raise AssertionError(f"allocated codes mismatch: {codes}")
    if codes[3] is not None and str(codes[3]).strip() != "":
        raise AssertionError(f"expected empty slot on last day, got: {codes[3]!r}")

    print("[OK] trading_allocator basic")


def test_trading_allocator_basic():
    main()


def test_allocator_starts_segment_from_selected_later_buy_candidate():
    strategy = DummyStrategy()
    trade_days = [
        pd.Timestamp("2024-01-02"),
        pd.Timestamp("2024-01-03"),
        pd.Timestamp("2024-01-04"),
        pd.Timestamp("2024-01-05"),
        pd.Timestamp("2024-01-08"),
    ]
    signal_df = pd.DataFrame(
        {
            "trade_date": [trade_days[1]],
            "stock_code": ["AAA.SZ"],
            "direction": ["buy"],
            "score": [1.0],
        }
    )
    price_frames = {
        "AAA.SZ": pd.DataFrame(
            {
                "trade_date": trade_days,
                "stock_code": ["AAA.SZ"] * len(trade_days),
                "open": [10.0, 11.0, 12.0, 13.0, 14.0],
                "high": [10.5, 11.5, 12.5, 13.5, 14.5],
                "low": [9.5, 10.5, 11.5, 12.5, 13.5],
                "close": [10.0, 11.0, 12.0, 13.0, 14.0],
                "volume": [1000.0, 1000.0, 1000.0, 1000.0, 1000.0],
                "direction": ["buy", "buy", "", "sell", ""],
            }
        )
    }

    with _with_test_env():
        from config import get_config

        cfg = get_config()
        spec = get_strategy_spec(module=strategy)
        policy = get_execution_policy(cfg)
        out = build_trade_segments(
            price_frames=price_frames,
            signal_df=signal_df,
            trade_days=trade_days,
            trade_func=lambda df: df,
            execution_policy=policy,
            cfg=cfg,
            spec=spec,
        )

    df_out = out.trading_dfs["df_1_1"]
    assert pd.isna(df_out.loc[0, "stock_code"])
    assert df_out.loc[1, "stock_code"] == "AAA.SZ"
    assert df_out.loc[1, "direction"] == "buy"
    assert df_out.loc[3, "stock_code"] == "AAA.SZ"
    assert df_out.loc[3, "direction"] == "sell"


def test_allocator_uses_sell_signal_event_for_segment_exit():
    strategy = DummyStrategy()
    trade_days = [
        pd.Timestamp("2024-01-02"),
        pd.Timestamp("2024-01-03"),
        pd.Timestamp("2024-01-04"),
        pd.Timestamp("2024-01-05"),
    ]
    signal_df = pd.DataFrame(
        {
            "trade_date": [trade_days[0]],
            "stock_code": ["AAA.SZ"],
            "direction": ["buy"],
            "score": [1.0],
        }
    )
    price_frames = {
        "AAA.SZ": pd.DataFrame(
            {
                "trade_date": trade_days,
                "stock_code": ["AAA.SZ"] * len(trade_days),
                "open": [10.0, 11.0, 12.0, 13.0],
                "high": [10.5, 11.5, 12.5, 13.5],
                "low": [9.5, 10.5, 11.5, 12.5],
                "close": [10.0, 11.0, 12.0, 13.0],
                "volume": [1000.0, 1000.0, 1000.0, 1000.0],
                "direction": ["buy", "", "buy", ""],
                "sell_signal": [False, False, True, False],
            }
        )
    }

    with _with_test_env():
        from config import get_config

        cfg = get_config()
        spec = get_strategy_spec(module=strategy)
        policy = get_execution_policy(cfg)
        out = build_trade_segments(
            price_frames=price_frames,
            signal_df=signal_df,
            trade_days=trade_days,
            trade_func=lambda df: df,
            execution_policy=policy,
            cfg=cfg,
            spec=spec,
        )

    df_out = out.trading_dfs["df_1_1"]
    assert df_out.loc[2, "stock_code"] == "AAA.SZ"
    assert df_out.loc[2, "direction"] == "sell"
    assert pd.isna(df_out.loc[3, "stock_code"])


if __name__ == "__main__":
    main()
