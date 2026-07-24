from __future__ import annotations

from types import SimpleNamespace

import pandas as pd
import pytest

import backtest.engine_batch as engine_batch_module
from backtest.context import create_backtest_context
from backtest.engine_batch import run_backtest_all_stocks
from backtest.pipeline_result import BatchBacktestResult
from data.market_panel import PanelPreloadResult
from tests_support.batch_session_cache_support import (
    _make_cfg,
    _make_policy,
    _make_spec,
)


_SUMMARY_COLUMNS = ["stock_code", "代码", "买入信号数", "卖出信号数"]
_SIGNAL_COLUMNS = ["trade_date", "stock_code", "direction", "score"]
_PRICE_COLUMNS = [
    "trade_date",
    "stock_code",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "direction",
    "buy_signal",
    "sell_signal",
]


def _price_frame(stock_code: str, base: float) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "trade_date": pd.to_datetime(
                ["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]
            ),
            "stock_code": [stock_code] * 4,
            "open": [base, base + 1.0, base + 2.0, base + 3.0],
            "high": [base + 0.5, base + 1.5, base + 2.5, base + 3.5],
            "low": [base - 0.5, base + 0.5, base + 1.5, base + 2.5],
            "close": [base + 0.2, base + 1.2, base + 2.2, base + 3.2],
            "volume": [100.0, 110.0, 120.0, 130.0],
        }
    )


def _price_frames() -> dict[str, pd.DataFrame]:
    return {
        "AAA.SZ": _price_frame("AAA.SZ", 10.0),
        "BBB.SZ": _price_frame("BBB.SZ", 20.0),
    }


def _build_signals(frame: pd.DataFrame) -> pd.DataFrame:
    out = frame.copy()
    position = out.groupby("stock_code", sort=False).cumcount()
    first_buy = out["stock_code"].eq("AAA.SZ") & position.eq(0)
    second_buy = out["stock_code"].eq("BBB.SZ") & position.eq(1)
    out["score"] = out["close"] * 10.0
    out["buy_signal_raw"] = first_buy | second_buy
    out["sell_signal_raw"] = position.eq(2)
    return out


def _cfg(*, n_jobs: int) -> SimpleNamespace:
    cfg = _make_cfg()
    cfg.joblib.n_jobs = n_jobs
    cfg.run.check_trade_calendar = False
    cfg.run.apply_timing_in_trade_function = False
    cfg.run.profile_timing = False
    cfg.performance = SimpleNamespace(
        source_off_preload=False,
        state_machine_jit=False,
        net_value_jit=False,
    )
    return cfg


def _run(
    *,
    n_jobs: int,
    price_cache: object | None,
    strategy: object | None = None,
) -> BatchBacktestResult:
    cfg = _cfg(n_jobs=n_jobs)
    ctx = create_backtest_context(
        cfg=cfg,
        spec=_make_spec(),
        execution_policy=_make_policy(),
        risk_cfg=None,
        price_cache=price_cache,
        stock_code_list=("BBB.SZ", "AAA.SZ"),
        strategy=strategy,
    )
    return run_backtest_all_stocks(
        "20240102",
        "20240105",
        trade_func=_build_signals,
        execution_policy=ctx.execution_policy,
        compute_metrics_override=False,
        ctx=ctx,
    )


def _summary_frame(result: BatchBacktestResult) -> pd.DataFrame:
    return (
        pd.DataFrame(result.summaries)
        .loc[:, _SUMMARY_COLUMNS]
        .sort_values("stock_code", kind="mergesort")
        .reset_index(drop=True)
    )


def _normalized_frames(
    frames: dict[str, pd.DataFrame] | None,
    *,
    columns: list[str],
) -> dict[str, pd.DataFrame]:
    assert frames is not None
    return {
        code: frames[code]
        .loc[:, columns]
        .sort_values(["trade_date", "stock_code"], kind="mergesort")
        .reset_index(drop=True)
        for code in sorted(frames, key=str.casefold)
    }


def _assert_contract_order(result: BatchBacktestResult) -> None:
    expected_codes = ["AAA.SZ", "BBB.SZ"]
    assert [str(summary["stock_code"]) for summary in result.summaries] == expected_codes
    for frames in (result.signal_frames, result.price_frames):
        assert frames is not None
        assert list(frames) == expected_codes
        assert all(frame["trade_date"].is_monotonic_increasing for frame in frames.values())


