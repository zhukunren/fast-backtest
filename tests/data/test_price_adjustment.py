from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from config import apply_config_overrides, get_config
from core.exceptions import DataValidationError
from data.batch_panel_inputs import BatchPanelInputs
from data.market_data import read_daily, read_ohlcv
from data.market_panel import read_price_panel, read_price_panel_from_hot
from data.panel_contract import PANEL_CONTRACT
from data.panel_hot_store import PanelHotStore
from data.price_adjustment import apply_price_adjustment
from web.runs.config import build_library_run_overrides


def _frame():
    # AAA has a two-for-one split, followed by a 10% price rise.
    return pd.DataFrame(
        {
            "stock_code": ["AAA.SZ"] * 3 + ["BBB.SZ"] * 3,
            "trade_date": ["20240102", "20240103", "20240104"] * 2,
            "open": [100.0, 50.0, 55.0, 20.0, 21.0, 22.0],
            "high": [101.0, 51.0, 56.0, 21.0, 22.0, 23.0],
            "low": [99.0, 49.0, 54.0, 19.0, 20.0, 21.0],
            "close": [100.0, 50.0, 55.0, 20.0, 21.0, 22.0],
            "pre_close": [99.0, 50.0, 50.0, 19.0, 20.0, 21.0],
            "volume": [1000.0] * 6,
            "amount": [100000.0, 50000.0, 55000.0, 20000.0, 21000.0, 22000.0],
            "pct_chg": [1.0, 0.0, 10.0, 1.0, 5.0, 4.0],
            "net_mf_amount": [100.0] * 6,
            "adj_factor": [2.0, 4.0, 4.0, 3.0, 3.0, 3.0],
            "up_limit": [108.9, 55.0, 55.0, 20.9, 22.0, 23.1],
            "down_limit": [89.1, 45.0, 45.0, 17.1, 18.0, 18.9],
        }
    )


def _write_panel(tmp_path, frame=None):
    frame = _frame() if frame is None else frame
    path = tmp_path / "stock_daily.parquet"
    frame.to_parquet(path, index=False)
    manifest = {
        "rows": len(frame),
        "stocks": frame.stock_code.nunique(),
        "min_trade_date": "20240102",
        "max_trade_date": "20240104",
        "duplicate_keys": 0,
        "columns": list(frame.columns),
    }
    PANEL_CONTRACT.manifest_path(path).write_text(json.dumps(manifest), encoding="utf-8")
    (tmp_path / "stock_basic.csv").write_text("stock_code,stock_name\nAAA.SZ,AAA\nBBB.SZ,BBB\n", encoding="utf-8")
    (tmp_path / "trade_calendar.csv").write_text(
        "cal_date,is_open\n20240102,1\n20240103,1\n20240104,1\n", encoding="utf-8"
    )
    return path


def _cfg(path, mode="hfq"):
    return SimpleNamespace(
        paths=SimpleNamespace(repo_root=path.parent),
        panel=SimpleNamespace(
            source="parquet", path=str(path), price_adjustment=mode, incomplete_ohlcv_policy="reject", daily_fields=()
        ),
    )


def test_hfq_split_is_continuous_and_price_columns_use_same_units(tmp_path):
    path = _write_panel(tmp_path, _frame().sample(frac=1, random_state=7))
    original = path.read_bytes()
    columns = ["amount", "net_mf_amount", "pct_chg", "up_limit", "down_limit"]
    adjusted = read_price_panel(["BBB.SZ", "AAA.SZ"], columns=columns, cfg=_cfg(path))
    assert adjusted.stock_code.tolist() == ["AAA.SZ"] * 3 + ["BBB.SZ"] * 3
    assert adjusted.close.tolist() == [200.0, 200.0, 220.0, 60.0, 63.0, 66.0]
    assert adjusted.pre_close.tolist() == [198.0, 200.0, 200.0, 57.0, 60.0, 63.0]
    assert adjusted.close.iloc[2] / adjusted.close.iloc[0] - 1 == pytest.approx(0.1)
    assert adjusted.attrs["price_adjustment"] == "hfq"
    factors = _frame().adj_factor
    for name in ("open", "high", "low", "close", "pre_close", "up_limit", "down_limit"):
        np.testing.assert_allclose(adjusted[name], _frame()[name] * factors)
    for name in ("volume", "amount", "net_mf_amount", "pct_chg", "adj_factor"):
        np.testing.assert_array_equal(adjusted[name], _frame()[name])
    assert path.read_bytes() == original


