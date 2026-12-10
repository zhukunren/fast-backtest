"""Real execution boundaries and authoritative references survive every input path."""

import json
from contextlib import closing
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from backtest.constraints import check_execution_quote, check_execution_quote_at
from config import get_config
from core.exceptions import DataValidationError
from data.batch_panel_inputs import BatchPanelInputs
from data.market_panel import read_price_panel, read_price_panel_from_hot
from data.panel_contract import PANEL_CONTRACT


def _constraints(**updates):
    return replace(get_config().trade_constraints, **updates)


def test_near_twenty_percent_sell_is_allowed_but_true_limit_is_rejected():
    common = dict(volume=1000, prev_close=35.67, constraints=_constraints(), side="sell", stock_code="300899.SZ")
    assert check_execution_quote(price=28.57, **common) == (True, "ok")
    assert check_execution_quote(price=28.54, **common) == (False, "limit_locked")
    assert check_execution_quote(price=28.57, **{**common, "constraints": _constraints(limit_buffer_pct=0.002)}) == (
        False,
        "limit_buffer",
    )


@pytest.mark.parametrize("side,price,upper,lower", [("buy", 12.0, 15.0, 8.0), ("sell", 9.0, 15.0, 8.0)])
def test_supplied_daily_limits_override_board_inference(side, price, upper, lower):
    common = dict(volume=1000, prev_close=10.0, constraints=_constraints(), side=side, stock_code="600001.SH")
    assert check_execution_quote(price=price, **common) == (False, "limit_locked")
    assert check_execution_quote(price=price, up_limit=upper, down_limit=lower, **common) == (True, "ok")


def test_correct_corporate_action_reference_is_used_without_changing_bars():
    meta = dict(
        open=np.array([120.1, 86.89]),
        close=np.array([120.1, 92.99]),
        pre_close=np.array([120.1, 85.64]),
        volume=np.array([1000.0, 1000.0]),
        stock_code="301209.SZ",
    )
    original = {k: v.copy() for k, v in meta.items() if isinstance(v, np.ndarray)}
    assert check_execution_quote_at(meta, idx=1, price_type="close", side="sell", constraints=_constraints()) == (
        True,
        "ok",
    )
    for key, value in original.items():
        np.testing.assert_array_equal(meta[key], value)
    del meta["pre_close"]
    with pytest.raises(DataValidationError, match="requires valid pre_close"):
        check_execution_quote_at(meta, idx=1, price_type="close", side="sell", constraints=_constraints())
    assert check_execution_quote_at(
        meta, idx=1, price_type="close", side="sell", constraints=_constraints(require_pre_close=False)
    ) == (False, "limit_locked")


@pytest.mark.parametrize("reference", [None, np.nan, 0, -1, np.inf])
def test_invalid_reference_is_data_failure_not_a_failed_order(reference):
    with pytest.raises(DataValidationError, match="requires valid pre_close"):
        check_execution_quote(price=10, volume=1000, prev_close=reference, constraints=_constraints(), side="buy")


def test_strict_risk_snapshot_never_replaces_missing_reference_with_raw_close():
    from backtest.broker.slot_risk_primitives import build_slot_snapshot_by_date

    frame = pd.DataFrame(
        dict(
            trade_date=pd.to_datetime(["20250605", "20250606"]),
            stock_code=["301209.SZ"] * 2,
            shares=[10, 10],
            close=[120.1, 92.99],
            pre_close=[120.1, np.nan],
        )
    )
    snapshot = build_slot_snapshot_by_date(frame, require_pre_close=True)
    assert snapshot[pd.Timestamp("20250606")]["301209.SZ"]["pre_close"] is None


def _panel(tmp_path, *, include_reference=True):
    frame = pd.DataFrame(
        dict(
            stock_code=["301209.SZ"] * 2,
            trade_date=pd.to_datetime(["20250605", "20250606"]),
            open=[120.0, 86.89],
            high=[121.0, 95.29],
            low=[119.0, 86.79],
            close=[120.1, 92.99],
            volume=[1000.0, 1000.0],
        )
    )
    if include_reference:
        frame = frame.assign(pre_close=[120.0, 85.64], up_limit=[144.0, 102.77], down_limit=[96.0, 68.51])
    path = tmp_path / "panel.parquet"
    frame.to_parquet(path, index=False)
    manifest = dict(
        rows=len(frame),
        stocks=1,
        min_trade_date="20250605",
        max_trade_date="20250606",
        duplicate_keys=0,
        columns=list(frame),
    )
    PANEL_CONTRACT.manifest_path(path).write_text(json.dumps(manifest), encoding="utf-8")
    (tmp_path / "stock_basic.csv").write_text("stock_code,stock_name\n301209.SZ,Example\n", encoding="utf-8")
    (tmp_path / "trade_calendar.csv").write_text("cal_date,is_open\n20250605,1\n20250606,1\n", encoding="utf-8")
    cfg = get_config()
    cfg = replace(
        cfg,
        paths=replace(cfg.paths, data_root=tmp_path),
        panel=replace(cfg.panel, path=str(path), source="parquet", price_adjustment="none"),
    )
    return cfg, frame


def test_framework_loads_reference_and_official_limits_without_author_declarations(tmp_path):
    cfg, original = _panel(tmp_path)
    raw_bytes = (tmp_path / "panel.parquet").read_bytes()
    direct = read_price_panel(["301209.SZ"], cfg=cfg)
    hot = read_price_panel_from_hot(["301209.SZ"], cfg=cfg, root=tmp_path / "hot")
    pd.testing.assert_frame_equal(direct, original.loc[:, direct.columns])
    pd.testing.assert_frame_equal(hot, original.loc[:, hot.columns])
    with closing(BatchPanelInputs(tmp_path / "batch", cfg=cfg)) as batch:
        with batch.run_scope():
            panel = batch.load(
                cfg=cfg, stock_codes=["301209.SZ"], start_date="20250605", end_date="20250606", columns=()
            )
            for name in ("pre_close", "up_limit", "down_limit"):
                np.testing.assert_array_equal(panel.columns[name], original[name])
    assert (tmp_path / "panel.parquet").read_bytes() == raw_bytes


def test_old_ohlcv_only_input_fails_explicitly_and_approximation_requires_opt_in(tmp_path):
    cfg, original = _panel(tmp_path, include_reference=False)
    with pytest.raises(DataValidationError, match="pre_close"):
        read_price_panel(["301209.SZ"], cfg=cfg)
    cfg = replace(cfg, trade_constraints=replace(cfg.trade_constraints, require_pre_close=False))
    result = read_price_panel(["301209.SZ"], cfg=cfg)
    pd.testing.assert_frame_equal(result, original.loc[:, result.columns])
