"""Freeze current committed source and a small, non-outcome-selected pilot input."""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.paper_q2_study.common import read_json, sha256_file, utc_now, write_json_new


def git(*args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True, encoding="utf-8").strip()


def freeze_source(output: Path) -> dict[str, object]:
    head = git("rev-parse", "HEAD")
    source = output / "software" / head
    archive = output / "software" / f"{head}.zip"
    marker = source / "paper_source_identity.json"
    if marker.is_file():
        identity = read_json(marker)
        if identity["git_head"] != head:
            raise ValueError("source identity changed")
        return identity
    archive.parent.mkdir(parents=True, exist_ok=True)
    if not archive.is_file():
        subprocess.run(["git", "archive", "--format=zip", f"--output={archive}", head], cwd=ROOT, check=True)
    source.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as zipped:
        for name in sorted(zipped.namelist(), key=str.casefold):
            resolved = (source / name).resolve()
            if not resolved.is_relative_to(source.resolve()):
                raise ValueError("archive member escapes source root")
            zipped.extract(name, source)
    identity = {
        "schema_version": 1,
        "created_at_utc": utc_now(),
        "git_head": head,
        "archive_sha256": sha256_file(archive),
        "source_root": str(source.resolve()),
        "workspace_changes_excluded": git("status", "--short").splitlines(),
        "boundary": "Committed current core; other uncommitted strategies and new research tooling are excluded.",
    }
    write_json_new(marker, identity)
    return identity


