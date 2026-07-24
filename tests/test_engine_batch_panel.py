from __future__ import annotations

from types import SimpleNamespace

import pandas as pd
import pytest

from backtest.engine_batch_panel import build_panel_signal_batch_result
from core.exceptions import ConfigurationError
from core.schema import PRICE_NORMALIZED_ATTR


def _policy() -> SimpleNamespace:
    return SimpleNamespace(
        buy_timing="next_open",
        sell_timing="signal_close",
        shift_t1_sell=False,
        allow_intraday=False,
    )


def _cfg() -> SimpleNamespace:
    return SimpleNamespace(
        run=SimpleNamespace(apply_timing_in_trade_function=False),
        performance=SimpleNamespace(state_machine_jit=False, net_value_jit=False),
    )


def _price_panel() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]),
            "stock_code": ["AAA.SZ"] * 4,
            "open": [10.0, 11.0, 12.0, 13.0],
            "high": [10.5, 11.5, 12.5, 13.5],
            "low": [9.5, 10.5, 11.5, 12.5],
            "close": [10.0, 12.0, 11.0, 13.0],
            "volume": [100.0, 110.0, 120.0, 130.0],
            "score": [1.0, 2.0, 3.0, 4.0],
        }
    )


def test_panel_lazy_price_split_compacts_to_first_buy_previous_bar() -> None:
    price_panel = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(
                ["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05", "2024-01-08"]
            ),
            "stock_code": ["AAA.SZ"] * 5,
            "open": [10.0, 11.0, 12.0, 13.0, 14.0],
            "high": [10.5, 11.5, 12.5, 13.5, 14.5],
            "low": [9.5, 10.5, 11.5, 12.5, 13.5],
            "close": [10.0, 12.0, 11.0, 13.0, 14.0],
            "volume": [100.0, 110.0, 120.0, 130.0, 140.0],
            "score": [1.0, 2.0, 3.0, 4.0, 5.0],
        }
    )
    signal_panel = price_panel.copy()
    signal_panel["buy_signal_raw"] = [False, False, True, False, False]
    signal_panel["sell_signal_raw"] = [False, False, False, True, False]
    signal_panel["direction"] = ["", "", "buy", "sell", ""]
    spec = SimpleNamespace(use_index_timing=False, sort_spec=[("score", False)])

    result = build_panel_signal_batch_result(
        signal_panel,
        price_frames_by_stock={},
        price_panel=price_panel,
        stock_code_list=["AAA.SZ"],
        stock_industry_map=None,
        compute_metrics=False,
        execution_policy=_policy(),
        resolved_window=None,
        spec=spec,
        cfg=_cfg(),
    )

    assert result.price_frames is not None
    assert result.price_frames["AAA.SZ"]["trade_date"].tolist() == [
        pd.Timestamp("2024-01-03"),
        pd.Timestamp("2024-01-04"),
        pd.Timestamp("2024-01-05"),
        pd.Timestamp("2024-01-08"),
    ]


def test_panel_raw_signals_apply_time_ok_before_state_machine() -> None:
    signal_panel = _price_panel()
    signal_panel["buy_signal_raw"] = [True, True, False, False]
    signal_panel["sell_signal_raw"] = [False, False, True, False]
    signal_panel["time_ok"] = [False, True, True, True]
    signal_panel["direction"] = ["buy", "buy", "sell", ""]
    spec = SimpleNamespace(use_index_timing=True, sort_spec=[("score", False)])

    result = build_panel_signal_batch_result(
        signal_panel,
        price_frames_by_stock={"AAA.SZ": _price_panel()},
        stock_code_list=["AAA.SZ"],
        stock_industry_map=None,
        compute_metrics=False,
        execution_policy=_policy(),
        resolved_window=None,
        spec=spec,
        cfg=_cfg(),
    )

    assert result.signal_frames is not None
    assert result.price_frames is not None
    assert result.signal_frames["AAA.SZ"]["trade_date"].tolist() == [pd.Timestamp("2024-01-03")]
    assert result.price_frames["AAA.SZ"]["direction"].tolist() == ["", "buy", "sell", ""]


