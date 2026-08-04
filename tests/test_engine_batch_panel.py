from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
import pytest

import backtest.engine_batch as engine_batch
from backtest.context import create_backtest_context
from backtest.engine_batch_panel import build_panel_signal_batch_result
from backtest.orchestration.signal_pipeline import SignalDecisionPipeline
from backtest.orchestration.timing import StageTimer
from core.exceptions import ConfigurationError, DataValidationError
from core.schema import PRICE_NORMALIZED_ATTR
from data.market_panel import PanelPreloadResult
from strategies.api import AdvancedStrategySpec
from tests_support.batch_session_cache_support import _make_cfg, _make_policy, _make_spec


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


def _panel_only_descriptor(strategy: object) -> SimpleNamespace:
    return SimpleNamespace(
        strategy=strategy,
        advanced=AdvancedStrategySpec(),
        requirements=SimpleNamespace(requires_full_panel=False),
    )


def test_trade_func_none_forces_panel_signal_path_before_worker_plan(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg = _make_cfg()
    cfg.panel = SimpleNamespace(
        source="summary_table",
        table="stock_daily_all",
        path="",
        batch_codes=100,
        use_signal_hook=False,
    )
    raw_panel = _price_panel()
    phases: list[str] = []

    def _build_panel_features(panel: pd.DataFrame) -> pd.DataFrame:
        phases.append("features")
        return panel.copy()

    def _build_panel_signals(panel: pd.DataFrame) -> pd.DataFrame:
        phases.append("signals")
        out = panel.copy()
        out["buy_signal_raw"] = [True, False, False, False]
        out["sell_signal_raw"] = [False, False, True, False]
        out["direction"] = ["buy", "", "sell", ""]
        return out

    strategy = SimpleNamespace(
        build_panel_features=_build_panel_features,
        build_panel_signals=_build_panel_signals,
    )
    descriptor = _panel_only_descriptor(strategy)
    ctx = create_backtest_context(
        cfg=cfg,
        spec=_make_spec(),
        execution_policy=_make_policy(),
        stock_code_list=("AAA.SZ",),
        strategy=strategy,
        strategy_descriptor=descriptor,
    )

    def _fake_preload(stock_codes, **kwargs):
        assert list(stock_codes) == ["AAA.SZ"]
        assert kwargs["split_frames"] is False
        return PanelPreloadResult(panel=raw_panel, frames_by_stock={})

    monkeypatch.setattr(
        engine_batch,
        "_build_batch_plan",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("panel-only path must return before worker planning")
        ),
    )
    with patch("backtest.engine_batch.preload_panel_ohlcv_result", side_effect=_fake_preload):
        result = engine_batch.run_backtest_all_stocks(
            "20240102",
            "20240105",
            trade_func=None,
            execution_policy=ctx.execution_policy,
            compute_metrics_override=False,
            ctx=ctx,
        )

    assert phases == ["features", "signals"]
    assert sorted(result.signal_frames or {}, key=str.casefold) == ["AAA.SZ"]
    assert result.signal_frames["AAA.SZ"]["direction"].tolist() == ["buy"]


@pytest.mark.parametrize(
    ("strategy", "descriptor", "source", "price_cache", "message"),
    [
        (
            SimpleNamespace(build_panel_features=lambda panel: panel, build_panel_signals=lambda panel: panel),
            None,
            "summary_table",
            None,
            "loaded strategy descriptor",
        ),
        (
            SimpleNamespace(build_panel_signals=lambda panel: panel),
            "descriptor",
            "summary_table",
            None,
            "build_panel_features",
        ),
        (
            SimpleNamespace(build_panel_features=lambda panel: panel),
            "descriptor",
            "summary_table",
            None,
            "build_panel_signals",
        ),
        (
            SimpleNamespace(build_panel_features=lambda panel: panel, build_panel_signals=lambda panel: panel),
            "descriptor",
            "off",
            None,
            "configured panel source",
        ),
        (
            SimpleNamespace(build_panel_features=lambda panel: panel, build_panel_signals=lambda panel: panel),
            "descriptor",
            "summary_table",
            {"AAA.SZ": _price_panel()},
            "not a per-stock price cache",
        ),
    ],
)
def test_panel_only_batch_prerequisites_fail_closed(
    strategy: object,
    descriptor: object | None,
    source: str,
    price_cache: object | None,
    message: str,
) -> None:
    descriptor_obj = None if descriptor is None else _panel_only_descriptor(strategy)
    state = SimpleNamespace(
        trade_func=None,
        cfg=SimpleNamespace(panel=SimpleNamespace(source=source)),
        serial_strategy=strategy,
        strategy_descriptor=descriptor_obj,
        price_cache=price_cache,
    )

    with pytest.raises(ConfigurationError, match=message):
        engine_batch._prepare_panel_price_source(state)


def test_signal_decision_pipeline_requires_complete_panel_only_context() -> None:
    strategy = SimpleNamespace(
        build_panel_features=lambda panel: panel,
        build_panel_signals=lambda panel: panel,
    )
    ctx = SimpleNamespace(
        strategy=strategy,
        strategy_descriptor=_panel_only_descriptor(strategy),
        logger=None,
    )

    pipeline = SignalDecisionPipeline(
        ctx=ctx,
        start_time="20240102",
        end_time="20240105",
        trade_func=None,
        timer=StageTimer(enabled=False),
    )
    assert pipeline.trade_func is None

    incomplete = SimpleNamespace(
        strategy=SimpleNamespace(build_panel_features=lambda panel: panel),
        strategy_descriptor=None,
        logger=None,
    )
    with pytest.raises(DataValidationError, match="loaded strategy descriptor"):
        SignalDecisionPipeline(
            ctx=incomplete,
            start_time="20240102",
            end_time="20240105",
            trade_func=None,
            timer=StageTimer(enabled=False),
        )
