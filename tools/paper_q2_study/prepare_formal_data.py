"""Prepare a return-blind formal universe and optional adjustment-factor audit."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.paper_q2_study.common import read_json, sha256_file, utc_now, write_json_new


def prepare(root: Path) -> dict:
    import pandas as pd
    import pyarrow.parquet as pq

    target = root / "formal/data_plan.json"
    if target.exists():
        return read_json(target)
    pilot_audit = read_json(root / "data/pilot_8_warmup2018/input_audit.json")
    parent = Path(pilot_audit["frozen_parent_directory"])
    source = parent / "stock_daily.parquet"
    parent_manifest = read_json(source.with_suffix(".manifest.json"))
    if sha256_file(source) != parent_manifest["file_sha256"]:
        raise ValueError("frozen parent data identity mismatch")
    basic = pd.read_csv(parent / "stock_basic.csv", dtype=str).fillna("")
    eligible = basic.loc[
        basic["ts_code"].str.startswith(("300", "301", "688"))
        & (basic["list_date"] <= "20210101")
        & ~basic["ts_code"].isin(pilot_audit["stocks"]),
        "ts_code",
    ].tolist()
    ordered = sorted(
        eligible, key=lambda code: (hashlib.sha256(("q2-formal-20261029:" + code).encode()).hexdigest(), code)
    )
    codes = sorted(ordered[:64], key=str.casefold)
    if len(codes) != 64:
        raise ValueError("not enough formal symbols")
    pf = pq.ParquetFile(source)
    index = pf.schema_arrow.names.index("stock_code")
    groups = []
    for group in range(pf.metadata.num_row_groups):
        stats = pf.metadata.row_group(group).column(index).statistics
        if stats is None:
            raise ValueError("missing row-group key statistics")
        if any(str(stats.min) <= code <= str(stats.max) for code in codes):
            groups.append(group)
    frame = pf.read_row_groups(groups, use_threads=False).to_pandas()
    frame["trade_date"] = pd.to_datetime(frame["trade_date"])
    frame = frame.loc[frame["stock_code"].isin(codes) & frame["trade_date"].between("2021-01-01", "2025-12-31")]
    frame = frame.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True)
    if frame.duplicated(["stock_code", "trade_date"]).any():
        raise ValueError("duplicate formal price keys")
    if frame[["open", "high", "low", "close", "volume", "amount"]].isna().any().any():
        raise ValueError("missing required price values")
    invalid = (
        (frame[["open", "high", "low", "close"]] <= 0).any(axis=1)
        | (frame["high"] < frame[["open", "low", "close"]].max(axis=1))
        | (frame["low"] > frame[["open", "high", "close"]].min(axis=1))
        | (frame["volume"] < 0)
    )
    if invalid.any():
        raise ValueError("formal OHLCV invariants fail")
    folder = root / "data/formal_raw_64"
    folder.mkdir(parents=True, exist_ok=True)
    frame.to_parquet(folder / "stock_daily.parquet", index=False)
    basic.loc[basic["ts_code"].isin(codes)].sort_values("ts_code").to_csv(folder / "stock_basic.csv", index=False)
    (folder / "trade_calendar.csv").write_bytes((parent / "trade_calendar.csv").read_bytes())
    dates = sorted(frame["trade_date"].drop_duplicates().tolist())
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
        "source": "current_q2_static_formal_subset",
        "source_table": "local_price_panel",
        "source_db": "offline",
        "source_config": {
            "parent_sha256": parent_manifest["file_sha256"],
            "selection_seed": "q2-formal-20261029",
            "codes": codes,
            "start": "20210101",
            "end": "20251231",
            "price_adjustment": "unadjusted_source_native",
        },
        "output": str((folder / "stock_daily.parquet").resolve()),
        "file_sha256": sha256_file(folder / "stock_daily.parquet"),
        "rows": len(frame),
        "stocks": len(codes),
        "columns": list(frame.columns),
        "duplicate_keys": 0,
        "min_trade_date": frame["trade_date"].min().strftime("%Y-%m-%d"),
        "max_trade_date": frame["trade_date"].max().strftime("%Y-%m-%d"),
        "sidecars": {
            name: {"file": f"{name}.csv", "file_sha256": sha256_file(folder / f"{name}.csv")}
            for name in ("stock_basic", "trade_calendar")
        },
    }
    manifest.update(_offline_manifest_identity(manifest))
    write_json_new(folder / "stock_daily.manifest.json", manifest)
    coverage = frame.groupby("stock_code", sort=True)["trade_date"].agg(["min", "max", "count"])
    plan = {
        "schema_version": 1,
        "created_at_utc": utc_now(),
        "role": "formal_preparation",
        "n_symbols": len(codes),
        "symbols": codes,
        "selection_rule": "First 64 SHA-256 ordered current 300/301/688 symbols listed by 2021-01-01, excluding all pilot symbols; no return-based selection",
        "parent_price_sha256": parent_manifest["file_sha256"],
        "raw_directory": str(folder.resolve()),
        "raw_price_sha256": manifest["file_sha256"],
        "windows": [
            {"id": "w2022_2023", "start": "20220101", "end": "20231231"},
            {"id": "w2024_2025", "start": "20240101", "end": "20251231"},
        ],
        "coverage": {
            str(code): {
                "start": row["min"].strftime("%Y-%m-%d"),
                "end": row["max"].strftime("%Y-%m-%d"),
                "rows": int(row["count"]),
            }
            for code, row in coverage.iterrows()
        },
        "pit_membership": False,
        "benchmark": {
            "code": "999999.SH",
            "name": "Synthetic cash reference",
            "kind": "constant_price_fixture",
            "index_claim": False,
        },
        "limitations": [
            "Current static universe, not survivorship-free market inference",
            "Source online builder calls pro_bar without adj; corporate-action sensitivity requires adjustment-factor audit",
            "Historical windows are study scenarios, not previously unseen holdouts",
        ],
        "financial_outcomes_observed": False,
    }
    write_json_new(target, plan)
    return plan


def fetch_adjustments(root: Path, plan: dict, limit: int) -> int:
    from config import get_config
    from data.tushare_client import create_tushare_client, redact_tushare_error, resolve_required_tushare_token

    token = resolve_required_tushare_token(cfg=get_config())
    client = create_tushare_client(token, timeout=20)
    destination = root / "data/formal_adjustment_factors"
    destination.mkdir(parents=True, exist_ok=True)
    failures = 0
    symbols = plan["symbols"][:limit] if limit else plan["symbols"]
    for code in symbols:
        target = destination / f"{code}.csv"
        if target.exists():
            continue
        started = time.perf_counter()
        try:
            frame = client.adj_factor(
                ts_code=code, start_date="20210101", end_date="20251231", fields="ts_code,trade_date,adj_factor"
            )
            if (
                frame is None
                or frame.empty
                or frame.duplicated(["ts_code", "trade_date"]).any()
                or (frame["adj_factor"] <= 0).any()
            ):
                raise ValueError("invalid adjustment-factor response")
            frame = frame.sort_values(["ts_code", "trade_date"], kind="mergesort")
            frame.to_csv(target, index=False)
            record = {
                "status": "completed",
                "code": code,
                "rows": len(frame),
                "elapsed_sec": time.perf_counter() - started,
                "fetched_at_utc": utc_now(),
                "sha256": sha256_file(target),
            }
            write_json_new(destination / f"{code}.json", record)
        except Exception as error:
            failures += 1
            record = {
                "status": "failed",
                "code": code,
                "elapsed_sec": time.perf_counter() - started,
                "at_utc": utc_now(),
                "error": redact_tushare_error(error, token=token),
            }
            stamp = record["at_utc"].replace(":", "").replace("+", "_")
            write_json_new(destination / f"failure_{code}_{stamp}.json", record)
        print(json.dumps(record, ensure_ascii=False), flush=True)
        time.sleep(0.25)
    return int(failures > 0)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch-adjustments", action="store_true")
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args()
    root = ROOT / "output/paper_q2_20261028"
    plan = prepare(root)
    print(
        json.dumps(
            {
                "symbols": plan["n_symbols"],
                "raw_directory": plan["raw_directory"],
                "price_sha256": plan["raw_price_sha256"],
            },
            ensure_ascii=False,
        ),
        flush=True,
    )
    return fetch_adjustments(root, plan, args.limit) if args.fetch_adjustments else 0


if __name__ == "__main__":
    raise SystemExit(main())
