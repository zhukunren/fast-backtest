"""Small local hot-path timing checks for core price-frame operations."""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path
from statistics import median
from typing import Callable

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.dataframe_schema import normalize_price_frame
from core.price_frame_cache import slice_price_frame_by_date
from core.shared_price_cache import SharedPriceFrameCache

DEFAULT_CASES = ("price_normalize", "price_slice", "shared_slice")


def _build_price_frame(*, rows: int, code: str = "AAA.SZ", include_direction: bool = True) -> pd.DataFrame:
    dates = pd.bdate_range("2024-01-02", periods=max(int(rows), 1))
    payload: dict[str, object] = {
        "trade_date": dates,
        "stock_code": [code] * len(dates),
        "open": [10.0 + (idx % 17) * 0.01 for idx in range(len(dates))],
        "high": [10.5 + (idx % 17) * 0.01 for idx in range(len(dates))],
        "low": [9.5 + (idx % 17) * 0.01 for idx in range(len(dates))],
        "close": [10.2 + (idx % 17) * 0.01 for idx in range(len(dates))],
        "volume": [1000.0 + idx for idx in range(len(dates))],
    }
    if include_direction:
        payload["direction"] = [""] * len(dates)
    return pd.DataFrame(payload)


def _time_call(fn: Callable[[], object], *, repeat: int) -> dict[str, object]:
    samples: list[float] = []
    last_result: object = None
    for _ in range(max(int(repeat), 1)):
        started = time.perf_counter()
        last_result = fn()
        samples.append((time.perf_counter() - started) * 1000.0)
    return {
        "elapsed_ms": float(median(samples)),
        "samples_ms": [round(value, 6) for value in samples],
        "result_rows": int(len(last_result)) if hasattr(last_result, "__len__") else None,
    }


def run_hotpath_cases(*, cases: tuple[str, ...], rows: int, repeat: int) -> dict[str, object]:
    base = _build_price_frame(rows=rows)
    normalized = normalize_price_frame(base, stock_code="AAA.SZ", source="hotpath_smoke_seed")
    results: dict[str, object] = {}
    shared_cache: SharedPriceFrameCache | None = None
    try:
        for case in cases:
            if case == "price_normalize":
                results[case] = _time_call(
                    lambda: normalize_price_frame(
                        base.copy(),
                        stock_code="AAA.SZ",
                        source="hotpath_smoke",
                    ),
                    repeat=repeat,
                )
            elif case == "price_slice":
                results[case] = _time_call(
                    lambda: slice_price_frame_by_date(
                        normalized,
                        stock_code="AAA.SZ",
                        start_date="20240115",
                        end_date="20240215",
                    ),
                    repeat=repeat,
                )
            elif case == "shared_slice":
                if shared_cache is None:
                    shared_cache = SharedPriceFrameCache.from_frames({"AAA.SZ": normalized})
                results[case] = _time_call(
                    lambda: shared_cache.slice_df("AAA.SZ", "20240115", "20240215"),
                    repeat=repeat,
                )
            else:
                raise ValueError(f"unsupported hotpath case: {case!r}")
    finally:
        if shared_cache is not None:
            shared_cache.cleanup()
    return {
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "rows": int(rows),
        "repeat": max(int(repeat), 1),
        "cases": results,
    }


def _parse_cases(raw: str) -> tuple[str, ...]:
    normalized = str(raw or "all").strip().lower()
    if normalized == "all":
        return DEFAULT_CASES
    cases = tuple(item for item in (part.strip() for part in normalized.split(",")) if item)
    return cases or DEFAULT_CASES


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="运行本地核心 hot-path smoke timing。")
    parser.add_argument("--case", default="all", help="逗号分隔 case；默认 all。")
    parser.add_argument("--rows", type=int, default=5000, help="生成的本地价格行数。")
    parser.add_argument("--repeat", type=int, default=5, help="每个 case 重复次数，记录中位数。")
    parser.add_argument("--max-ms", type=float, default=0.0, help="可选：任一 case 超过该中位数则失败。")
    parser.add_argument("--json-out", default="", help="可选：写出 JSON 报告。")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    payload = run_hotpath_cases(
        cases=_parse_cases(args.case),
        rows=max(int(args.rows), 1),
        repeat=max(int(args.repeat), 1),
    )
    if args.json_out:
        out_path = Path(args.json_out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True))
    max_ms = float(args.max_ms or 0.0)
    if max_ms > 0:
        slow = {
            name: result
            for name, result in payload["cases"].items()
            if isinstance(result, dict) and float(result.get("elapsed_ms") or 0.0) > max_ms
        }
        if slow:
            print(f"[FAIL] hotpath case exceeded max_ms={max_ms}: {sorted(slow)}")
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