def test_default_raw_mode_needs_no_factors_and_preserves_values(tmp_path):
    raw = _frame().drop(columns=["adj_factor", "pre_close"])
    path = _write_panel(tmp_path, raw)
    out = read_price_panel(["AAA.SZ"], cfg=_cfg(path, "none"))
    assert out.close.tolist() == [100.0, 50.0, 55.0]
    assert "adj_factor" not in out and "pre_close" not in out


def test_hfq_window_prefix_and_single_stock_match_full_panel(tmp_path):
    path = _write_panel(tmp_path)
    cfg = _cfg(path)
    full = read_price_panel(["AAA.SZ", "BBB.SZ"], cfg=cfg)
    prefix = read_price_panel(["AAA.SZ"], end_date="20240103", cfg=cfg)
    pd.testing.assert_frame_equal(prefix, full.iloc[:2].reset_index(drop=True))
    single = read_ohlcv("AAA.SZ", cfg=cfg)
    assert single.close.tolist() == [200.0, 200.0, 220.0]
    assert single.adj_factor.tolist() == [2.0, 4.0, 4.0]
    suffix = read_price_panel(["AAA.SZ"], start_date="20240103", cfg=cfg)
    pd.testing.assert_frame_equal(suffix, full.iloc[1:3].reset_index(drop=True))


@pytest.mark.parametrize("bad", [None, 0.0, -1.0, np.inf, -np.inf, "invalid"])
def test_hfq_rejects_invalid_factors(tmp_path, bad):
    frame = _frame()
    frame["adj_factor"] = frame.adj_factor.astype(object)
    frame.loc[1, "adj_factor"] = bad
    if isinstance(bad, str):
        frame["adj_factor"] = frame.adj_factor.astype(str)
    path = _write_panel(tmp_path, frame)
    with pytest.raises(DataValidationError, match="adj_factor.*有限正数"):
        read_price_panel(["AAA.SZ"], cfg=_cfg(path))


@pytest.mark.parametrize("missing", ["adj_factor", "pre_close"])
def test_hfq_fails_closed_when_required_source_field_is_missing(tmp_path, missing):
    path = _write_panel(tmp_path, _frame().drop(columns=[missing]))
    with pytest.raises(DataValidationError, match=missing):
        read_price_panel(["AAA.SZ"], cfg=_cfg(path))


@pytest.mark.parametrize("bad", [None, 0.0, -1.0, np.inf])
def test_hfq_rejects_invalid_reference_price(tmp_path, bad):
    frame = _frame()
    frame.loc[1, "pre_close"] = bad
    path = _write_panel(tmp_path, frame)
    with pytest.raises(DataValidationError, match="pre_close.*有限正数"):
        read_price_panel(["AAA.SZ"], cfg=_cfg(path))


@pytest.mark.parametrize("factor,price", [(1e308, 100.0), (5e-324, 0.01)])
def test_hfq_rejects_unrepresentable_adjusted_prices(tmp_path, factor, price):
    frame = _frame()
    for name in ("open", "high", "low", "close", "pre_close"):
        frame[name] = price
    frame["adj_factor"] = factor
    path = _write_panel(tmp_path, frame)
    with pytest.raises(DataValidationError, match="溢出"):
        read_price_panel(["AAA.SZ"], cfg=_cfg(path))


def test_hfq_local_single_stock_and_index_use_correct_price_basis(tmp_path, monkeypatch):
    _frame().iloc[:3].to_csv(tmp_path / "AAA.SZ.csv", index=False)
    monkeypatch.setenv("LOCAL_DATA_DIR", str(tmp_path))
    cfg = _cfg(tmp_path / "unused.parquet")
    assert read_daily("AAA.SZ", cfg=cfg).close.tolist() == [200.0, 200.0, 220.0]
    assert read_ohlcv("AAA.SZ", cfg=cfg).close.tolist() == [200.0, 200.0, 220.0]
    assert read_ohlcv("AAA.SZ", symbol_type="index", cfg=cfg).close.tolist() == [100.0, 50.0, 55.0]
    assert read_daily("AAA.SZ", cfg=None, config_loader=lambda: cfg).close.tolist() == [200.0, 200.0, 220.0]


