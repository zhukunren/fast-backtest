"""用途:
- 运行轻量性能 smoke case，并与基线文件比较，判断是否出现明显性能回退。
- 默认调用 `tools/profile_backtest.py` 的 `offline_smoke` case，并输出结构化 JSON 记录。
- 当 profile JSON 提供 `backtest_elapsed_sec` 时，比较该回测内核耗时；端到端耗时仍保留在记录里。

用法:
- 使用默认基线检查：`python tools/perf_smoke.py`
- 更新基线：`python tools/perf_smoke.py --update-baseline`
- 指定自定义命令：`python tools/perf_smoke.py --cmd python tools/profile_backtest.py --case offline_smoke`"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from statistics import median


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


def _coerce_positive_float(value: object) -> float:
    try:
        out = float(value)
    except Exception:
        return 0.0
    return out if out > 0 else 0.0


def _resolve_comparison_elapsed(record: dict | None) -> tuple[float, str]:
    if isinstance(record, dict):
        comparison_elapsed = _coerce_positive_float(record.get("comparison_elapsed_sec"))
        if comparison_elapsed > 0:
            return comparison_elapsed, "comparison_elapsed_sec"
        profile = record.get("profile")
        if isinstance(profile, dict):
            backtest_elapsed = _coerce_positive_float(profile.get("backtest_elapsed_sec"))
            if backtest_elapsed > 0:
                return backtest_elapsed, "profile.backtest_elapsed_sec"
            profile_elapsed = _coerce_positive_float(profile.get("elapsed_sec"))
            if profile_elapsed > 0:
                return profile_elapsed, "profile.elapsed_sec"
        outer_elapsed = _coerce_positive_float(record.get("elapsed_sec"))
        if outer_elapsed > 0:
            return outer_elapsed, "elapsed_sec"
    return 0.0, "elapsed_sec"


def _default_profile_command(*, profile_json_path: Path, case: str = "offline_smoke") -> list[str]:
    return [
        sys.executable,
        "tools/profile_backtest.py",
        "--case",
        str(case or "offline_smoke"),
        "--json-out",
        str(profile_json_path),
    ]


def _resolve_perf_tmp_root() -> Path:
    override = str(os.environ.get("PERF_SMOKE_TMP_ROOT") or "").strip()
    if override:
        return Path(override)
    return ROOT / "output" / "tools" / "perf_smoke" / "_tmp"


def _resolve_perf_output_root() -> Path:
    override = str(os.environ.get("PERF_SMOKE_OUTPUT_ROOT") or "").strip()
    if override:
        return Path(override)
    return ROOT / "output" / "tools" / "perf_smoke"


def _run_with_optional_warmup(
    cmd: list[str],
    *,
    env: dict[str, str],
    warmup_runs: int,
) -> tuple[int, float]:
    for _ in range(max(int(warmup_runs), 0)):
        rc, _ = _run(cmd, env=env)
        if rc != 0:
            return rc, 0.0
    return _run(cmd, env=env)


def _sample_comparison_elapsed(sample: dict) -> float:
    record = {
        "elapsed_sec": sample.get("elapsed_sec"),
        "profile": sample.get("profile"),
    }
    value, _source = _resolve_comparison_elapsed(record)
    return value


def _median_positive(values: list[float]) -> float:
    positives = [float(value) for value in values if float(value) > 0]
    return float(median(positives)) if positives else 0.0


def _build_sample_record(
    *,
    index: int,
    cmd: list[str],
    elapsed: float,
    profile_json_path: Path,
) -> dict:
    profile_payload = _load_json(profile_json_path)
    sample = {
        "index": int(index),
        "command": cmd,
        "elapsed_sec": float(elapsed),
        "profile_json": str(profile_json_path),
    }
    if profile_payload is not None:
        sample["profile"] = profile_payload
    comparison_elapsed, comparison_source = _resolve_comparison_elapsed(
        {
            "elapsed_sec": elapsed,
            "profile": profile_payload,
        }
    )
    sample["comparison_elapsed_sec"] = comparison_elapsed
    sample["comparison_source"] = comparison_source
    return sample


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="运行性能 smoke case，并与基线比较是否出现明显回退。",
        formatter_class=argparse.RawTextHelpFormatter,
        epilog=(
            "示例:\n"
            "  python tools/perf_smoke.py\n"
            "  python tools/perf_smoke.py --update-baseline\n"
            "  python tools/perf_smoke.py --cmd python tools/profile_backtest.py --case offline_smoke"
        ),
    )
    parser.add_argument(
        "--baseline",
        default=str(ROOT / "tools" / "perf_baseline.json"),
        help="性能基线 JSON 路径。",
    )
    parser.add_argument(
        "--update-baseline",
        action="store_true",
        help="用本次运行结果更新基线。",
    )
    parser.add_argument(
        "--tolerance-pct",
        type=float,
        default=float(os.environ.get("PERF_TOLERANCE_PCT", "20") or "20"),
        help="相对基线允许的性能回退百分比。",
    )
    parser.add_argument(
        "--cmd",
        nargs="+",
        default=None,
        help="可选：自定义要执行的性能命令。",
    )
    parser.add_argument(
        "--case",
        default=os.environ.get("PERF_SMOKE_CASE", "offline_smoke"),
        help="默认 profile 命令使用的 case 名称。",
    )
    parser.add_argument(
        "--warmup-runs",
        type=int,
        default=int(os.environ.get("PERF_SMOKE_WARMUP_RUNS", "1") or "1"),
        help="正式计时前先做多少次预热运行并丢弃结果。",
    )
    parser.add_argument(
        "--repeat-runs",
        type=int,
        default=int(os.environ.get("PERF_SMOKE_REPEAT_RUNS", "3") or "3"),
        help="正式采样次数；>1 时用中位数与基线比较。",
    )
    args = parser.parse_args(argv)

    env = os.environ.copy()
    run_id = datetime.now().strftime("%Y%m%d_%H%M%S")
    perf_tmp_root = _resolve_perf_tmp_root()
    perf_tmp_root.mkdir(parents=True, exist_ok=True)
    env.setdefault("OFFLINE_SMOKE_TMP_ROOT", str(perf_tmp_root))
    env.setdefault("RUN_QUIET", "1")
    env.setdefault("PROFILE_TIMING", "0")
    repeat_runs = max(int(args.repeat_runs or 1), 1)
    samples: list[dict] = []
    for index in range(repeat_runs):
        profile_json_path = perf_tmp_root / f"profile_{run_id}_{index + 1}.json"
        cmd = list(args.cmd) if args.cmd else _default_profile_command(
            profile_json_path=profile_json_path,
            case=args.case,
        )
        if index == 0:
            rc, elapsed = _run_with_optional_warmup(cmd, env=env, warmup_runs=args.warmup_runs)
        else:
            rc, elapsed = _run(cmd, env=env)
        if rc != 0:
            print(f"[FAIL] command failed: {' '.join(cmd)}")
            return rc
        samples.append(
            _build_sample_record(
                index=index + 1,
                cmd=cmd,
                elapsed=elapsed,
                profile_json_path=profile_json_path,
            )
        )

    elapsed = _median_positive([float(sample["elapsed_sec"]) for sample in samples])
    comparison_elapsed = _median_positive([_sample_comparison_elapsed(sample) for sample in samples])
    comparison_source = "median_sample" if repeat_runs > 1 else str(samples[0].get("comparison_source") or "elapsed_sec")
    profile_payload = samples[-1].get("profile")
    cmd = list(samples[-1]["command"])

    record = {
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "command": cmd,
        "elapsed_sec": elapsed,
        "python": sys.version.split()[0],
        "platform": sys.platform,
        "warmup_runs": max(int(args.warmup_runs), 0),
        "repeat_runs": repeat_runs,
        "samples": samples,
    }
    if profile_payload is not None:
        record["profile"] = profile_payload
    record["comparison_elapsed_sec"] = comparison_elapsed
    record["comparison_source"] = comparison_source

    out_dir = _resolve_perf_output_root()
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"perf_smoke_{run_id}.json"
    out_path.write_text(json.dumps(record, ensure_ascii=True, indent=2), encoding="utf-8")
    print(
        f"[OK] perf_smoke elapsed={elapsed:.3f}s compare={comparison_elapsed:.3f}s "
        f"source={comparison_source} output={out_path}"
    )

    baseline_path = Path(args.baseline)
    baseline = _load_json(baseline_path)

    if args.update_baseline or baseline is None:
        baseline_path.parent.mkdir(parents=True, exist_ok=True)
        baseline_path.write_text(json.dumps(record, ensure_ascii=True, indent=2), encoding="utf-8")
        print(f"[OK] baseline updated: {baseline_path}")
        return 0

    base_elapsed, base_source = _resolve_comparison_elapsed(baseline)
    if base_elapsed <= 0:
        print("[WARN] baseline invalid, skipping comparison")
        return 0

    allowed = base_elapsed * (1 + args.tolerance_pct / 100.0)
    if comparison_elapsed > allowed:
        print(
            f"[FAIL] regression detected: compare={comparison_elapsed:.3f}s "
            f"baseline={base_elapsed:.3f}s tol={args.tolerance_pct:.1f}% "
            f"current_source={comparison_source} baseline_source={base_source}"
        )
        return 1

    print(
        f"[OK] within tolerance: compare={comparison_elapsed:.3f}s "
        f"baseline={base_elapsed:.3f}s tol={args.tolerance_pct:.1f}% "
        f"current_source={comparison_source} baseline_source={base_source}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
