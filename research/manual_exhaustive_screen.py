from __future__ import annotations

import argparse
import csv
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from core.runtime_layout import get_research_runs_root
from strategies.layout import get_family_root


PROJECT_ROOT = Path(__file__).resolve().parents[1]
RESEARCH_ROOT = PROJECT_ROOT / "research"
RESEARCH_RUNS_ROOT = get_research_runs_root(repo_root=PROJECT_ROOT)
PYC_ROOT = get_family_root("generated", repo_root=PROJECT_ROOT) / "__pycache__"
OUTPUT_ROOT = RESEARCH_RUNS_ROOT / "manual_remaining_fullscan_20230101_20251231"
INITIAL_SUMMARIES = [
    RESEARCH_RUNS_ROOT / "manual_selective_batch1_20230101_20251231" / "summary_recovered.csv",
    RESEARCH_RUNS_ROOT / "manual_top6_probe_20230101_20251231" / "summary.csv",
    RESEARCH_RUNS_ROOT / "manual_selective_batch2_top6_20230101_20251231" / "summary.csv",
]


def load_manual_names() -> list[str]:
    names = []
    for path in sorted(PYC_ROOT.glob("manual_*.pyc"), key=lambda p: p.name.casefold()):
        names.append(path.stem.split(".cpython-312")[0])
    return names


def load_initial_seen() -> set[str]:
    seen: set[str] = set()
    for path in INITIAL_SUMMARIES:
        if not path.exists():
            continue
        with path.open("r", encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                name = str(row.get("name", "")).strip()
                if name.startswith("manual_"):
                    seen.add(name)
    return seen


def load_existing_rows(summary_path: Path) -> dict[str, dict[str, object]]:
    rows: dict[str, dict[str, object]] = {}
    if not summary_path.exists():
        return rows
    with summary_path.open("r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            name = str(row.get("name", "")).strip()
            if not name:
                continue
            rows[name] = dict(row)
    return rows


def write_summary(summary_path: Path, rows: dict[str, dict[str, object]]) -> None:
    ordered = [rows[k] for k in sorted(rows, key=str.casefold)]
    if not ordered:
        return
    fieldnames = [
        "name",
        "status",
        "cum_return",
        "max_drawdown",
        "win_rate",
        "slots",
        "run_meta_path",
        "returncode",
        "batch_tag",
    ]
    with summary_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(ordered)


def build_target_modules(*, offset: int, limit: int | None) -> list[str]:
    all_names = load_manual_names()
    initial_seen = load_initial_seen()
    target_all = [name for name in all_names if name not in initial_seen]
    if offset < 0:
        offset = 0
    if limit is None:
        return target_all[offset:]
    return target_all[offset : offset + limit]


def run_one(
    name: str,
    *,
    batch_tag: str,
    start_time: str,
    end_time: str,
    offset_days: int,
    n_jobs: int,
    timeout_sec: int,
) -> dict[str, object]:
    run_dir = OUTPUT_ROOT / name
    signal_dir = run_dir / "signal_data"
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
            "SP_PORTFOLIO_J": "1",
            "SP_PORTFOLIO_I": "6",
            "SP_ALIAS": name,
            "SP_SOURCE_PATH": str(PYC_ROOT / f"{name}.cpython-312.pyc"),
            "SIGNAL_DATA_DIR": str(signal_dir),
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
        (run_dir / "stdout.txt").write_text(proc.stdout or "", encoding="utf-8")
        (run_dir / "stderr.txt").write_text(proc.stderr or "", encoding="utf-8")
        return {
            "name": name,
            "status": "missing_run_meta",
            "cum_return": "",
            "max_drawdown": "",
            "win_rate": "",
            "slots": 6,
            "run_meta_path": "",
            "returncode": proc.returncode,
            "batch_tag": batch_tag,
        }
    meta = json.loads(meta_files[-1].read_text(encoding="utf-8"))
    result = meta.get("result", {}) or {}
    return {
        "name": name,
        "status": meta.get("extra", {}).get("status", ""),
        "cum_return": result.get("cum_return", ""),
        "max_drawdown": result.get("max_drawdown", ""),
        "win_rate": result.get("actual_segment_win_rate", ""),
        "slots": 6,
        "run_meta_path": str(meta_files[-1]),
        "returncode": proc.returncode,
        "batch_tag": batch_tag,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--limit", type=int, default=36)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--n-jobs", type=int, default=4)
    parser.add_argument("--timeout-sec", type=int, default=1200)
    parser.add_argument("--start-time", default="20230101")
    parser.add_argument("--end-time", default="20251231")
    parser.add_argument("--offset-days", type=int, default=250)
    parser.add_argument("--batch-tag", default="")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)

    target_modules = build_target_modules(offset=args.offset, limit=args.limit)
    if not target_modules:
        print("NO_TARGETS")
        return

    batch_tag = args.batch_tag or f"off{args.offset}_lim{len(target_modules)}"
    print(f"BATCH {batch_tag} COUNT {len(target_modules)}")

    summary_path = OUTPUT_ROOT / "summary.csv"
    aggregate_rows = load_existing_rows(summary_path)
    batch_rows: dict[str, dict[str, object]] = {}

    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        futures = {
            executor.submit(
                run_one,
                name,
                batch_tag=batch_tag,
                start_time=args.start_time,
                end_time=args.end_time,
                offset_days=args.offset_days,
                n_jobs=args.n_jobs,
                timeout_sec=args.timeout_sec,
            ): name
            for name in target_modules
        }
        for idx, future in enumerate(as_completed(futures), 1):
            row = future.result()
            name = str(row["name"])
            aggregate_rows[name] = row
            batch_rows[name] = row
            cum = row["cum_return"]
            mdd = row["max_drawdown"]
            win = row["win_rate"]
            print(f"[{idx}/{len(target_modules)}] {name}\t{cum}\t{mdd}\t{win}\t{row['status']}")
            write_summary(summary_path, aggregate_rows)

    batch_summary_path = OUTPUT_ROOT / f"summary_{batch_tag}.csv"
    write_summary(batch_summary_path, batch_rows)

    def _metric_value(v: object, default: float) -> float:
        try:
            return float(v)
        except Exception:
            return default

    ordered = sorted(
        batch_rows.values(),
        key=lambda r: (
            _metric_value(r.get("cum_return"), -999.0),
            -_metric_value(r.get("max_drawdown"), 999.0),
            _metric_value(r.get("win_rate"), -999.0),
        ),
        reverse=True,
    )
    print(f"SUMMARY {batch_summary_path}")
    for row in ordered[:20]:
        print(
            f"{row['name']}\t{row['cum_return']}\t{row['max_drawdown']}\t"
            f"{row['win_rate']}\t{row['status']}"
        )


if __name__ == "__main__":
    main()

