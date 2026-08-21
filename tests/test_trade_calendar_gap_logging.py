from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.engine_one_stock_data import _check_trade_calendar, _resolve_trade_calendar_warn_ratio
from core.constants import DEFAULT_TRADE_CALENDAR_MISSING_WARN_RATIO
from core.exceptions import DataSourceError


pytestmark = pytest.mark.unit


def _make_cfg(*, warn_ratio, quiet: bool = False):
    return SimpleNamespace(
        run=SimpleNamespace(
            check_trade_calendar=True,
            quiet=quiet,
            trade_calendar_missing_warn_ratio=warn_ratio,
        ),
        tushare=SimpleNamespace(exchange=""),
    )


@pytest.mark.parametrize("warn_ratio", [None, 0, ""])
def test_resolve_trade_calendar_warn_ratio_uses_default_for_empty_values(warn_ratio) -> None:
    cfg = _make_cfg(warn_ratio=warn_ratio)

    assert _resolve_trade_calendar_warn_ratio(cfg) == DEFAULT_TRADE_CALENDAR_MISSING_WARN_RATIO


def test_resolve_trade_calendar_warn_ratio_keeps_explicit_override() -> None:
    cfg = _make_cfg(warn_ratio=0.75)

    assert _resolve_trade_calendar_warn_ratio(cfg) == 0.75


def test_check_trade_calendar_logs_gap_when_missing_ratio_meets_threshold() -> None:
    cfg = _make_cfg(warn_ratio=0.5)
    df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-04"]),
        }
    )
    trade_days = pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]).tolist()

    with patch("backtest.engine_one_stock_data.get_trade_days_cached", return_value=trade_days), patch(
        "backtest.engine_one_stock_data.log_info"
    ) as log_mock:
        _check_trade_calendar(
            df,
            stock_code="AAA.SZ",
            start_eval=None,
            end_eval=None,
            start_ts=pd.Timestamp("2024-01-02"),
            end_ts=pd.Timestamp("2024-01-05"),
            cfg=cfg,
        )

    log_mock.assert_called_once()
    message = str(log_mock.call_args[0][0])
    assert "[CALENDAR_GAP]" in message
    assert "stock=AAA.SZ" in message
    assert "missing=2" in message
    assert "ratio=0.5000" in message


def test_check_trade_calendar_skips_gap_log_below_override_threshold() -> None:
    cfg = _make_cfg(warn_ratio=0.75)
    df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-04"]),
        }
    )
    trade_days = pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]).tolist()

    with patch("backtest.engine_one_stock_data.get_trade_days_cached", return_value=trade_days), patch(
        "backtest.engine_one_stock_data.log_info"
    ) as log_mock:
        _check_trade_calendar(
            df,
            stock_code="AAA.SZ",
            start_eval=None,
            end_eval=None,
            start_ts=pd.Timestamp("2024-01-02"),
            end_ts=pd.Timestamp("2024-01-05"),
            cfg=cfg,
        )

    log_mock.assert_not_called()


def test_check_trade_calendar_propagates_calendar_source_failure() -> None:
    cfg = _make_cfg(warn_ratio=0.5)
    df = pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"])})

    with patch(
        "backtest.engine_one_stock_data.get_trade_days_cached",
        side_effect=DataSourceError("TuShare token 未配置"),
    ), patch("backtest.engine_one_stock_data.log_info") as log_mock, pytest.raises(
        DataSourceError,
        match="TuShare token 未配置",
    ):
        _check_trade_calendar(
            df,
            stock_code="AAA.SZ",
            start_eval=None,
            end_eval=None,
            start_ts=pd.Timestamp("2024-01-02"),
            end_ts=pd.Timestamp("2024-01-02"),
            cfg=cfg,
        )

    assert "check_failed=TuShare token 未配置" in str(log_mock.call_args[0][0])
