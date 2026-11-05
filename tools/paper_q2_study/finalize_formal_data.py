"""Build an explicitly normalized-price sensitivity input without altering production data."""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.paper_q2_study.common import read_json, sha256_file, utc_now, write_json_new


def build_raw_reference(root: Path, plan: dict) -> None:
    destination = root / "data/formal_raw_reference_64"
    if (destination / "reference_identity.json").exists():
        return
    source = Path(plan["raw_directory"])
    frame = (
        pd.read_parquet(source / "stock_daily.parquet")
        .sort_values(["stock_code", "trade_date"], kind="mergesort")
        .reset_index(drop=True)
    )
    frame["pre_close"] = frame.groupby("stock_code", sort=False)["close"].shift(1).fillna(frame["close"])
    destination.mkdir(parents=True, exist_ok=True)
    frame.to_parquet(destination / "stock_daily.parquet", index=False)
    for filename in ("stock_basic.csv", "trade_calendar.csv", "999999.SH.csv"):
        shutil.copyfile(source / filename, destination / filename)
    from app.offline_smoke_service import _offline_manifest_identity

    manifest = read_json(source / "stock_daily.manifest.json")
    manifest.update(
        {
            "created_at_utc": utc_now(),
            "output": str((destination / "stock_daily.parquet").resolve()),
            "file_sha256": sha256_file(destination / "stock_daily.parquet"),
            "columns": list(frame.columns),
            "source_config": {
                "raw_sha256": plan["raw_price_sha256"],
                "pre_close": "previous observed raw close; first observation filled with its own close",
                "corporate_action_adjustment": False,
            },
        }
    )
    for key in ("dataset_id", "canonical_manifest_sha256", "semantic_fingerprint", "source_config_hash"):
        manifest.pop(key, None)
    manifest.update(_offline_manifest_identity(manifest))
    write_json_new(destination / "stock_daily.manifest.json", manifest)
    write_json_new(
        destination / "reference_identity.json",
        {
            "directory": str(destination.resolve()),
            "price_sha256": manifest["file_sha256"],
            "underlying_raw_sha256": plan["raw_price_sha256"],
            "semantics": manifest["source_config"],
        },
    )


def main() -> int:
    root = ROOT / "output/paper_q2_20261028"
    plan = read_json(root / "formal/data_plan.json")
    build_raw_reference(root, plan)
    destination = root / "data/formal_normalized_64"
    audit_path = destination / "adjustment_audit.json"
    if audit_path.exists():
        audit = read_json(audit_path)
        print(
            json.dumps(
                {key: audit[key] for key in ("rows", "stocks", "normalized_sha256", "factor_change_rows")},
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    source_dir = Path(plan["raw_directory"])
    if sha256_file(source_dir / "stock_daily.parquet") != plan["raw_price_sha256"]:
        raise ValueError("raw input changed")
    factors, identities = [], {}
    for code in plan["symbols"]:
        path = root / "data/formal_adjustment_factors" / f"{code}.csv"
        record = read_json(path.with_suffix(".json"))
        if sha256_file(path) != record["sha256"]:
            raise ValueError("adjustment-factor identity mismatch")
        frame = pd.read_csv(path, dtype={"ts_code": str, "trade_date": str})
        frame["trade_date"] = pd.to_datetime(frame["trade_date"], format="%Y%m%d")
        factors.append(frame.rename(columns={"ts_code": "stock_code"}))
        identities[code] = {"sha256": record["sha256"], "fetched_at_utc": record["fetched_at_utc"]}
    factor_frame = pd.concat(factors, ignore_index=True).sort_values(["stock_code", "trade_date"], kind="mergesort")
    raw = pd.read_parquet(source_dir / "stock_daily.parquet")
    merged = raw.merge(factor_frame, on=["stock_code", "trade_date"], how="left", validate="one_to_one")
    merged = merged.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True)
    if merged["adj_factor"].isna().any() or (merged["adj_factor"] <= 0).any():
        raise ValueError("missing or invalid factor; no forward/backward imputation is permitted")
    factor_base = merged.groupby("stock_code", sort=False)["adj_factor"].transform("first")
    ratio = merged["adj_factor"] / factor_base
    adjusted = merged.drop(columns="adj_factor").copy()
    for column in ("open", "high", "low", "close"):
        adjusted[column] = adjusted[column].astype(float) * ratio
    adjusted["volume"] = adjusted["volume"].astype(float) / ratio
    adjusted["pre_close"] = adjusted.groupby("stock_code", sort=False)["close"].shift(1)
    adjusted["pre_close"] = adjusted["pre_close"].fillna(adjusted["close"])
    if not np.isfinite(adjusted[["open", "high", "low", "close", "volume", "amount", "pre_close"]]).all().all():
        raise ValueError("non-finite normalized data")
    destination.mkdir(parents=True, exist_ok=True)
    adjusted.to_parquet(destination / "stock_daily.parquet", index=False)
    for filename in ("stock_basic.csv", "trade_calendar.csv", "999999.SH.csv"):
        shutil.copyfile(source_dir / filename, destination / filename)
    from app.offline_smoke_service import _offline_manifest_identity

    manifest = read_json(source_dir / "stock_daily.manifest.json")
    manifest.update(
        {
            "created_at_utc": utc_now(),
            "source": "current_q2_factor_normalized_prices",
            "output": str((destination / "stock_daily.parquet").resolve()),
            "file_sha256": sha256_file(destination / "stock_daily.parquet"),
            "columns": list(adjusted.columns),
        }
    )
    manifest["source_config"] = {
        "raw_sha256": plan["raw_price_sha256"],
        "normalization": "price_t * factor_t / first_observed_factor; volume_t divided by the same ratio; amount unchanged",
        "factor_files": {key: value["sha256"] for key, value in identities.items()},
        "anchor_start": "20210101",
        "future_factor_normalization": False,
    }
    for key in ("dataset_id", "canonical_manifest_sha256", "semantic_fingerprint", "source_config_hash"):
        manifest.pop(key, None)
    manifest.update(_offline_manifest_identity(manifest))
    write_json_new(destination / "stock_daily.manifest.json", manifest)
    changed = merged.groupby("stock_code", sort=False)["adj_factor"].diff().fillna(0).ne(0)
    audit = {
        "schema_version": 1,
        "created_at_utc": utc_now(),
        "rows": len(adjusted),
        "stocks": len(plan["symbols"]),
        "raw_sha256": plan["raw_price_sha256"],
        "normalized_sha256": manifest["file_sha256"],
        "factor_change_rows": int(changed.sum()),
        "factor_identities": identities,
        "method": manifest["source_config"]["normalization"],
        "first_factor_is_per_stock": True,
        "pit_vintage_claim": False,
        "limitations": [
            "Vendor factors were downloaded retrospectively; historical data vintages are not reconstructed",
            "A normalized-price research account is not an exact split/dividend cash-and-share ledger",
            "Fixed commission floors and lot sizes in normalized units are modeling assumptions",
            "Current static universe remains subject to survival/listing-state selection",
            "Raw-price results are retained separately for sensitivity",
        ],
    }
    write_json_new(audit_path, audit)
    print(
        json.dumps(
            {key: audit[key] for key in ("rows", "stocks", "normalized_sha256", "factor_change_rows", "limitations")},
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
