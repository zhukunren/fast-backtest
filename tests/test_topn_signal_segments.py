from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.evaluation.topn_signal_segments import evaluate_topn_signal_trade_segments
from core.global_store import create_store


def _make_cfg(tmp_path: Path):
    return SimpleNamespace(
        run=SimpleNamespace(
            fast_pipeline=True,
            allow_missing_stock_data=False,
        ),
        paths=SimpleNamespace(
            signal_data=str(tmp_path / "signal_data"),
            stock_data=str(tmp_path / "stock_data"),
        ),
    )


def _make_policy(
    *,
    buy_timing: str = "next_open",
    sell_timing: str = "signal_close",
    shift_t1_sell: bool = False,
    allow_intraday: bool = False,
):
    return SimpleNamespace(
        buy_timing=buy_timing,
        sell_timing=sell_timing,
        shift_t1_sell=shift_t1_sell,
        allow_intraday=allow_intraday,
    )


def test_evaluate_topn_signal_trade_segments_handles_entry_day_sell_close(tmp_path: Path):
    cfg = _make_cfg(tmp_path)
    policy = _make_policy(sell_timing="signal_close")
    store = create_store()

    topn_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
            "stock_code": ["AAA.SZ", "BBB.SZ"],
        }
    )
    store.prices.stock_data_dict["AAA.SZ"] = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
            "stock_code": ["AAA.SZ"] * 3,
            "open": [10.0, 11.0, 12.0],
            "high": [10.3, 11.6, 12.3],
            "low": [9.8, 10.8, 11.8],
            "close": [10.2, 11.5, 12.1],
            "direction": ["buy", "sell", ""],
        }
    )
    store.prices.stock_data_dict["BBB.SZ"] = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-03", "2024-01-04", "2024-01-05"]),
            "stock_code": ["BBB.SZ"] * 3,
            "open": [20.0, 19.5, 19.2],
            "high": [20.4, 19.8, 19.3],
            "low": [19.7, 19.1, 17.8],
            "close": [20.2, 19.6, 18.0],
            "direction": ["buy", "", "sell"],
        }
    )

    details_df, summary_df = evaluate_topn_signal_trade_segments(
        topn_df,
        store=store,
        execution_policy=policy,
        cfg=cfg,
    )

    assert details_df["stock_code"].tolist() == ["AAA.SZ", "BBB.SZ"]
    assert pd.to_datetime(details_df["buy_date"]).tolist() == [
        pd.Timestamp("2024-01-03"),
        pd.Timestamp("2024-01-04"),
    ]
    assert pd.to_datetime(details_df["sell_date"]).tolist() == [
        pd.Timestamp("2024-01-04"),
        pd.Timestamp("2024-01-05"),
    ]
    assert abs(float(details_df.loc[0, "trade_return"]) - (12.1 / 11.0 - 1.0)) < 1e-12
    assert abs(float(details_df.loc[1, "trade_return"]) - (18.0 / 19.5 - 1.0)) < 1e-12
    assert int(details_df.loc[0, "segment_rows"]) == 3
    assert int(details_df.loc[1, "segment_rows"]) == 3

    assert int(summary_df.loc[0, "TopN后交易段交易笔数"]) == 2
    assert int(summary_df.loc[0, "TopN后交易段收益率为正的交易笔数"]) == 1
    assert int(summary_df.loc[0, "TopN后交易段收益率为负的交易笔数"]) == 1
    assert int(summary_df.loc[0, "TopN后交易段收益率为0的交易笔数"]) == 0
    assert abs(float(summary_df.loc[0, "TopN后交易段胜率"]) - 0.5) < 1e-12
    assert store.signals.topn_trade_segments_df is not None
    assert store.signals.topn_trade_segments_summary_df is not None


def test_evaluate_topn_signal_trade_segments_supports_next_open_and_final_exit(tmp_path: Path):
    cfg = _make_cfg(tmp_path)
    policy = _make_policy(sell_timing="next_open")
    store = create_store()

    topn_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-04"]),
            "stock_code": ["AAA.SZ", "CCC.SZ"],
        }
    )
    store.prices.stock_data_dict["AAA.SZ"] = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
            "stock_code": ["AAA.SZ"] * 3,
            "open": [10.0, 11.0, 12.0],
            "high": [10.3, 11.2, 12.3],
            "low": [9.8, 10.8, 11.8],
            "close": [10.2, 11.1, 12.2],
            "direction": ["buy", "sell", ""],
        }
    )
    store.prices.stock_data_dict["CCC.SZ"] = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-04", "2024-01-05", "2024-01-06"]),
            "stock_code": ["CCC.SZ"] * 3,
            "open": [30.0, 31.0, 32.0],
            "high": [30.2, 31.4, 33.2],
            "low": [29.8, 30.8, 31.8],
            "close": [30.1, 31.2, 33.0],
            "direction": ["buy", "", ""],
        }
    )

    details_df, summary_df = evaluate_topn_signal_trade_segments(
        topn_df,
        store=store,
        execution_policy=policy,
        cfg=cfg,
    )

    assert pd.to_datetime(details_df["sell_date"]).tolist() == [
        pd.Timestamp("2024-01-04"),
        pd.Timestamp("2024-01-06"),
    ]
    assert abs(float(details_df.loc[0, "trade_return"]) - (12.0 / 11.0 - 1.0)) < 1e-12
    assert abs(float(details_df.loc[1, "trade_return"]) - (33.0 / 31.0 - 1.0)) < 1e-12
    assert int(summary_df.loc[0, "TopN后交易段交易笔数"]) == 2
    assert int(summary_df.loc[0, "TopN后交易段收益率为正的交易笔数"]) == 2
    assert int(summary_df.loc[0, "TopN后交易段收益率为0的交易笔数"]) == 0


