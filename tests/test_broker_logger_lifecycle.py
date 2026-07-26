from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from backtest.broker import runner
from backtest.broker.result import BrokerPortfolioResult
import core.logging as core_logging


def _run_kwargs(tmp_path: Path) -> dict[str, object]:
    return {
        "signal_df": pd.DataFrame(
            {
                "trade_date": [pd.Timestamp("2024-01-02")],
                "stock_code": ["000001.SZ"],
            }
        ),
        "trade_days": [pd.Timestamp("2024-01-02")],
        "run_id": "broker-lifecycle",
        "log_dir": tmp_path,
        "cfg": object(),
        "spec": object(),
        "execution_policy": object(),
    }


def _empty_result() -> BrokerPortfolioResult:
    return BrokerPortfolioResult(
        merged_df=pd.DataFrame(),
        orders_df=pd.DataFrame(),
        fills_df=pd.DataFrame(),
        risk_fills_df=pd.DataFrame(),
        daily_position_snapshots=(),
    )


def _track_owned_logger(monkeypatch: pytest.MonkeyPatch) -> tuple[object, list[object]]:
    owned_logger = object()
    close_calls: list[object] = []
    monkeypatch.setattr(runner, "get_run_logger", lambda run_id, log_dir: owned_logger)
    monkeypatch.setattr(core_logging, "close_run_logger", close_calls.append)
    return owned_logger, close_calls


def test_run_broker_portfolio_preserves_success_when_owned_logger_close_fails(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    owned_logger, close_calls = _track_owned_logger(monkeypatch)

    def fail_close(value: object) -> None:
        close_calls.append(value)
        raise RuntimeError("close failed")

    monkeypatch.setattr(core_logging, "close_run_logger", fail_close)
    prepared = SimpleNamespace(daily_position_snapshots=[])
    frames = (pd.DataFrame(), pd.DataFrame(), pd.DataFrame())
    monkeypatch.setattr(runner, "_prepare_broker_execution", lambda *args, **kwargs: prepared)
    monkeypatch.setattr(runner, "_run_broker_days", lambda value: None)
    monkeypatch.setattr(runner, "_build_broker_frames", lambda value: frames)
    monkeypatch.setattr(
        runner,
        "_apply_risk_overlay",
        lambda value, df_out, fills_df: (df_out, fills_df, pd.DataFrame(), ()),
    )

    result = runner.run_broker_portfolio(**_run_kwargs(tmp_path))

    assert isinstance(result, BrokerPortfolioResult)
    assert close_calls == [owned_logger]


def test_run_broker_portfolio_closes_owned_logger_after_early_result(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    owned_logger, close_calls = _track_owned_logger(monkeypatch)
    expected = _empty_result()
    monkeypatch.setattr(runner, "_prepare_broker_execution", lambda *args, **kwargs: expected)

    result = runner.run_broker_portfolio(**_run_kwargs(tmp_path))

    assert result is expected
    assert close_calls == [owned_logger]


def test_run_broker_portfolio_preserves_original_error_when_owned_logger_close_fails(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    owned_logger, close_calls = _track_owned_logger(monkeypatch)

    def fail_prepare(*args, **kwargs):
        raise RuntimeError("prepare failed")

    def fail_close(value: object) -> None:
        close_calls.append(value)
        raise RuntimeError("close failed")

    monkeypatch.setattr(runner, "_prepare_broker_execution", fail_prepare)
    monkeypatch.setattr(core_logging, "close_run_logger", fail_close)

    with pytest.raises(RuntimeError, match="prepare failed"):
        runner.run_broker_portfolio(**_run_kwargs(tmp_path))

    assert close_calls == [owned_logger]


def test_run_broker_portfolio_does_not_close_external_logger(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    external_logger = object()
    expected = _empty_result()
    monkeypatch.setattr(
        runner,
        "get_run_logger",
        lambda *args, **kwargs: pytest.fail("external logger must be reused"),
    )
    monkeypatch.setattr(
        core_logging,
        "close_run_logger",
        lambda value: pytest.fail("external logger must not be closed"),
    )
    monkeypatch.setattr(runner, "_prepare_broker_execution", lambda *args, **kwargs: expected)
    kwargs = _run_kwargs(tmp_path)
    kwargs["logger"] = external_logger

    result = runner.run_broker_portfolio(**kwargs)

    assert result is expected
