"""Prewarm and verify the Parquet L2 price cache."""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.dataframe_schema import normalize_price_frame
from core.caching.price_data_cache import PriceDataCache
from core.caching.price_l2 import PriceParquetL2Cache, default_price_l2_cache_dir
from core.caching.price_frame import normalize_price_cache_code


def _read_codes_file(path: Path) -> list[str]:
    payload = path.read_text(encoding="utf-8")
    codes = [part.strip() for line in payload.splitlines() for part in line.split(",")]
    return [code for code in codes if code]


def _discover_codes(stock_data_dir: Path, *, limit: int) -> list[str]:
    if not stock_data_dir.exists() or not stock_data_dir.is_dir():
        return []
    scan_dir = stock_data_dir / "prices" if (stock_data_dir / "prices").is_dir() else stock_data_dir
    codes: list[str] = []
    for name in sorted(os.listdir(scan_dir), key=str.casefold):
        if name.casefold().endswith("_data.csv"):
            codes.append(name[: -len("_data.csv")])
        elif name.casefold().endswith(".csv"):
            codes.append(name[: -len(".csv")])
        else:
            continue
        if limit > 0 and len(codes) >= limit:
            break
    return codes


def _build_cfg(*, stock_data_dir: Path, data_root: Path):
    return SimpleNamespace(paths=SimpleNamespace(stock_data=stock_data_dir, data_root=data_root))


def _source_csv_path(stock_data_dir: Path, stock_code: str) -> Path:
    code = normalize_price_cache_code(stock_code)
    candidates = [
        stock_data_dir / f"{code}_data.csv",
        stock_data_dir / f"{code}.csv",
        stock_data_dir / "prices" / f"{code}.csv",
        stock_data_dir / "prices" / f"{code.replace('.', '_')}.csv",
    ]
    for path in candidates:
        if path.exists():
            return path
    return candidates[0]


def _materialized_stock_data_dir(stock_data_dir: Path, l2_cache: PriceParquetL2Cache) -> Path:
    if (stock_data_dir / "prices").is_dir():
        out_dir = l2_cache.root.parent / "_materialized_stock_data_csv"
        out_dir.mkdir(parents=True, exist_ok=True)
        return out_dir
    return stock_data_dir


def prewarm_price_l2_cache(
    *,
    stock_data_dir: Path,
    l2_dir: Path | None = None,
    codes: list[str] | None = None,
    limit: int = 0,
    verify: bool = True,
) -> dict[str, Any]:
    seed_cfg = _build_cfg(stock_data_dir=stock_data_dir, data_root=stock_data_dir.parent)
    l2_cache = PriceParquetL2Cache(l2_dir or default_price_l2_cache_dir(seed_cfg))
    materialized_stock_data_dir = _materialized_stock_data_dir(stock_data_dir, l2_cache)
    cfg = _build_cfg(stock_data_dir=materialized_stock_data_dir, data_root=materialized_stock_data_dir.parent)
    selected_codes = list(codes or _discover_codes(stock_data_dir, limit=limit))
    if limit > 0:
        selected_codes = selected_codes[:limit]

    rows: list[dict[str, Any]] = []
    ok_count = 0
    for code in selected_codes:
        source_path = _source_csv_path(stock_data_dir, code)
        row: dict[str, Any] = {"stock_code": code, "source_csv": str(source_path)}
        try:
            raw_df = pd.read_csv(source_path)
            if "direction" not in raw_df.columns:
                raw_df["direction"] = ""
            if "trade_date" in raw_df.columns:
                raw_df["trade_date"] = raw_df["trade_date"].astype(str).str.strip()
            normalized = normalize_price_frame(raw_df, stock_code=code, source=str(source_path))
            materialized_csv = materialized_stock_data_dir / f"{normalize_price_cache_code(code)}_data.csv"
            if materialized_csv.resolve() != source_path.resolve():
                normalized.to_csv(materialized_csv, index=False)
            parquet_path = l2_cache.write(code, normalized, source_csv_path=source_path)
            row["parquet_path"] = str(parquet_path)
            row["rows"] = int(len(normalized))
            if verify:
                cache = PriceDataCache(
                    cfg=cfg,
                    l2_cache=l2_cache,
                    use_l2_cache=True,
                    write_l2_cache=False,
                )
                restored = cache.get(code)
                row["verified_rows"] = int(len(restored)) if restored is not None else 0
                row["verified"] = row["verified_rows"] == row["rows"]
            else:
                row["verified"] = True
            if row["verified"]:
                ok_count += 1
        except Exception as exc:
            row["verified"] = False
            row["error"] = str(exc)
            row["error_type"] = type(exc).__name__
        rows.append(row)

    return {
        "ok": ok_count == len(selected_codes) and bool(selected_codes),
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "stock_data_dir": str(stock_data_dir),
        "l2_dir": str(l2_cache.root),
        "requested_count": len(selected_codes),
        "ok_count": ok_count,
        "failed_count": len(selected_codes) - ok_count,
        "items": rows,
    }


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True), encoding="utf-8")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="预热并验证 Parquet L2 行情缓存。")
    parser.add_argument("--stock-data-dir", default="", help="包含 *_data.csv 的目录。")
    parser.add_argument("--l2-dir", default="", help="Parquet L2 缓存目录；默认按 cfg 推导。")
    parser.add_argument("--code", action="append", default=[], help="指定股票代码；可重复。")
    parser.add_argument("--codes-file", default="", help="逗号或换行分隔的股票代码文件。")
    parser.add_argument("--limit", type=int, default=0, help="自动发现时最多处理多少只；0 表示不限。")
    parser.add_argument("--no-verify", action="store_true", help="只写入，不用 PriceDataCache 再读回验证。")
    parser.add_argument("--json-out", default="", help="可选：写出 JSON 报告。")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    stock_data_dir = Path(args.stock_data_dir or os.environ.get("STOCK_DATA_DIR") or ROOT / "output" / "pipeline" / "stock_data")
    codes = list(args.code or [])
    if args.codes_file:
        codes.extend(_read_codes_file(Path(args.codes_file)))
    payload = prewarm_price_l2_cache(
        stock_data_dir=stock_data_dir,
        l2_dir=Path(args.l2_dir) if args.l2_dir else None,
        codes=codes or None,
        limit=int(args.limit or 0),
        verify=not bool(args.no_verify),
    )
    if args.json_out:
        _write_json(Path(args.json_out), payload)
    if payload["ok"]:
        print(
            f"[OK] prewarm_price_l2_cache ok={payload['ok_count']} "
            f"l2_dir={payload['l2_dir']}"
        )
        return 0
    print(
        f"[FAIL] prewarm_price_l2_cache ok={payload['ok_count']} "
        f"failed={payload['failed_count']} requested={payload['requested_count']}"
    )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