def test_evaluate_topn_signal_trade_segments_respects_shift_t1_sell(tmp_path: Path):
    cfg = _make_cfg(tmp_path)
    policy = _make_policy(sell_timing="signal_close", shift_t1_sell=True, allow_intraday=True)
    store = create_store()

    topn_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02"]),
            "stock_code": ["AAA.SZ"],
        }
    )
    store.prices.stock_data_dict["AAA.SZ"] = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
            "stock_code": ["AAA.SZ"] * 3,
            "open": [10.0, 11.0, 12.0],
            "high": [10.3, 11.6, 12.3],
            "low": [9.8, 10.8, 11.8],
            "close": [10.2, 11.5, 12.1],
            "direction": ["buy", "sell", ""],
        }
    )

    details_df, summary_df = evaluate_topn_signal_trade_segments(
        topn_df,
        store=store,
        execution_policy=policy,
        cfg=cfg,
    )

    assert pd.Timestamp(details_df.loc[0, "buy_date"]) == pd.Timestamp("2024-01-03")
    assert pd.Timestamp(details_df.loc[0, "sell_date"]) == pd.Timestamp("2024-01-04")
    assert abs(float(details_df.loc[0, "trade_return"]) - (12.1 / 11.0 - 1.0)) < 1e-12
    assert int(summary_df.loc[0, "TopN后交易段交易笔数"]) == 1


def test_evaluate_topn_signal_trade_segments_dedups_continuous_topn_signals(tmp_path: Path):
    cfg = _make_cfg(tmp_path)
    policy = _make_policy()
    store = create_store()

    topn_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
            "stock_code": ["AAA.SZ", "AAA.SZ"],
        }
    )
    store.prices.stock_data_dict["AAA.SZ"] = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]),
            "stock_code": ["AAA.SZ"] * 4,
            "open": [10.0, 11.0, 12.0, 13.0],
            "high": [10.3, 11.6, 12.3, 13.3],
            "low": [9.8, 10.8, 11.8, 12.8],
            "close": [10.2, 11.5, 12.1, 13.1],
            "direction": ["buy", "buy", "", "sell"],
        }
    )

    details_df, summary_df = evaluate_topn_signal_trade_segments(
        topn_df,
        store=store,
        execution_policy=policy,
        cfg=cfg,
    )

    assert len(details_df) == 1
    assert pd.Timestamp(details_df.loc[0, "trade_date"]) == pd.Timestamp("2024-01-02")
    assert pd.Timestamp(details_df.loc[0, "buy_date"]) == pd.Timestamp("2024-01-03")
    assert pd.Timestamp(details_df.loc[0, "sell_date"]) == pd.Timestamp("2024-01-05")
    assert int(summary_df.loc[0, "TopN后交易段交易笔数"]) == 1


def test_evaluate_topn_signal_trade_segments_supports_signal_close_entry(tmp_path: Path):
    cfg = _make_cfg(tmp_path)
    policy = _make_policy(buy_timing="signal_close", sell_timing="signal_close", allow_intraday=True)
    store = create_store()

    topn_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02"]),
            "stock_code": ["AAA.SZ"],
        }
    )
    store.prices.stock_data_dict["AAA.SZ"] = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
            "stock_code": ["AAA.SZ"] * 3,
            "open": [10.0, 11.0, 12.0],
            "high": [10.2, 11.2, 12.2],
            "low": [9.8, 10.8, 11.8],
            "close": [10.1, 11.1, 12.1],
            "direction": ["buy", "", "sell"],
        }
    )

    details_df, summary_df = evaluate_topn_signal_trade_segments(
        topn_df,
        store=store,
        execution_policy=policy,
        cfg=cfg,
    )

    assert pd.Timestamp(details_df.loc[0, "buy_date"]) == pd.Timestamp("2024-01-02")
    assert pd.Timestamp(details_df.loc[0, "sell_date"]) == pd.Timestamp("2024-01-04")
    assert abs(float(details_df.loc[0, "trade_return"]) - (12.1 / 10.1 - 1.0)) < 1e-12
    assert int(summary_df.loc[0, "TopN后交易段交易笔数"]) == 1


