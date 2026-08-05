from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
import pytest

import backtest.engine_batch as engine_batch
import backtest.engine_batch_panel as engine_batch_panel
from backtest.engine_batch_panel import build_panel_signal_batch_result
from backtest.signal import inputs as signal_inputs
from core import dataframe_schema
from backtest.orchestration.signal_pipeline import (
    SignalDecisionPipeline,
    validate_panel_signal_context,
)
from backtest.orchestration.timing import StageTimer
from core.exceptions import ConfigurationError, DataValidationError
from core.schema import PRICE_NORMALIZED_ATTR, SIGNAL_NORMALIZED_ATTR
from data.market_panel import PanelPreloadResult
from strategies.api import AdvancedStrategySpec


def _policy() -> SimpleNamespace:
    return SimpleNamespace(
        buy_timing="next_open",
        sell_timing="signal_close",
        shift_t1_sell=False,
        allow_intraday=False,
    )


def _cfg() -> SimpleNamespace:
    return SimpleNamespace(
        run=SimpleNamespace(),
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


def test_panel_signal_frames_validate_before_propagating_normalized_marker(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    signal_panel = _price_panel()
    signal_panel["direction"] = ["buy", "", "sell", ""]
    signal_panel.attrs[SIGNAL_NORMALIZED_ATTR] = True
    normalize_calls: list[bool] = []
    validation_calls: list[str] = []
    canonical_normalize = dataframe_schema.normalize_signal_frame

    def _normalize(frame: pd.DataFrame) -> pd.DataFrame:
        normalize_calls.append(bool(frame.attrs.get(SIGNAL_NORMALIZED_ATTR, False)))
        return canonical_normalize(frame)

    monkeypatch.setattr(engine_batch_panel, "normalize_signal_frame", _normalize)
    monkeypatch.setattr(
        dataframe_schema,
        "_maybe_validate_signal_frame",
        lambda _frame, *, source: validation_calls.append(source),
    )

    result = engine_batch_panel.build_panel_signal_batch_result(
        signal_panel,
        price_frames_by_stock={"AAA.SZ": _price_panel()},
        stock_code_list=["AAA.SZ"],
        stock_industry_map=None,
        compute_metrics=False,
        execution_policy=_policy(),
        resolved_window=None,
        spec=SimpleNamespace(use_index_timing=False, sort_spec=[("score", False)]),
        cfg=_cfg(),
    )

    assert normalize_calls == [False]
    assert validation_calls == ["normalize_signal_frame"]
    assert result.signal_frames is not None
    signal_frame = result.signal_frames["AAA.SZ"]
    assert signal_frame.attrs[SIGNAL_NORMALIZED_ATTR] is True

    monkeypatch.setattr(
        signal_inputs,
        "normalize_signal_frame",
        lambda _frame: pytest.fail("normalized producer frame was revalidated"),
    )
    combined, report = signal_inputs.read_and_concat_signal_dict(
        result.signal_frames,
        build_report=False,
    )
    assert combined["stock_code"].tolist() == ["AAA.SZ"]
    assert report.empty


def test_panel_signal_frames_do_not_propagate_marker_when_validation_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    signal_panel = _price_panel()
    signal_panel["direction"] = ["buy", "", "sell", ""]
    signal_panel.attrs[SIGNAL_NORMALIZED_ATTR] = True

    def _reject_validation(_frame: pd.DataFrame, *, source: str) -> None:
        raise DataValidationError(f"forced validation failure: {source}")

    monkeypatch.setattr(
        dataframe_schema,
        "_maybe_validate_signal_frame",
        _reject_validation,
    )

    with pytest.raises(DataValidationError, match="forced validation failure"):
        engine_batch_panel.build_panel_signal_batch_result(
            signal_panel,
            price_frames_by_stock={"AAA.SZ": _price_panel()},
            stock_code_list=["AAA.SZ"],
            stock_industry_map=None,
            compute_metrics=False,
            execution_policy=_policy(),
            resolved_window=None,
            spec=SimpleNamespace(use_index_timing=False, sort_spec=[("score", False)]),
            cfg=_cfg(),
        )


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


def test_panel_metric_path_resets_default_trade_runtime(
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


def _batch_cfg() -> SimpleNamespace:
    return SimpleNamespace(
        panel=SimpleNamespace(
            source="summary_table",
            table="stock_daily_all",
            path="",
            batch_codes=100,
        ),
        backtest=SimpleNamespace(
            offset_days=0,
            benchmark_code="399006.SZ",
            benchmark_name="创业板指",
        ),
        run=SimpleNamespace(profile_timing=False, compute_metrics=False),
        portfolio=SimpleNamespace(
            enable_group_diversify=False,
            diversify_group_by="none",
        ),
    )


def _batch_spec() -> SimpleNamespace:
    return SimpleNamespace(
        price_columns=(),
        use_market_features=False,
        use_index_timing=False,
        sort_spec=(("score", False),),
    )


def test_batch_execution_runs_only_panel_strategy_stages(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg = _batch_cfg()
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
    ctx = SimpleNamespace(
        cfg=cfg,
        spec=_batch_spec(),
        execution_policy=_policy(),
        stock_code_list=("AAA.SZ",),
        strategy=strategy,
        strategy_descriptor=descriptor,
        price_cache=None,
        strategy_data_inputs=None,
        trade_calendar_cache=None,
        trade_state_runtime=None,
    )

    def _fake_preload(stock_codes, **kwargs):
        assert list(stock_codes) == ["AAA.SZ"]
        assert kwargs["split_frames"] is False
        return PanelPreloadResult(panel=raw_panel, frames_by_stock={})

    with patch("backtest.engine_batch.preload_panel_ohlcv_result", side_effect=_fake_preload):
        result = engine_batch.run_backtest_all_stocks(
            "20240102",
            "20240105",
            execution_policy=ctx.execution_policy,
            compute_metrics_override=False,
            ctx=ctx,
        )

    assert phases == ["features", "signals"]
    assert sorted(result.signal_frames or {}, key=str.casefold) == ["AAA.SZ"]
    assert result.signal_frames["AAA.SZ"]["direction"].tolist() == ["buy"]


@pytest.mark.parametrize(
    ("strategy", "descriptor", "price_cache", "message"),
    [
        (
            SimpleNamespace(build_panel_features=lambda panel: panel, build_panel_signals=lambda panel: panel),
            None,
            None,
            "strategy and descriptor",
        ),
        (
            SimpleNamespace(build_panel_signals=lambda panel: panel),
            "descriptor",
            None,
            "build_panel_features",
        ),
        (
            SimpleNamespace(build_panel_features=lambda panel: panel),
            "descriptor",
            None,
            "build_panel_signals",
        ),
        (
            SimpleNamespace(build_panel_features=lambda panel: panel, build_panel_signals=lambda panel: panel),
            "descriptor",
            {"AAA.SZ": _price_panel()},
            "per-stock price_cache is not supported",
        ),
    ],
)
def test_panel_batch_context_rejects_incomplete_or_per_stock_inputs(
    strategy: object,
    descriptor: object | None,
    price_cache: object | None,
    message: str,
) -> None:
    descriptor_obj = None if descriptor is None else _panel_only_descriptor(strategy)
    ctx = SimpleNamespace(
        strategy=strategy,
        strategy_descriptor=descriptor_obj,
        price_cache=price_cache,
    )

    with pytest.raises(ConfigurationError, match=message):
        engine_batch._validate_panel_context(ctx)


def test_signal_decision_pipeline_requires_complete_panel_context() -> None:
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
        timer=StageTimer(enabled=False),
    )
    assert pipeline.ctx is ctx

    incomplete = SimpleNamespace(
        strategy=SimpleNamespace(build_panel_features=lambda panel: panel),
        strategy_descriptor=None,
        logger=None,
    )
    with pytest.raises(DataValidationError, match="loaded strategy descriptor"):
        validate_panel_signal_context(incomplete)
