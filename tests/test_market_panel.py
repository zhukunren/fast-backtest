from __future__ import annotations

from types import SimpleNamespace

import pandas as pd
import pytest

from core.exceptions import StrategyError
from data.market_panel import (
    _build_panel_features_if_available,
    _build_panel_signals_if_available,
    panel_batch_codes_from_env,
    panel_read_workers_from_env,
    panel_source_from_env,
    split_panel_by_stock,
    summary_table_from_env,
)


def test_panel_source_from_env_accepts_summary_alias(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PRICE_PANEL_SOURCE", "summary_table")
    assert panel_source_from_env() == "summary_table"


def test_panel_helpers_prefer_config_object(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PRICE_PANEL_SOURCE", "off")
    monkeypatch.setenv("PRICE_PANEL_BATCH_CODES", "bad-env-value")
    monkeypatch.setenv("PRICE_PANEL_READ_WORKERS", "bad-env-value")
    cfg = SimpleNamespace(
        panel=SimpleNamespace(
            source="panel",
            table="stock_daily_all_cfg",
            batch_codes=300,
            read_workers=3,
        )
    )

    assert panel_source_from_env(cfg) == "summary_table"
    assert panel_batch_codes_from_env(cfg=cfg) == 300
    assert panel_read_workers_from_env(cfg=cfg) == 3
    assert summary_table_from_env(cfg=cfg) == "stock_daily_all_cfg"


def test_panel_batch_codes_from_env_rejects_invalid_value(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PRICE_PANEL_BATCH_CODES", "many")
    with pytest.raises(Exception, match="PRICE_PANEL_BATCH_CODES"):
        panel_batch_codes_from_env()


def test_panel_read_workers_from_env_rejects_invalid_value(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PRICE_PANEL_READ_WORKERS", "many")
    with pytest.raises(Exception, match="PRICE_PANEL_READ_WORKERS"):
        panel_read_workers_from_env()


def test_split_panel_by_stock_normalizes_and_sorts() -> None:
    panel = pd.DataFrame(
        {
            "trade_date": ["20240103", "20240102", "20240102"],
            "stock_code": ["bbb.sz", "AAA.SZ", "bbb.sz"],
            "close": [2.0, 1.0, 3.0],
            "vol": [20, 10, 30],
        }
    )

    out = split_panel_by_stock(panel)

    assert sorted(out) == ["AAA.SZ", "BBB.SZ"]
    assert out["BBB.SZ"]["trade_date"].tolist() == [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")]
    assert out["BBB.SZ"]["volume"].tolist() == [30, 20]


def test_build_panel_features_hook_runs_before_split() -> None:
    panel = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-02"]),
            "stock_code": ["AAA.SZ", "BBB.SZ"],
            "close": [10.0, 20.0],
            "volume": [100.0, 300.0],
        }
    )

    def _build_panel_features(raw: pd.DataFrame) -> pd.DataFrame:
        out = raw.copy()
        out["volume_rank_pct"] = out.groupby("trade_date")["volume"].rank(
            ascending=False,
            pct=True,
            method="min",
        )
        return out

    enriched = _build_panel_features_if_available(
        panel,
        strategy=SimpleNamespace(build_panel_features=_build_panel_features),
    )
    split = split_panel_by_stock(enriched)

    assert split["BBB.SZ"]["volume_rank_pct"].tolist() == [0.5]
    assert split["AAA.SZ"]["volume_rank_pct"].tolist() == [1.0]


def test_build_panel_features_hook_rejects_missing_keys() -> None:
    def _bad_hook(raw: pd.DataFrame) -> pd.DataFrame:
        return pd.DataFrame({"close": [1.0]})

    with pytest.raises(StrategyError, match="trade_date/stock_code"):
        _build_panel_features_if_available(
            pd.DataFrame({"trade_date": ["20240102"], "stock_code": ["AAA.SZ"]}),
            strategy=SimpleNamespace(build_panel_features=_bad_hook),
        )


def test_build_panel_signals_hook_validates_direction_column() -> None:
    def _bad_hook(raw: pd.DataFrame) -> pd.DataFrame:
        return raw.loc[:, ["trade_date", "stock_code"]].copy()

    with pytest.raises(StrategyError, match="direction"):
        _build_panel_signals_if_available(
            pd.DataFrame({"trade_date": ["20240102"], "stock_code": ["AAA.SZ"]}),
            strategy=SimpleNamespace(build_panel_signals=_bad_hook),
        )


def test_build_panel_signals_hook_normalizes_result() -> None:
    def _hook(raw: pd.DataFrame) -> pd.DataFrame:
        return raw.assign(direction=["buy", ""])

    out = _build_panel_signals_if_available(
        pd.DataFrame(
            {
                "trade_date": ["20240103", "20240102"],
                "stock_code": ["bbb.sz", "AAA.SZ"],
            }
        ),
        strategy=SimpleNamespace(build_panel_signals=_hook),
    )

    assert out is not None
    assert out["stock_code"].tolist() == ["AAA.SZ", "BBB.SZ"]
    assert out["direction"].tolist() == ["", "buy"]
