from __future__ import annotations

from types import SimpleNamespace

import pandas as pd
import pytest

import backtest.engine_batch as engine_batch_module
from backtest.context import create_backtest_context
from backtest.engine_batch import run_backtest_all_stocks
from data.market_panel import PanelPreloadResult
from tests_support.batch_session_cache_support import (
    _make_cfg,
    _make_market_rank_spec,
    _make_policy,
    _make_spec,
)


def _price_frame(stock_code: str, close: float) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
            "stock_code": [stock_code, stock_code],
            "open": [close, close + 1.0],
            "high": [close + 0.5, close + 1.5],
            "low": [close - 0.5, close + 0.5],
            "close": [close, close + 1.0],
            "volume": [100.0, 120.0],
        }
    )


def _context(
    *,
    cfg,
    stock_codes: tuple[str, ...],
    price_cache: object | None,
    spec=None,
    strategy=None,
):
    return create_backtest_context(
        cfg=cfg,
        spec=spec or _make_spec(),
        execution_policy=_make_policy(),
        risk_cfg=None,
        price_cache=price_cache,
        stock_code_list=stock_codes,
        strategy=strategy or SimpleNamespace(),
    )


def _run(ctx):
    return run_backtest_all_stocks(
        "20240102",
        "20240103",
        trade_func=lambda frame: frame,
        execution_policy=ctx.execution_policy,
        compute_metrics_override=False,
        ctx=ctx,
    )