def test_panel_raw_signals_keep_consecutive_buy_candidates_before_topn() -> None:
    signal_panel = _price_panel()
    signal_panel["buy_signal_raw"] = [True, True, False, False]
    signal_panel["sell_signal_raw"] = [False, False, False, True]
    signal_panel["direction"] = ["buy", "buy", "", "sell"]
    spec = SimpleNamespace(use_index_timing=False, sort_spec=[("score", False)])

    result = build_panel_signal_batch_result(
        signal_panel,
        price_frames_by_stock={"AAA.SZ": _price_panel()},
        stock_code_list=["AAA.SZ"],
        stock_industry_map=None,
        compute_metrics=False,
        execution_policy=_policy(),
        resolved_window=None,
        spec=spec,
        cfg=_cfg(),
    )

    assert result.signal_frames is not None
    assert result.price_frames is not None
    assert result.signal_frames["AAA.SZ"]["trade_date"].tolist() == [
        pd.Timestamp("2024-01-02"),
        pd.Timestamp("2024-01-03"),
    ]
    assert result.price_frames["AAA.SZ"]["direction"].tolist() == ["buy", "buy", "", "sell"]
    assert result.price_frames["AAA.SZ"].attrs[PRICE_NORMALIZED_ATTR] is True


def test_panel_raw_signals_do_not_require_strategy_authored_direction() -> None:
    signal_panel = _price_panel()
    signal_panel["buy_signal_raw"] = [True, False, False, False]
    signal_panel["sell_signal_raw"] = [False, False, True, False]
    spec = SimpleNamespace(use_index_timing=False, sort_spec=[("score", False)])

    result = build_panel_signal_batch_result(
        signal_panel,
        price_frames_by_stock={"AAA.SZ": _price_panel()},
        stock_code_list=["AAA.SZ"],
        stock_industry_map=None,
        compute_metrics=False,
        execution_policy=_policy(),
        resolved_window=None,
        spec=spec,
        cfg=_cfg(),
    )

    assert result.signal_frames is not None
    assert result.signal_frames["AAA.SZ"]["direction"].tolist() == ["buy"]
    assert result.price_frames is not None
    assert result.price_frames["AAA.SZ"]["direction"].tolist() == ["buy", "", "sell", ""]


@pytest.mark.parametrize(
    "signal_columns, message",
    [
        ({}, "must return direction"),
        ({"buy_signal_raw": False}, "raw signal contract incomplete"),
    ],
)
def test_panel_signal_engine_rejects_missing_or_incomplete_signal_contract(
    signal_columns: dict[str, bool],
    message: str,
) -> None:
    signal_panel = _price_panel().assign(**signal_columns)

    with pytest.raises(ConfigurationError, match=message):
        build_panel_signal_batch_result(
            signal_panel,
            price_frames_by_stock={"AAA.SZ": _price_panel()},
            stock_code_list=["AAA.SZ"],
            stock_industry_map=None,
            execution_policy=_policy(),
            resolved_window=None,
            spec=SimpleNamespace(use_index_timing=False, sort_spec=[("score", False)]),
            cfg=_cfg(),
        )


