from __future__ import annotations

import argparse
import csv
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path


PROJECT_ROOT = Path(r"D:\项目\急速回测_重构版")
RESEARCH_ROOT = PROJECT_ROOT / "research"


def parse_case(text: str) -> tuple[str, str]:
    alias, sep, path = str(text).partition("=")
    alias = alias.strip()
    path = path.strip()
    if sep != "=" or not alias or not path:
        raise argparse.ArgumentTypeError(f"invalid --case value: {text!r}")
    return alias, path


def write_summary(summary_path: Path, rows: list[dict[str, object]]) -> None:
    ordered = sorted(rows, key=lambda row: str(row["name"]).casefold())
    fieldnames = [
        "name",
        "status",
        "cum_return",
        "max_drawdown",
        "win_rate",
        "slots",
        "source_path",
        "run_meta_path",
        "returncode",
        "batch_tag",
    ]
    with summary_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(ordered)


def run_one(
    *,
    alias: str,
    source_path: str,
    output_root: Path,
    start_time: str,
    end_time: str,
    offset_days: int,
    portfolio_num_j: int,
    portfolio_num_i: int,
    n_jobs: int,
    timeout_sec: int,
    batch_tag: str,
) -> dict[str, object]:
    run_dir = output_root / alias
    env = os.environ.copy()
    env.update(
        {
            "STRATEGY_MODULE": "research.dynamic_strategy_proxy",
            "FAST_PIPELINE": "1",
            "RUN_QUIET": "1",
            "PLOT_NET_VALUE": "0",
            "COMPUTE_METRICS": "0",
            "BUILD_TOPN_TRADE_SEGMENTS_REPORT": "0",
            "PROFILE_TIMING": "0",
            "CLEAR_OUTPUTS": "1",
            "START_TIME": start_time,
            "END_TIME": end_time,
            "OFFSET_DAYS": str(offset_days),
            "SP_PORTFOLIO_J": str(portfolio_num_j),
            "SP_PORTFOLIO_I": str(portfolio_num_i),
            "SP_ALIAS": alias,
            "SP_SOURCE_PATH": str(Path(source_path)),
            "SIGNAL_DATA_DIR": str(run_dir / "signal_data"),
            "STOCK_DATA_DIR": str(run_dir / "stock_data"),
            "TRADE_DATA_DIR": str(run_dir / "trade_data"),
            "RETURN_DATE_DIR": str(run_dir / "return_date"),
            "RETURN_DATE_WITH_RETURNS_DIR": str(run_dir / "return_date_with_returns"),
            "NET_VALUE_UNIQUE_DATE_DIR": str(run_dir / "net_value_unique_date"),
            "N_JOBS": str(n_jobs),
        }
    )
    proc = subprocess.run(
        [sys.executable, "main.py"],
        cwd=str(PROJECT_ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout_sec,
    )
    meta_dir = run_dir / "run_meta"
    meta_files = sorted(meta_dir.glob("*.json"), key=lambda p: p.stat().st_mtime)
    if not meta_files:
        return {
            "name": alias,
            "status": "missing_run_meta",
            "cum_return": "",
            "max_drawdown": "",
            "win_rate": "",
            "slots": portfolio_num_j * portfolio_num_i,
            "source_path": str(source_path),
            "run_meta_path": "",
            "returncode": proc.returncode,
            "batch_tag": batch_tag,
        }
    meta = json.loads(meta_files[-1].read_text(encoding="utf-8"))
    result = meta.get("result", {}) or {}
    return {
        "name": alias,
        "status": meta.get("extra", {}).get("status", ""),
        "cum_return": result.get("cum_return", ""),
        "max_drawdown": result.get("max_drawdown", ""),
        "win_rate": result.get("actual_segment_win_rate", ""),
        "slots": portfolio_num_j * portfolio_num_i,
        "source_path": str(source_path),
        "run_meta_path": str(meta_files[-1]),
        "returncode": proc.returncode,
        "batch_tag": batch_tag,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--case", action="append", type=parse_case, required=True)
    parser.add_argument("--output-root", required=True)
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--n-jobs", type=int, default=4)
    parser.add_argument("--timeout-sec", type=int, default=1200)
    parser.add_argument("--start-time", default="20230101")
    parser.add_argument("--end-time", default="20251231")
    parser.add_argument("--offset-days", type=int, default=250)
    parser.add_argument("--portfolio-num-j", type=int, default=1)
    parser.add_argument("--portfolio-num-i", type=int, default=6)
    parser.add_argument("--batch-tag", default="")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    output_root = Path(args.output_root)
    output_root.mkdir(parents=True, exist_ok=True)
    cases = sorted(args.case, key=lambda item: item[0].casefold())
    batch_tag = args.batch_tag or "default"
    rows: list[dict[str, object]] = []
    summary_path = output_root / "summary.csv"

    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        futures = {
            executor.submit(
                run_one,
                alias=alias,
                source_path=source_path,
                output_root=output_root,
                start_time=args.start_time,
                end_time=args.end_time,
                offset_days=args.offset_days,
                portfolio_num_j=args.portfolio_num_j,
                portfolio_num_i=args.portfolio_num_i,
                n_jobs=args.n_jobs,
                timeout_sec=args.timeout_sec,
                batch_tag=batch_tag,
            ): alias
            for alias, source_path in cases
        }
        for idx, future in enumerate(as_completed(futures), 1):
            row = future.result()
            rows.append(row)
            print(
                f"[{idx}/{len(cases)}] {row['name']}\t{row['cum_return']}\t"
                f"{row['max_drawdown']}\t{row['win_rate']}\t{row['status']}"
            )
            write_summary(summary_path, rows)

    print(f"SUMMARY {summary_path}")


if __name__ == "__main__":
    main()