def test_parallel_backend_failure_falls_back_without_changing_result_contract(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    price_cache = {
        "BBB.SZ": _price_frame("BBB.SZ", 20.0),
        "AAA.SZ": _price_frame("AAA.SZ", 10.0),
    }

    def _fake_backtest_one_stock(stock_code, *args, **kwargs):
        del args, kwargs
        return {
            "summary": {"stock_code": stock_code, "score": 2 if stock_code == "BBB.SZ" else 1},
            "stock_code": stock_code,
        }

    monkeypatch.setattr(
        "backtest.engine_batch_worker.backtest_one_stock",
        _fake_backtest_one_stock,
    )

    serial_cfg = _make_cfg()
    serial = _run(
        _context(
            cfg=serial_cfg,
            stock_codes=("BBB.SZ", "AAA.SZ"),
            price_cache=price_cache,
        )
    )

    attempted_backends: list[str] = []
    warnings: list[str] = []

    class _DeniedParallel:
        def __init__(self, **kwargs) -> None:
            attempted_backends.append(str(kwargs["backend"]))
            raise PermissionError(13, "backend denied")

    parallel_cfg = _make_cfg()
    parallel_cfg.joblib.n_jobs = 2
    monkeypatch.setattr("joblib.Parallel", _DeniedParallel)
    monkeypatch.setattr(engine_batch_module, "log_warn", lambda message, *args: warnings.append(str(message)))

    fallback = _run(
        _context(
            cfg=parallel_cfg,
            stock_codes=("BBB.SZ", "AAA.SZ"),
            price_cache=price_cache,
        )
    )

    assert attempted_backends == ["threading"]
    assert fallback.summaries == serial.summaries == [
        {"stock_code": "AAA.SZ", "score": 1},
        {"stock_code": "BBB.SZ", "score": 2},
    ]
    assert fallback.summary_df is not None
    assert fallback.summary_df.columns.tolist() == ["stock_code", "score"]
    assert fallback.signal_frames is None
    assert fallback.price_frames is None
    assert fallback.skipped is None
    assert warnings == [
        "Joblib threading 初始化失败 (PermissionError)，已回退串行模式: "
        "[Errno 13] backend denied"
    ]


def test_panel_signal_fast_path_freezes_batch_result_schema_and_sorting(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg = _make_cfg()
    panel = pd.concat(
        [
            _price_frame("AAA.SZ", 10.0).assign(score=[1.0, 2.0]),
            _price_frame("BBB.SZ", 20.0).assign(score=[3.0, 4.0]),
        ],
        ignore_index=True,
    )

    def _build_panel_signals(frame: pd.DataFrame) -> pd.DataFrame:
        out = frame.copy()
        out["direction"] = ""
        out.loc[
            (out["stock_code"] == "BBB.SZ")
            & (out["trade_date"] == pd.Timestamp("2024-01-02")),
            "direction",
        ] = "buy"
        out.loc[
            (out["stock_code"] == "BBB.SZ")
            & (out["trade_date"] == pd.Timestamp("2024-01-03")),
            "direction",
        ] = "sell"
        return out

    ctx = _context(
        cfg=cfg,
        stock_codes=("AAA.SZ", "BBB.SZ"),
        price_cache=None,
        strategy=SimpleNamespace(build_panel_signals=_build_panel_signals),
    )
    monkeypatch.setenv("PRICE_PANEL_SOURCE", "summary_table")
    monkeypatch.setenv("PRICE_PANEL_USE_SIGNAL_HOOK", "1")
    monkeypatch.setattr(
        engine_batch_module,
        "preload_panel_ohlcv_result",
        lambda *args, **kwargs: PanelPreloadResult(panel=panel, frames_by_stock={}),
    )
    monkeypatch.setattr(
        "backtest.engine_batch_worker.backtest_one_stock",
        lambda *args, **kwargs: pytest.fail("panel fast path must skip per-stock execution"),
    )

    result = _run(ctx)

    assert [row["stock_code"] for row in result.summaries] == ["BBB.SZ"]
    assert result.summary_df is not None
    assert result.summary_df["stock_code"].tolist() == ["BBB.SZ"]
    assert list(result.signal_frames or {}) == ["BBB.SZ"]
    assert list(result.price_frames or {}) == ["BBB.SZ"]
    assert result.signal_frames["BBB.SZ"]["trade_date"].tolist() == [pd.Timestamp("2024-01-02")]
    assert result.signal_frames["BBB.SZ"]["direction"].tolist() == ["buy"]
    assert result.price_frames["BBB.SZ"]["trade_date"].tolist() == [
        pd.Timestamp("2024-01-02"),
        pd.Timestamp("2024-01-03"),
    ]
    assert result.price_frames["BBB.SZ"]["direction"].tolist() == ["buy", "sell"]
    assert result.skipped is None


def test_panel_rank_injection_filters_missing_codes_and_freezes_warning_contract(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg = _make_cfg()
    panel = pd.concat(
        [
            _price_frame("AAA.SZ", 10.0).iloc[[0]].assign(score=[10.0]),
            _price_frame("BBB.SZ", 20.0).iloc[[0]].assign(score=[20.0]),
        ],
        ignore_index=True,
    )
    frames = {
        code: group.reset_index(drop=True)
        for code, group in panel.groupby("stock_code", sort=False)
    }
    ctx = _context(
        cfg=cfg,
        stock_codes=("AAA.SZ", "MISSING.SZ", "BBB.SZ"),
        price_cache=None,
        spec=_make_market_rank_spec(),
        strategy=SimpleNamespace(
            build_market_features=lambda frame: pytest.fail(
                "panel feature source must avoid per-stock market feature builds"
            )
        ),
    )
    seen_worker_inputs: list[tuple[str, object, int]] = []
    warnings: list[str] = []

    def _fake_backtest_one_stock(stock_code, *args, **kwargs):
        del args
        frame = kwargs["price_cache"].slice_df(stock_code, "20240102", "20240102")
        rank = int(frame["market_rank"].iloc[0])
        seen_worker_inputs.append((stock_code, kwargs.get("market_rank_store"), rank))
        return {
            "summary": {"stock_code": stock_code, "market_rank": rank},
            "stock_code": stock_code,
        }

    monkeypatch.setenv("PRICE_PANEL_SOURCE", "summary_table")
    monkeypatch.setenv("PRICE_PANEL_INJECT_MARKET_RANK", "1")
    monkeypatch.setattr(
        engine_batch_module,
        "preload_panel_ohlcv_result",
        lambda *args, **kwargs: PanelPreloadResult(panel=panel, frames_by_stock=frames),
    )
    monkeypatch.setattr(engine_batch_module, "log_warn", lambda message, *args: warnings.append(str(message)))
    monkeypatch.setattr(
        "backtest.engine_batch_worker.backtest_one_stock",
        _fake_backtest_one_stock,
    )

    result = _run(ctx)

    assert seen_worker_inputs == [("AAA.SZ", None, 2), ("BBB.SZ", None, 1)]
    assert result.summaries == [
        {"stock_code": "AAA.SZ", "market_rank": 2},
        {"stock_code": "BBB.SZ", "market_rank": 1},
    ]
    assert result.summary_df is not None
    assert result.summary_df.columns.tolist() == ["stock_code", "market_rank"]
    assert result.skipped is None
    assert warnings == [
        "panel price_cache 未覆盖全部股票，已从批量计划中过滤缺行情股票: "
        "missing=1 sample=MISSING.SZ"
    ]