def test_panel_raw_signals_keep_buy_candidate_and_sell_event_on_same_row() -> None:
    signal_panel = _price_panel()
    signal_panel["buy_signal_raw"] = [True, True, False, False]
    signal_panel["sell_signal_raw"] = [False, True, False, False]
    signal_panel["direction"] = ["buy", "sell", "", ""]
    spec = SimpleNamespace(use_index_timing=False, sort_spec=[("score", False)])

    result = build_panel_signal_batch_result(
        signal_panel,
        price_frames_by_stock={"AAA.SZ": _price_panel()},
        stock_code_list=["AAA.SZ"],
        stock_industry_map=None,
        compute_metrics=False,
        execution_policy=_policy(),
        resolved_window=None,
        spec=spec,
        cfg=_cfg(),
    )

    assert result.signal_frames is not None
    assert result.price_frames is not None
    assert result.signal_frames["AAA.SZ"]["trade_date"].tolist() == [
        pd.Timestamp("2024-01-02"),
        pd.Timestamp("2024-01-03"),
    ]
    assert result.signal_frames["AAA.SZ"]["direction"].tolist() == ["buy", "buy"]
    assert result.price_frames["AAA.SZ"]["sell_signal"].tolist() == [False, True, False, False]
    assert result.price_frames["AAA.SZ"]["direction"].tolist() == ["buy", "sell", "", ""]


def test_panel_price_direction_overlay_ignores_events_missing_from_price_frame() -> None:
    signal_panel = _price_panel()
    extra = pd.DataFrame(
        {
            "trade_date": [pd.Timestamp("2024-01-08")],
            "stock_code": ["AAA.SZ"],
            "open": [14.0],
            "high": [14.5],
            "low": [13.5],
            "close": [14.0],
            "volume": [140.0],
            "score": [5.0],
            "buy_signal_raw": [False],
            "sell_signal_raw": [True],
            "direction": ["sell"],
        }
    )
    signal_panel["buy_signal_raw"] = [True, False, False, False]
    signal_panel["sell_signal_raw"] = [False, False, True, False]
    signal_panel["direction"] = ["buy", "", "sell", ""]
    signal_panel = pd.concat([signal_panel, extra], ignore_index=True)
    spec = SimpleNamespace(use_index_timing=False, sort_spec=[("score", False)])

    result = build_panel_signal_batch_result(
        signal_panel,
        price_frames_by_stock={"AAA.SZ": _price_panel()},
        stock_code_list=["AAA.SZ"],
        stock_industry_map=None,
        compute_metrics=False,
        execution_policy=_policy(),
        resolved_window=None,
        spec=spec,
        cfg=_cfg(),
    )

    assert result.price_frames is not None
    assert result.price_frames["AAA.SZ"]["direction"].tolist() == ["buy", "", "sell", ""]


def test_panel_signal_path_computes_metrics_when_requested() -> None:
    signal_panel = _price_panel()
    signal_panel["direction"] = ["buy", "", "sell", ""]
    spec = SimpleNamespace(use_index_timing=False, sort_spec=[("score", False)])

    result = build_panel_signal_batch_result(
        signal_panel,
        price_frames_by_stock={"AAA.SZ": _price_panel()},
        stock_code_list=["AAA.SZ"],
        stock_industry_map=None,
        compute_metrics=True,
        execution_policy=_policy(),
        resolved_window=None,
        spec=spec,
        cfg=_cfg(),
    )

    assert result.summaries
    summary = result.summaries[0]
    assert summary["stock_code"] == "AAA.SZ"
    assert summary["买入信号数"] == 1
    assert "累计收益率" in summary
    assert "交易笔数" in summary


def test_panel_metric_path_resets_default_trade_runtime_for_compatibility(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    signal_panel = _price_panel()
    signal_panel["direction"] = ["buy", "", "sell", ""]
    reset_calls: list[str] = []
    monkeypatch.setattr(
        "backtest.trade_state_machine.reset_t1_stats",
        lambda: reset_calls.append("called"),
    )

    build_panel_signal_batch_result(
        signal_panel,
        price_frames_by_stock={"AAA.SZ": _price_panel()},
        stock_code_list=["AAA.SZ"],
        stock_industry_map=None,
        compute_metrics=True,
        execution_policy=_policy(),
        resolved_window=None,
        spec=SimpleNamespace(use_index_timing=False, sort_spec=[("score", False)]),
        cfg=_cfg(),
    )

    assert reset_calls == ["called"]