def test_hfq_is_applied_once_and_does_not_mutate_caller_frame():
    raw = _frame()
    adjusted = apply_price_adjustment(raw, cfg=_cfg(Path("unused")))
    assert raw.close.iloc[1] == 50.0
    again = apply_price_adjustment(adjusted, cfg=SimpleNamespace(panel=SimpleNamespace(price_adjustment="hfq")))
    pd.testing.assert_frame_equal(again, adjusted)
    with pytest.raises(DataValidationError, match="口径与配置不一致"):
        apply_price_adjustment(adjusted, cfg=_cfg(Path("unused"), "none"))


def test_single_stock_explicit_price_cache_uses_adjustment_and_remains_raw(tmp_path):
    from backtest.engine_one_stock_data import _read_price_df

    frame = _frame().iloc[:3].copy()
    cfg = _cfg(tmp_path / "unused.parquet")
    for cached in (frame, apply_price_adjustment(frame, cfg=cfg)):
        result, _ = _read_price_df(
            stock_code="AAA.SZ",
            start_time_read="20240102",
            end_time_read="20240104",
            cfg=cfg,
            price_cache={"AAA.SZ": cached},
        )
        assert result.close.tolist() == [200.0, 200.0, 220.0]
    assert frame.close.tolist() == [100.0, 50.0, 55.0]


def test_local_l2_stays_raw_when_adjustment_mode_switches(tmp_path, monkeypatch):
    from core.caching.price_l2 import PriceParquetL2Cache

    raw = _frame().iloc[:3].copy()
    raw["trade_date"] = pd.to_datetime(raw.trade_date)
    source = tmp_path / "AAA.SZ.csv"
    raw.to_csv(source, index=False)
    l2 = PriceParquetL2Cache(tmp_path / "l2")
    l2.write("AAA.SZ", raw.assign(direction=""), source_csv_path=source)
    monkeypatch.setenv("LOCAL_DATA_DIR", str(tmp_path))
    monkeypatch.setattr("data.market_data._build_local_l2_cache_bundle", lambda *_args, **_kwargs: (l2, True, False))
    monkeypatch.setattr(
        "data.market_data._read_local_daily", lambda *_args, **_kwargs: pytest.fail("expected an L2 hit")
    )
    for mode in ("none", "hfq", "none", "hfq"):
        result = read_ohlcv("AAA.SZ", cfg=_cfg(tmp_path / "unused.parquet", mode))
        assert result.close.tolist() == ([100.0, 50.0, 55.0] if mode == "none" else [200.0, 200.0, 220.0])


def test_hot_views_and_batch_inputs_do_not_reuse_raw_prices_for_hfq(tmp_path):
    path = _write_panel(tmp_path)
    raw_cfg = _cfg(path, "none")
    adjusted_cfg = _cfg(path)
    store = PanelHotStore(tmp_path / "hot")
    try:
        with store.open(path, cfg=raw_cfg, stock_codes=["AAA.SZ"]) as raw:
            raw_view_id = raw.snapshot.view_id
            np.testing.assert_array_equal(raw.panel.columns["close"], [100.0, 50.0, 55.0])
        with store.open(path, cfg=adjusted_cfg, stock_codes=["AAA.SZ"]) as adjusted:
            assert adjusted.snapshot.view_id != raw_view_id
            np.testing.assert_array_equal(adjusted.panel.columns["close"], [200.0, 200.0, 220.0])
    finally:
        store.close()
    for cfg in (raw_cfg, adjusted_cfg, raw_cfg, adjusted_cfg):
        result = read_price_panel_from_hot(["AAA.SZ"], root=tmp_path / "hot", cfg=cfg)
        expected = read_price_panel(["AAA.SZ"], cfg=cfg)
        pd.testing.assert_frame_equal(result, expected, check_dtype=False, check_flags=False)

    inputs = BatchPanelInputs(tmp_path / "batch", cfg=raw_cfg)
    try:
        for cfg in (raw_cfg, adjusted_cfg, raw_cfg, adjusted_cfg):
            with inputs.run_scope():
                panel = inputs.load(cfg=cfg, stock_codes=["AAA.SZ"], start_date=None, end_date=None, columns=None)
                expected = [100.0, 50.0, 55.0] if cfg is raw_cfg else [200.0, 200.0, 220.0]
                np.testing.assert_array_equal(panel.columns["close"], expected)
        assert inputs.hits == 2 and inputs.misses == 2
    finally:
        inputs.close()


def test_web_override_and_programmatic_config_validate_adjustment(tmp_path):
    cfg = get_config(reload=True)
    assert cfg.panel.price_adjustment == "none"
    overrides = build_library_run_overrides({"panel.price_adjustment": "hfq"}, output_root=tmp_path)
    assert apply_config_overrides(cfg, overrides).panel.price_adjustment == "hfq"
    with pytest.raises(ValueError, match="price_adjustment"):
        replace(cfg.panel, price_adjustment="qfq")


