from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def _run(cmd: list[str], *, env: dict | None = None) -> tuple[int, float]:
    t0 = time.perf_counter()
    result = subprocess.run(cmd, cwd=str(ROOT), env=env)
    elapsed = time.perf_counter() - t0
    return result.returncode, elapsed


def _load_json(path: Path) -> dict | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _default_profile_command(*, profile_json_path: Path) -> list[str]:
    return [
        sys.executable,
        "tools/profile_backtest.py",
        "--case",
        "offline_smoke",
        "--json-out",
        str(profile_json_path),
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description="Performance smoke test with baseline comparison.")
    parser.add_argument(
        "--baseline",
        default=str(ROOT / "tools" / "perf_baseline.json"),
        help="Baseline JSON path.",
    )
    parser.add_argument(
        "--update-baseline",
        action="store_true",
        help="Update baseline with current run.",
    )
    parser.add_argument(
        "--tolerance-pct",
        type=float,
        default=float(os.environ.get("PERF_TOLERANCE_PCT", "20") or "20"),
        help="Allowed regression percentage vs baseline.",
    )
    parser.add_argument(
        "--cmd",
        nargs="+",
        default=None,
        help="Optional custom command to run for perf smoke.",
    )
    args = parser.parse_args()

    env = os.environ.copy()
    run_id = datetime.now().strftime("%Y%m%d_%H%M%S")
    perf_tmp_root = ROOT / "output" / "tools" / "perf_smoke" / "_tmp"
    perf_tmp_root.mkdir(parents=True, exist_ok=True)
    profile_json_path = perf_tmp_root / f"profile_{run_id}.json"
    env.setdefault("OFFLINE_SMOKE_TMP_ROOT", str(perf_tmp_root))
    env.setdefault("RUN_QUIET", "1")
    env.setdefault("PROFILE_TIMING", "0")
    cmd = list(args.cmd) if args.cmd else _default_profile_command(profile_json_path=profile_json_path)
    rc, elapsed = _run(cmd, env=env)
    if rc != 0:
        print(f"[FAIL] command failed: {' '.join(cmd)}")
        return rc

    profile_payload = _load_json(profile_json_path)

    record = {
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "command": cmd,
        "elapsed_sec": elapsed,
        "python": sys.version.split()[0],
        "platform": sys.platform,
    }
    if profile_payload is not None:
        record["profile"] = profile_payload

    out_dir = ROOT / "output" / "tools" / "perf_smoke"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"perf_smoke_{run_id}.json"
    out_path.write_text(json.dumps(record, ensure_ascii=True, indent=2), encoding="utf-8")
    print(f"[OK] perf_smoke elapsed={elapsed:.3f}s output={out_path}")

    baseline_path = Path(args.baseline)
    baseline = _load_json(baseline_path)

    if args.update_baseline or baseline is None:
        baseline_path.parent.mkdir(parents=True, exist_ok=True)
        baseline_path.write_text(json.dumps(record, ensure_ascii=True, indent=2), encoding="utf-8")
        print(f"[OK] baseline updated: {baseline_path}")
        return 0

    base_elapsed = float(baseline.get("elapsed_sec", 0.0))
    if base_elapsed <= 0:
        print("[WARN] baseline invalid, skipping comparison")
        return 0

    allowed = base_elapsed * (1 + args.tolerance_pct / 100.0)
    if elapsed > allowed:
        print(
            f"[FAIL] regression detected: elapsed={elapsed:.3f}s "
            f"baseline={base_elapsed:.3f}s tol={args.tolerance_pct:.1f}%"
        )
        return 1

    print(
        f"[OK] within tolerance: elapsed={elapsed:.3f}s "
        f"baseline={base_elapsed:.3f}s tol={args.tolerance_pct:.1f}%"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
