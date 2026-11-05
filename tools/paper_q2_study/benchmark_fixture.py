"""Public synthetic inputs and an independent exact account oracle for E1."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.paper_q2_study.common import read_json, sha256_file, utc_now, write_json_new


def materialize(root: Path, stocks: int, days: int) -> Path:
    folder = root / "benchmarks/fixtures" / f"s{stocks}_d{days}"
    if (folder / "fixture.json").exists():
        return folder
    folder.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(20261029 + stocks * 10000 + days)
    dates = pd.bdate_range("2020-01-02", periods=days)
    codes = [f"{300000 + i:06d}.SZ" for i in range(stocks)]
    base = 20.0 + np.arange(stocks) % 40 / 2.0
    close = np.maximum(5.0, base + np.cumsum(rng.integers(-1, 2, (days, stocks)), axis=0) / 8.0)
    previous = np.vstack([base, close[:-1]])
    opened = np.maximum(5.0, previous + rng.integers(-1, 2, (days, stocks)) / 8.0)
    high, low = np.maximum(opened, close) + 0.125, np.minimum(opened, close) - 0.125
    volume = np.full((days, stocks), 1_000_000.0)
    frame = pd.DataFrame(
        {
            "stock_code": np.repeat(codes, days),
            "trade_date": np.tile(dates.to_numpy(), stocks),
            "open": opened.T.ravel(),
            "high": high.T.ravel(),
            "low": low.T.ravel(),
            "close": close.T.ravel(),
            "pre_close": previous.T.ravel(),
            "volume": volume.T.ravel(),
            "amount": (((opened + close) / 2) * volume / 10).T.ravel(),
        }
    )
    frame.to_parquet(folder / "stock_daily.parquet", index=False)
    pd.DataFrame({"stock_code": codes, "stock_name": [f"SYNTHETIC_{i}" for i in range(stocks)]}).to_csv(
        folder / "stock_basic.csv", index=False
    )
    cal = pd.DataFrame({"exchange": "", "cal_date": dates.strftime("%Y%m%d"), "is_open": 1})
    cal["pretrade_date"] = cal["cal_date"].shift(1).fillna("")
    cal.to_csv(folder / "trade_calendar.csv", index=False)
    pd.DataFrame(
        {
            "trade_date": dates,
            "stock_code": "999999.SH",
            "open": 100.0,
            "high": 100.0,
            "low": 100.0,
            "close": 100.0,
            "volume": 1000000.0,
            "amount": 100000.0,
        }
    ).to_csv(folder / "999999.SH.csv", index=False)
    from app.offline_smoke_service import _offline_manifest_identity

    manifest = {
        "schema_version": 3,
        "format": "parquet",
        "created_at_utc": utc_now(),
        "dataset_type": "daily_a_share_price_panel",
        "source": "current_q2_public_synthetic",
        "source_table": "synthetic",
        "source_db": "offline",
        "source_config": {
            "seed": 20261029 + stocks * 10000 + days,
            "stocks": stocks,
            "days": days,
            "tick_size": 0.125,
            "source": "public synthetic",
        },
        "output": str((folder / "stock_daily.parquet").resolve()),
        "file_sha256": sha256_file(folder / "stock_daily.parquet"),
        "rows": len(frame),
        "stocks": stocks,
        "columns": list(frame.columns),
        "duplicate_keys": 0,
        "min_trade_date": dates.min().strftime("%Y-%m-%d"),
        "max_trade_date": dates.max().strftime("%Y-%m-%d"),
        "sidecars": {
            name: {"file": f"{name}.csv", "file_sha256": sha256_file(folder / f"{name}.csv")}
            for name in ("stock_basic", "trade_calendar")
        },
    }
    manifest.update(_offline_manifest_identity(manifest))
    write_json_new(folder / "stock_daily.manifest.json", manifest)
    write_json_new(
        folder / "fixture.json",
        {
            "stocks": stocks,
            "days": days,
            "codes": codes,
            "start": dates.min().strftime("%Y%m%d"),
            "end": dates.max().strftime("%Y%m%d"),
            "panel_sha256": manifest["file_sha256"],
            "price_tick_size": 0.125,
            "initial_cash": 1000000.0,
            "lot_size": 100,
            "costs": "zero in all implementations",
            "calendar": "synthetic weekdays, not a historical exchange calendar",
            "scope": "One occupied shared-cash position; no blocked fills; next-open execution and close marking",
        },
    )
    return folder


def reference(frame: pd.DataFrame, codes: list[str], period: int):
    dates = sorted(pd.to_datetime(frame["trade_date"]).drop_duplicates())
    opened = (
        frame.pivot(index="trade_date", columns="stock_code", values="open")
        .reindex(index=dates, columns=codes)
        .to_numpy()
    )
    close = (
        frame.pivot(index="trade_date", columns="stock_code", values="close")
        .reindex(index=dates, columns=codes)
        .to_numpy()
    )
    cash = 1000000.0
    holdings = np.zeros(len(codes), dtype=np.int64)
    cash_path, equity_path, positions, fills = [], [], [], []
    for day in range(len(dates)):
        prior = day - 1
        if prior >= 0 and prior % period == 20:
            for asset in np.flatnonzero(holdings):
                qty, price = int(holdings[asset]), float(opened[day, asset])
                cash += qty * price
                holdings[asset] = 0
                fills.append([str(dates[day].date()), codes[asset], "sell", qty, price])
        if prior >= 0 and prior % period == 0 and not holdings.any():
            asset = (prior // period) % len(codes)
            price = float(opened[day, asset])
            qty = int(cash // (price * 100)) * 100
            if qty:
                cash -= qty * price
                holdings[asset] = qty
                fills.append([str(dates[day].date()), codes[asset], "buy", qty, price])
        cash_path.append(cash)
        equity_path.append(cash + float(np.dot(holdings, close[day])))
        positions.append(holdings.copy())
    return {
        "dates": [str(date.date()) for date in dates],
        "cash": np.asarray(cash_path),
        "equity": np.asarray(equity_path),
        "positions": np.asarray(positions),
        "fills": fills,
    }


def strategy_source(stocks: int, period: int) -> str:
    return f'''"""Synthetic accounting benchmark, not an investment strategy."""
import pandas as pd
from strategies.api import BaseStrategy, compute_feature_batch, compute_signal_batch
STRATEGY_META = {{"strategy_contract_version": "2.0", "execution_mode": "panel", "feature_scope": "stock", "name": "q2_benchmark", "required_fields": ["stock_code", "trade_date", "open", "high", "low", "close", "volume"], "price_columns": ["pre_close"], "sort_spec": ["-candidate_priority"], "portfolio_num_j": 1, "portfolio_num_i": 1, "use_index_timing": False, "use_board_timing": False, "require_board_member": False, "board_index_codes": [], "risk_control": {{"enable_nv": False, "enable_dd": False}}}}
STRATEGY_SEMANTICS = {{"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}}
STRATEGY_DESCRIPTION = {{"purpose": "synthetic accounting and performance fixture"}}
STRATEGY_LIMITS = {{}}
def _features(df):
    out = df.copy()
    day = out.groupby("stock_code", sort=False).cumcount()
    asset = out["stock_code"].str[:6].astype(int) - 300000
    out["bench_entry"] = (day % {period} == 0) & (asset == (day // {period}) % {stocks})
    out["bench_exit"] = day % {period} == 20
    out["candidate_priority"] = 0.0
    return out
def _signals(df):
    return df["bench_entry"].astype(bool), df["bench_exit"].astype(bool), df.copy()
class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION
    STRATEGY_LIMITS = STRATEGY_LIMITS
    def compute_features(self, panel):
        return compute_feature_batch(panel, _features, strategy_meta=self.STRATEGY_META)
    def compute_signals(self, panel):
        return compute_signal_batch(panel, _signals)
'''


def prepare_case(root: Path, stocks: int, days: int) -> Path:
    folder = materialize(root, stocks, days)
    fixture = read_json(folder / "fixture.json")
    frame = pd.read_parquet(folder / "stock_daily.parquet").sort_values(["stock_code", "trade_date"], kind="mergesort")
    for period in (42, 43):
        expected = reference(frame, fixture["codes"], period)
        portable = {key: value.tolist() if isinstance(value, np.ndarray) else value for key, value in expected.items()}
        write_json_new(folder / f"oracle_p{period}.json", portable)
        source = strategy_source(stocks, period)
        path = folder / f"strategy_p{period}.py"
        if path.exists() and path.read_text(encoding="utf-8") != source:
            raise ValueError("benchmark strategy was modified")
        if not path.exists():
            path.write_text(source, encoding="utf-8", newline="\n")
    return folder


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--stocks", type=int, default=1)
    parser.add_argument("--days", type=int, default=84)
    args = parser.parse_args()
    folder = prepare_case(ROOT / "output/paper_q2_20261028", args.stocks, args.days)
    print(json.dumps(read_json(folder / "fixture.json"), indent=2))