def freeze_pilot_data(
    output: Path, *, n_stocks: int, data_start: str = "20190101", data_end: str = "20211231", label: str = "pilot_8"
) -> dict[str, object]:
    import pandas as pd
    import psutil
    import pyarrow.parquet as pq

    original_source_dir = ROOT / "data" / "panel_cache"
    original_price = original_source_dir / "stock_daily.parquet"
    source_manifest_bytes = original_price.with_suffix(".manifest.json").read_bytes()
    source_manifest = json.loads(source_manifest_bytes)
    destination = output / "data" / label
    audit_path = destination / "input_audit.json"
    if audit_path.is_file():
        audit = read_json(audit_path)
        if sha256_file(destination / "stock_daily.parquet") != audit["subset_sha256"]:
            raise ValueError("frozen pilot data were modified")
        return audit
    if psutil.virtual_memory().available < 768 * 1024**2:
        raise RuntimeError("less than 768 MiB available; refusing data materialization")
    source_dir = output / "data" / "parent_inputs" / source_manifest["file_sha256"]
    source_dir.mkdir(parents=True, exist_ok=True)
    expected = {
        "stock_daily.parquet": source_manifest["file_sha256"],
        "stock_basic.csv": source_manifest["sidecars"]["stock_basic"]["file_sha256"],
        "trade_calendar.csv": source_manifest["sidecars"]["trade_calendar"]["file_sha256"],
    }
    for filename in sorted(expected, key=str.casefold):
        target = source_dir / filename
        if not target.exists():
            with (original_source_dir / filename).open("rb") as incoming, target.open("xb") as copied:
                shutil.copyfileobj(incoming, copied, length=1024 * 1024)
        if sha256_file(target) != expected[filename]:
            raise ValueError(f"source changed during freeze or frozen parent was modified: {filename}")
    parent_manifest = source_dir / "stock_daily.manifest.json"
    if not parent_manifest.exists():
        with parent_manifest.open("xb") as handle:
            handle.write(source_manifest_bytes)
    price_path = source_dir / "stock_daily.parquet"
    basic = pd.read_csv(source_dir / "stock_basic.csv", dtype=str).fillna("")
    eligible = basic.loc[
        basic["ts_code"].str.startswith(("300", "301", "688")) & (basic["list_date"] <= "20200101"), "ts_code"
    ].tolist()
    ordered = sorted(
        eligible, key=lambda code: (hashlib.sha256(("q2-pilot-20261028:" + code).encode()).hexdigest(), code)
    )
    codes = sorted(ordered[:n_stocks], key=str.casefold)
    if len(codes) != n_stocks:
        raise ValueError("not enough eligible pilot stocks")
    parquet = pq.ParquetFile(price_path)
    index = parquet.schema_arrow.names.index("stock_code")
    groups = []
    for row_group in range(parquet.metadata.num_row_groups):
        stats = parquet.metadata.row_group(row_group).column(index).statistics
        if stats is None:
            raise ValueError("missing stock row-group statistics")
        if any(str(stats.min) <= code <= str(stats.max) for code in codes):
            groups.append(row_group)
    frame = parquet.read_row_groups(groups, use_threads=False).to_pandas()
    frame["trade_date"] = pd.to_datetime(frame["trade_date"])
    frame = (
        frame.loc[
            frame["stock_code"].isin(codes)
            & frame["trade_date"].between(pd.Timestamp(data_start), pd.Timestamp(data_end))
        ]
        .sort_values(["stock_code", "trade_date"], kind="mergesort")
        .reset_index(drop=True)
    )
    if frame.empty or frame.duplicated(["stock_code", "trade_date"]).any():
        raise ValueError("empty or duplicate-key pilot input")
    values = frame[["open", "high", "low", "close", "volume", "amount"]]
    bad = (
        values.isna().any(axis=1)
        | (values[["open", "high", "low", "close"]] <= 0).any(axis=1)
        | (frame["high"] < frame[["open", "close", "low"]].max(axis=1))
        | (frame["low"] > frame[["open", "close", "high"]].min(axis=1))
        | (frame["volume"] < 0)
    )
    if bool(bad.any()):
        raise ValueError(f"pilot OHLCV invariants fail on {int(bad.sum())} rows")
    destination.mkdir(parents=True, exist_ok=True)
    subset = destination / "stock_daily.parquet"
    frame.to_parquet(subset, index=False)
    basic.loc[basic["ts_code"].isin(codes)].sort_values("ts_code").to_csv(destination / "stock_basic.csv", index=False)
    shutil.copyfile(source_dir / "trade_calendar.csv", destination / "trade_calendar.csv")
    benchmark = frame.loc[frame["stock_code"] == codes[0]].copy()
    benchmark["stock_code"] = "000300.SH"
    benchmark.to_csv(destination / "000300.SH.csv", index=False)
    from app.offline_smoke_service import _offline_manifest_identity

    manifest = {
        "schema_version": 3,
        "format": "parquet",
        "created_at_utc": utc_now(),
        "dataset_type": "daily_a_share_price_panel",
        "source": "current_q2_pilot_static_subset",
        "source_table": "local_price_panel",
        "source_db": "offline",
        "source_config": {
            "source": "local_price_panel",
            "parent_dataset_id": source_manifest["dataset_id"],
            "codes": codes,
            "start": data_start,
            "end": data_end,
        },
        "output": str(subset.resolve()),
        "file_sha256": sha256_file(subset),
        "rows": len(frame),
        "stocks": len(codes),
        "columns": list(frame.columns),
        "duplicate_keys": 0,
        "min_trade_date": frame["trade_date"].min().strftime("%Y-%m-%d"),
        "max_trade_date": frame["trade_date"].max().strftime("%Y-%m-%d"),
        "sidecars": {
            name: {"file": f"{name}.csv", "file_sha256": sha256_file(destination / f"{name}.csv")}
            for name in ("stock_basic", "trade_calendar")
        },
    }
    manifest.update(_offline_manifest_identity(manifest))
    write_json_new(subset.with_suffix(".manifest.json"), manifest)
    audit = {
        "schema_version": 1,
        "role": "pilot",
        "created_at_utc": utc_now(),
        "source_dataset_id": source_manifest["dataset_id"],
        "source_manifest_sha256": sha256_file(price_path.with_suffix(".manifest.json")),
        "source_declared_price_sha256": source_manifest["file_sha256"],
        "source_price_sha256_verified_this_run": True,
        "frozen_parent_directory": str(source_dir.resolve()),
        "subset_sha256": sha256_file(subset),
        "rows": len(frame),
        "stocks": codes,
        "date_min": manifest["min_trade_date"],
        "date_max": manifest["max_trade_date"],
        "selection": "SHA-256 order among current basic-table 300/301/688 stocks listed by 2020-01-01; selection does not use returns",
        "price_adjustment": source_manifest.get("price_adjustment"),
        "pit_eligible": False,
        "external_benchmark": "First sampled stock copied under 000300.SH solely to suppress network display lookup; not an index and never an excess-return benchmark",
        "limitations": [
            "Current static stock list; survival/listing-state bias is not removed",
            "Corporate-action adjustment was not independently reconstructed",
            "Historical study input, not an unseen holdout",
            "Pilot only; no confirmatory market conclusions",
        ],
        "environment": {
            "python": sys.version,
            "platform": platform.platform(),
            "pandas": pd.__version__,
            "available_memory_bytes": psutil.virtual_memory().available,
        },
    }
    write_json_new(audit_path, audit)
    return audit


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=ROOT / "output" / "paper_q2_20261028")
    parser.add_argument("--pilot-stocks", type=int, default=8)
    parser.add_argument("--data-start", default="20190101")
    parser.add_argument("--data-end", default="20211231")
    parser.add_argument("--label", default="pilot_8")
    args = parser.parse_args()
    source = freeze_source(args.output.resolve())
    if not args.label.isidentifier():
        parser.error("--label must be a simple identifier")
    data = freeze_pilot_data(
        args.output.resolve(),
        n_stocks=args.pilot_stocks,
        data_start=args.data_start,
        data_end=args.data_end,
        label=args.label,
    )
    print(json.dumps({"source": source, "pilot_input": data}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