def _assert_domain_equivalent(
    actual: BatchBacktestResult,
    expected: BatchBacktestResult,
) -> None:
    _assert_contract_order(actual)
    _assert_contract_order(expected)
    pd.testing.assert_frame_equal(
        _summary_frame(actual),
        _summary_frame(expected),
        check_dtype=False,
    )
    for columns, actual_frames, expected_frames in (
        (_SIGNAL_COLUMNS, actual.signal_frames, expected.signal_frames),
        (_PRICE_COLUMNS, actual.price_frames, expected.price_frames),
    ):
        normalized_actual = _normalized_frames(actual_frames, columns=columns)
        normalized_expected = _normalized_frames(expected_frames, columns=columns)
        assert list(normalized_actual) == list(normalized_expected) == ["AAA.SZ", "BBB.SZ"]
        for code in normalized_expected:
            pd.testing.assert_frame_equal(
                normalized_actual[code],
                normalized_expected[code],
                check_dtype=False,
                check_categorical=False,
            )
    assert actual.skipped is expected.skipped is None


@pytest.mark.parametrize("backend_outcome", ["success", "fallback"])
def test_serial_and_parallel_paths_produce_the_same_domain_result(
    monkeypatch: pytest.MonkeyPatch,
    backend_outcome: str,
) -> None:
    monkeypatch.setenv("PRICE_PANEL_SOURCE", "off")
    monkeypatch.setenv("SOURCE_OFF_PRELOAD", "0")
    monkeypatch.setenv("JOBLIB_BACKEND", "threading")
    monkeypatch.setenv("BATCH_SCHEDULE_MODE", "code")
    monkeypatch.setattr(
        "backtest.engine_one_stock_data.read_ohlcv_from_mysql",
        lambda *args, **kwargs: pytest.fail("offline equivalence test must not read MySQL"),
    )
    serial = _run(n_jobs=1, price_cache=_price_frames())

    attempted_backends: list[str] = []
    warnings: list[str] = []

    if backend_outcome == "fallback":
        class _DeniedParallel:
            def __init__(self, **kwargs: object) -> None:
                attempted_backends.append(str(kwargs["backend"]))
                raise PermissionError(13, "deterministic backend denial")

        monkeypatch.setattr("joblib.Parallel", _DeniedParallel)
    monkeypatch.setattr(
        engine_batch_module,
        "log_warn",
        lambda message, *args: warnings.append(str(message)),
    )

    parallel = _run(n_jobs=2, price_cache=_price_frames())

    if backend_outcome == "fallback":
        assert attempted_backends == ["threading"]
        assert len(warnings) == 1
        assert "已回退串行模式" in warnings[0]
    else:
        assert attempted_backends == []
        assert warnings == []
    _assert_domain_equivalent(parallel, serial)
    assert _normalized_frames(parallel.price_frames, columns=_PRICE_COLUMNS)["BBB.SZ"][
        "direction"
    ].tolist() == ["", "buy", "sell", ""]


def test_panel_and_per_stock_paths_produce_the_same_normalized_domain_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SOURCE_OFF_PRELOAD", "0")
    monkeypatch.setenv("BATCH_SCHEDULE_MODE", "code")
    monkeypatch.setattr(
        "backtest.engine_one_stock_data.read_ohlcv_from_mysql",
        lambda *args, **kwargs: pytest.fail("offline equivalence test must not read MySQL"),
    )

    monkeypatch.setenv("PRICE_PANEL_SOURCE", "off")
    per_stock = _run(n_jobs=1, price_cache=_price_frames())

    frames = _price_frames()
    panel = pd.concat([frames["AAA.SZ"], frames["BBB.SZ"]], ignore_index=True)
    strategy = SimpleNamespace(build_panel_signals=_build_signals)
    monkeypatch.setenv("PRICE_PANEL_SOURCE", "summary_table")
    monkeypatch.setenv("PRICE_PANEL_USE_PANEL_SIGNAL_HOOK", "1")
    monkeypatch.delenv("PRICE_PANEL_USE_SIGNAL_HOOK", raising=False)
    monkeypatch.setattr(
        engine_batch_module,
        "preload_panel_ohlcv_result",
        lambda *args, **kwargs: PanelPreloadResult(panel=panel.copy(), frames_by_stock={}),
    )

    panel_result = _run(n_jobs=1, price_cache=None, strategy=strategy)

    _assert_domain_equivalent(panel_result, per_stock)
    assert _normalized_frames(panel_result.signal_frames, columns=_SIGNAL_COLUMNS)["AAA.SZ"][
        "trade_date"
    ].tolist() == [pd.Timestamp("2024-01-02")]
    assert _normalized_frames(panel_result.signal_frames, columns=_SIGNAL_COLUMNS)["BBB.SZ"][
        "trade_date"
    ].tolist() == [pd.Timestamp("2024-01-03")]
