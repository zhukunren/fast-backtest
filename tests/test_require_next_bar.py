from __future__ import annotations

import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.constraints import is_tradable
from backtest.signal_processor import _precheck_tradable
from core.constants import DIRECTION_BUY
from core import create_store


def _fake_cfg(stock_data_dir: str | Path, *, require_next_bar: bool):
    run = SimpleNamespace(precheck_tradable_topn=True, fast_pipeline=False)
    trade_constraints = SimpleNamespace(
        require_next_bar=require_next_bar,
        enable_no_trade_day=False,
        enable_limit=False,
        limit_up_pct=0.1,
        limit_down_pct=0.1,
    )
    paths = SimpleNamespace(stock_data=Path(stock_data_dir))
    return SimpleNamespace(run=run, trade_constraints=trade_constraints, paths=paths)


def test_is_tradable_missing_next_bar():
    cons = SimpleNamespace(
        require_next_bar=True,
        enable_no_trade_day=False,
        enable_limit=False,
        limit_up_pct=0.1,
        limit_down_pct=0.1,
    )
    ok, reason = is_tradable(
        bar_today={"close": 10.0},
        bar_next=None,
        cons=cons,
        side="buy",
        stock_code="TEST",
    )
    assert ok is False
    assert reason == "missing_price"

    cons.require_next_bar = False
    ok, reason = is_tradable(
        bar_today={"close": 10.0},
        bar_next=None,
        cons=cons,
        side="buy",
        stock_code="TEST",
    )
    assert ok is True
    assert reason == "missing_price"


def test_is_tradable_nan_prices():
    bar_today = {"close": 10.0}
    bar_next = {"open": float("nan"), "high": 10.0, "low": 9.5, "close": 10.0, "volume": 1000}

    cons = SimpleNamespace(
        require_next_bar=True,
        enable_no_trade_day=False,
        enable_limit=False,
        limit_up_pct=0.1,
        limit_down_pct=0.1,
    )
    ok, reason = is_tradable(
        bar_today=bar_today,
        bar_next=bar_next,
        cons=cons,
        side="buy",
        stock_code="TEST",
    )
    assert ok is False
    assert reason == "missing_price"

    cons.require_next_bar = False
    ok, reason = is_tradable(
        bar_today=bar_today,
        bar_next=bar_next,
        cons=cons,
        side="buy",
        stock_code="TEST",
    )
    assert ok is True
    assert reason == "missing_price"


def test_precheck_allows_missing_price_file_when_require_next_bar_false():
    df = pd.DataFrame(
        {
            "trade_date": ["2024-01-02"],
            "stock_code": ["000001.SZ"],
            "direction": [DIRECTION_BUY],
        }
    )

    with tempfile.TemporaryDirectory() as tmpdir:
        cfg_allow = _fake_cfg(tmpdir, require_next_bar=False)
        with patch("backtest.signal_processor.get_config", return_value=cfg_allow):
            out = _precheck_tradable(df, store=create_store())
            assert len(out) == 1

        cfg_block = _fake_cfg(tmpdir, require_next_bar=True)
        with patch("backtest.signal_processor.get_config", return_value=cfg_block):
            out = _precheck_tradable(df, store=create_store())
            assert len(out) == 0