def test_preparation_rejects_adjusted_prices_before_creating_cash_account():
    from backtest.context import prepare_backtest
    from core.contracts.execution import get_execution_policy

    cfg = apply_config_overrides(get_config(reload=True), {"panel.price_adjustment": "hfq", "portfolio.engine": "slot"})
    with pytest.raises(DataValidationError, match="cash/share ledgers"):
        prepare_backtest(cfg=cfg, spec=None, execution_policy=get_execution_policy(cfg))


def test_feature_cache_identity_distinguishes_adjustment_even_for_same_snapshot(tmp_path, monkeypatch):
    from backtest.engine_batch_cache import build_node_cache_identity
    from core.panel_native import PricePanel

    path = _write_panel(tmp_path)
    identity = {
        "manifest_consistent": True,
        "immutable_snapshot": True,
        "dataset_id": "dataset",
        "content_sha256": "content",
        "manifest_sha256": "manifest",
        "semantic_fingerprint": "semantic",
        "source_config_hash": "config",
    }
    monkeypatch.setattr("core.panel.identity.panel_data_identity", lambda *_args, **_kwargs: identity)
    keys = []
    for mode in ("none", "hfq", "none"):
        cfg = _cfg(path, mode)
        ctx = SimpleNamespace(cfg=cfg, execution_cache=SimpleNamespace(get_or_compute_node=lambda: None))
        panel = PricePanel.from_frame(read_price_panel(["AAA.SZ"], cfg=cfg))
        keys.append(build_node_cache_identity(ctx, panel=panel, start_date="20240102", end_date="20240104"))
    assert keys[0] is not None and keys[1] is not None
    assert keys[0] == keys[2] and keys[0] != keys[1]


def test_split_adjusted_full_backtest_matches_continuous_reference(tmp_path):
    from app.offline_smoke_service import (
        OFFLINE_SMOKE_STOCK_CODE,
        build_offline_smoke_panel,
        materialize_offline_smoke_data,
        offline_smoke_environment,
    )
    from backtest.context import prepare_backtest
    from backtest.orchestration import run_prepared_backtest
    from core.contracts.execution import get_execution_policy
    from strategies.api import load_strategy_descriptor
    from tools._support.performance.rewrite_acceptance_projection import financial_digest_from_result

    results = []
    for mode in ("none", "hfq"):
        sample = tmp_path / mode
        materialize_offline_smoke_data(sample)
        csv_path = sample / "prices" / f"{OFFLINE_SMOKE_STOCK_CODE}.csv"
        frame = pd.read_csv(csv_path).sort_values("trade_date", kind="mergesort").reset_index(drop=True)
        frame["pre_close"] = frame.close.shift(1).fillna(frame.close.iloc[0])
        frame["adj_factor"] = np.where(frame.index < 3, 1.0, 2.0)
        if mode == "hfq":
            for name in ("open", "high", "low", "close", "pre_close"):
                frame[name] = frame[name] / frame.adj_factor
        frame.to_csv(csv_path, index=False)
        panel_path = sample / "panel.parquet"
        build_offline_smoke_panel(sample, panel_path)
        with offline_smoke_environment(sample, output_root=sample / "output"):
            cfg = apply_config_overrides(
                get_config(reload=True),
                {
                    "panel.price_adjustment": mode,
                    "panel.daily_fields": (),
                    "run.exec_sell_timing": "next_open",
                    "run.exec_allow_after_hours_fixed_price_sell": False,
                },
            )
            descriptor = load_strategy_descriptor(cfg.strategy.module, reload_module=True)
            # Both references expose the same source fields so the exact digest
            # compares financial values without a projection/schema difference.
            spec = replace(descriptor.spec, price_columns=("adj_factor", "pre_close"))
            prepared = prepare_backtest(
                cfg=cfg,
                spec=spec,
                execution_policy=get_execution_policy(cfg),
                risk_cfg=descriptor.risk_control,
                strategy=descriptor.strategy,
                strategy_descriptor=descriptor,
            )
            result = run_prepared_backtest(prepared, run_id="split-adjustment")
            assert result.payload.equity_curve is not None and len(result.payload.equity_curve) > 0
            results.append(financial_digest_from_result(result))
    assert results[0] == results[1]
