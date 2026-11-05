"""Record a pre-outcome warmup-only input amendment without replacing frozen evidence."""

from __future__ import annotations

import json
import shutil
import sys
import time
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.paper_q2_study.common import content_hash, read_json, sha256_file, utc_now, write_json_new


def main() -> int:
    root = ROOT / "output/paper_q2_20261028"
    amendment_path = root / "formal/amendments/warmup_coverage_01.json"
    if amendment_path.exists():
        print(json.dumps(read_json(amendment_path), ensure_ascii=False, indent=2))
        return 0
    if (root / "formal/outcomes").exists():
        raise ValueError("warmup amendment must precede all formal outcomes")
    protocol = read_json(root / "formal/protocol.json")
    plan = read_json(root / "formal/data_plan.json")
    pilot = read_json(root / "data/pilot_8_warmup2018/input_audit.json")
    parent = Path(pilot["frozen_parent_directory"])
    pf = pq.ParquetFile(parent / "stock_daily.parquet")
    index = pf.schema_arrow.names.index("stock_code")
    groups = []
    for group in range(pf.metadata.num_row_groups):
        stats = pf.metadata.row_group(group).column(index).statistics
        if any(str(stats.min) <= code <= str(stats.max) for code in plan["symbols"]):
            groups.append(group)
    warm = pf.read_row_groups(groups, use_threads=False).to_pandas()
    warm["trade_date"] = pd.to_datetime(warm["trade_date"])
    warm = warm.loc[warm["stock_code"].isin(plan["symbols"]) & warm["trade_date"].between("2020-12-01", "2020-12-31")]
    warm = warm.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True)
    from config import get_config
    from data.tushare_client import create_tushare_client, redact_tushare_error, resolve_required_tushare_token

    token = resolve_required_tushare_token(cfg=get_config())
    client = create_tushare_client(token, timeout=20)
    factors, identities, anchors = [], {}, {}
    factor_dir = root / "data/formal_warmup_adjustment_factors"
    factor_dir.mkdir(parents=True, exist_ok=True)
    for number, code in enumerate(plan["symbols"], 1):
        path = factor_dir / f"{code}.csv"
        if not path.exists():
            try:
                response = client.adj_factor(
                    ts_code=code, start_date="20201201", end_date="20201231", fields="ts_code,trade_date,adj_factor"
                )
            except Exception as error:
                raise RuntimeError(redact_tushare_error(error, token=token)) from None
            if response is None or response.empty:
                raise ValueError(f"missing warmup factors for {code}")
            response.sort_values(["ts_code", "trade_date"], kind="mergesort").to_csv(path, index=False)
            time.sleep(0.25)
        frame = pd.read_csv(path, dtype={"ts_code": str, "trade_date": str})
        frame["trade_date"] = pd.to_datetime(frame["trade_date"], format="%Y%m%d")
        factors.append(frame.rename(columns={"ts_code": "stock_code"}))
        original = pd.read_csv(
            root / "data/formal_adjustment_factors" / f"{code}.csv", dtype={"trade_date": str}
        ).sort_values("trade_date")
        anchors[code] = float(original.iloc[0]["adj_factor"])
        identities[code] = sha256_file(path)
        if number % 16 == 0:
            print(json.dumps({"warmup_factors": number, "total": len(plan["symbols"])}), flush=True)
    joined = warm.merge(
        pd.concat(factors, ignore_index=True), on=["stock_code", "trade_date"], how="left", validate="one_to_one"
    )
    if joined["adj_factor"].isna().any() or (joined["adj_factor"] <= 0).any():
        raise ValueError("missing or non-positive warmup factors")
    ratio = joined["adj_factor"] / joined["stock_code"].map(anchors)
    normalized_warm = joined.drop(columns="adj_factor").copy()
    for field in ("open", "high", "low", "close"):
        normalized_warm[field] *= ratio
    normalized_warm["volume"] /= ratio
    from app.offline_smoke_service import _offline_manifest_identity

    outputs = {}
    cases = (
        ("primary", Path(protocol["inputs"]["primary_directory"]), normalized_warm),
        ("raw", Path(protocol["inputs"]["raw_directory"]), warm),
    )
    for label, original_dir, leading in cases:
        leading = leading.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True)
        leading["pre_close"] = leading.groupby("stock_code", sort=False)["close"].shift(1).fillna(leading["close"])
        original = pd.read_parquet(original_dir / "stock_daily.parquet")
        combined = (
            pd.concat([leading, original], ignore_index=True)
            .sort_values(["stock_code", "trade_date"], kind="mergesort")
            .reset_index(drop=True)
        )
        unchanged = combined.loc[combined["trade_date"] >= "2021-01-01"].reset_index(drop=True)
        pd.testing.assert_frame_equal(original.reset_index(drop=True), unchanged, check_exact=True)
        if combined.duplicated(["stock_code", "trade_date"]).any():
            raise ValueError("duplicate extension keys")
        destination = root / "data" / f"formal_{label}_64_extended"
        destination.mkdir(parents=True, exist_ok=True)
        combined.to_parquet(destination / "stock_daily.parquet", index=False)
        for filename in ("stock_basic.csv", "trade_calendar.csv", "999999.SH.csv"):
            shutil.copyfile(original_dir / filename, destination / filename)
        manifest = read_json(original_dir / "stock_daily.manifest.json")
        manifest.update(
            {
                "created_at_utc": utc_now(),
                "output": str((destination / "stock_daily.parquet").resolve()),
                "file_sha256": sha256_file(destination / "stock_daily.parquet"),
                "rows": len(combined),
                "min_trade_date": combined["trade_date"].min().strftime("%Y-%m-%d"),
                "source_config": {
                    "base_input_sha256": sha256_file(original_dir / "stock_daily.parquet"),
                    "warmup_begin": "20201201",
                    "price_anchor": "first observed 2021 factor retained",
                    "original_rows_unchanged_exact": True,
                    "warmup_factor_files": identities if label == "primary" else {},
                },
            }
        )
        for key in ("dataset_id", "canonical_manifest_sha256", "semantic_fingerprint", "source_config_hash"):
            manifest.pop(key, None)
        manifest.update(_offline_manifest_identity(manifest))
        write_json_new(destination / "stock_daily.manifest.json", manifest)
        outputs[label] = {
            "directory": str(destination.resolve()),
            "price_sha256": manifest["file_sha256"],
            "manifest_sha256": sha256_file(destination / "stock_daily.manifest.json"),
            "base_price_sha256": sha256_file(original_dir / "stock_daily.parquet"),
            "added_rows": len(leading),
            "original_rows_unchanged_exact": True,
        }
    amendment = {
        "schema_version": 1,
        "amendment_id": "warmup_coverage_01",
        "base_protocol_sha256": content_hash(protocol),
        "created_at_utc": utc_now(),
        "reason": "The production offset is 250 trading days; the first scenario requests December 2020, before the original 2021-01-01 input boundary. This preflight correction was identified before any formal outcome evaluation.",
        "evaluation_dates_unchanged": True,
        "universe_unchanged": True,
        "targets_unchanged": True,
        "execution_settings_unchanged": True,
        "generation_and_judgment_text_unchanged": True,
        "formal_outcomes_exist": False,
        "inputs": outputs,
    }
    write_json_new(amendment_path, amendment)
    print(
        json.dumps(
            {"amendment": amendment["amendment_id"], "sha256": sha256_file(amendment_path), "inputs": outputs},
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