def test_evaluate_topn_signal_trade_segments_keeps_successes_when_some_signals_fail(tmp_path: Path):
    cfg = _make_cfg(tmp_path)
    policy = _make_policy(sell_timing="signal_close")
    store = create_store()

    topn_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-04"]),
            "stock_code": ["AAA.SZ", "BBB.SZ"],
        }
    )
    store.prices.stock_data_dict["AAA.SZ"] = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
            "stock_code": ["AAA.SZ"] * 3,
            "open": [10.0, 11.0, 12.0],
            "high": [10.3, 11.6, 12.3],
            "low": [9.8, 10.8, 11.8],
            "close": [10.2, 11.5, 12.1],
            "direction": ["buy", "sell", ""],
        }
    )
    store.prices.stock_data_dict["BBB.SZ"] = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-04"]),
            "stock_code": ["BBB.SZ"],
            "open": [20.0],
            "high": [20.2],
            "low": [19.8],
            "close": [20.1],
            "direction": ["buy"],
        }
    )

    details_df, summary_df = evaluate_topn_signal_trade_segments(
        topn_df,
        store=store,
        execution_policy=policy,
        cfg=cfg,
    )

    assert details_df["stock_code"].tolist() == ["AAA.SZ"]
    assert pd.Timestamp(details_df.loc[0, "buy_date"]) == pd.Timestamp("2024-01-03")
    assert pd.Timestamp(details_df.loc[0, "sell_date"]) == pd.Timestamp("2024-01-04")
    assert abs(float(details_df.loc[0, "trade_return"]) - (12.1 / 11.0 - 1.0)) < 1e-12
    assert int(summary_df.loc[0, "TopN后交易段交易笔数"]) == 1
    assert int(store.signals.topn_trade_segments_summary_df.loc[0, "TopN后交易段交易笔数"]) == 1


def test_evaluate_topn_signal_trade_segments_clips_exit_to_trade_days_window(tmp_path: Path):
    cfg = _make_cfg(tmp_path)
    policy = _make_policy(sell_timing="signal_close")
    store = create_store()

    topn_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02"]),
            "stock_code": ["AAA.SZ"],
        }
    )
    store.prices.stock_data_dict["AAA.SZ"] = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]),
            "stock_code": ["AAA.SZ"] * 4,
            "open": [10.0, 11.0, 12.0, 13.0],
            "high": [10.2, 11.2, 12.2, 13.2],
            "low": [9.8, 10.8, 11.8, 12.8],
            "close": [10.1, 11.2, 12.3, 13.4],
            "direction": ["buy", "", "", ""],
        }
    )

    details_df, summary_df = evaluate_topn_signal_trade_segments(
        topn_df,
        store=store,
        execution_policy=policy,
        cfg=cfg,
        trade_days=pd.to_datetime(["2024-01-02", "2024-01-03"]).tolist(),
    )

    assert len(details_df) == 1
    assert pd.Timestamp(details_df.loc[0, "buy_date"]) == pd.Timestamp("2024-01-03")
    assert pd.Timestamp(details_df.loc[0, "sell_date"]) == pd.Timestamp("2024-01-03")
    assert abs(float(details_df.loc[0, "trade_return"]) - (11.2 / 11.0 - 1.0)) < 1e-12
    assert int(summary_df.loc[0, "TopN后交易段交易笔数"]) == 1


def test_evaluate_topn_signal_trade_segments_skips_last_trade_day_next_open(tmp_path: Path):
    cfg = _make_cfg(tmp_path)
    policy = _make_policy(sell_timing="signal_close")
    store = create_store()

    topn_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-03"]),
            "stock_code": ["AAA.SZ"],
        }
    )
    store.prices.stock_data_dict["AAA.SZ"] = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-03", "2024-01-04"]),
            "stock_code": ["AAA.SZ"] * 2,
            "open": [10.0, 11.0],
            "high": [10.2, 11.2],
            "low": [9.8, 10.8],
            "close": [10.1, 11.1],
            "direction": ["buy", ""],
        }
    )

    details_df, summary_df = evaluate_topn_signal_trade_segments(
        topn_df,
        store=store,
        execution_policy=policy,
        cfg=cfg,
        trade_days=pd.to_datetime(["2024-01-02", "2024-01-03"]).tolist(),
    )

    assert details_df.empty
    assert summary_df.empty
    assert store.signals.topn_trade_segments_df.empty
    assert store.signals.topn_trade_segments_summary_df.empty
