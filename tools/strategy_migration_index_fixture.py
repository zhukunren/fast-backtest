"""Fetch and freeze real index timing inputs for offline S8 diagnostics."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

from data.akshare_source import read_index_daily_from_akshare


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def freeze_index_inputs(output_dir: Path, *, codes: tuple[str, ...], start: str, end: str) -> dict[str, Any]:
    output_dir = output_dir.resolve()
    prices = output_dir / "prices"
    prices.mkdir(parents=True, exist_ok=True)
    records: list[dict[str, Any]] = []
    for code in sorted(set(codes), key=str.casefold):
        frame = read_index_daily_from_akshare(
            code,
            start_date=start,
            end_date=end,
            columns=["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
        )
        if frame.empty or frame["close"].isna().any():
            raise ValueError(f"index input incomplete: {code}")
        path = prices / f"{code}.csv"
        out = frame.copy()
        out["trade_date"] = out["trade_date"].dt.strftime("%Y%m%d")
        out.to_csv(path, index=False)
        records.append({
            "code": code,
            "path": path.relative_to(output_dir).as_posix(),
            "sha256": _sha256(path),
            "rows": int(len(out)),
        })
    manifest = {
        "schema_version": 1,
        "kind": "strategy_migration_index_fixture",
        "provider": "akshare",
        "window": {"start": start, "end": end},
        "codes": [item["code"] for item in records],
        "files": records,
    }
    manifest["manifest_sha256"] = hashlib.sha256(
        json.dumps(manifest, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    (output_dir / "index_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=True, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Freeze real index timing inputs for S8 diagnostics.")
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--codes", required=True, help="Comma-separated index codes.")
    parser.add_argument("--start", default="20250102")
    parser.add_argument("--end", default="20250331")
    args = parser.parse_args(argv)
    try:
        codes = tuple(item.strip().upper() for item in args.codes.split(",") if item.strip())
        manifest = freeze_index_inputs(args.output_dir, codes=codes, start=args.start, end=args.end)
        print(json.dumps({"codes": manifest["codes"], "manifest_sha256": manifest["manifest_sha256"]}, ensure_ascii=True))
        return 0
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=True))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["freeze_index_inputs", "main"]
