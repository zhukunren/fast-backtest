"""Synchronize unmanaged same-name Web strategy snapshots with canonical sources.

The publication manifest intentionally owns seven products.  Historical Web
entries with the same strategy name are still active library modules, so they
are synchronized explicitly here without expanding manifest ownership.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
MAPPINGS = tuple(
    (
        name,
        ROOT / "strategy_library" / "generated" / f"{name}.py",
        ROOT / "web" / "strategy_library" / name / "strategy.py",
    )
    for name in sorted(
        (
            "codex_2021_now_breadth_thrust_leaders_3x2",
            "codex_2021_now_deep_gap_reversal_3x2",
            "codex_2021_now_dormant_range_breakout_3x2",
            "codex_2021_now_dual_horizon_restart_3x2",
            "codex_2021_now_failed_floor_reclaim_3x2",
            "codex_2021_now_gap_repair_impulse_3x2",
            "codex_2021_now_growth_acceptance_3x2",
            "codex_2021_now_growth_pullback_rebound_3x2",
            "codex_2021_now_opening_gap_rejection_3x2",
            "codex_2021_now_star_chinext_3x2",
        ),
        key=str.casefold,
    )
)


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.{path.stat().st_mtime_ns if path.exists() else 0}.tmp")
    try:
        temporary.write_bytes(data)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def synchronize(*, check: bool = False) -> tuple[str, ...]:
    changed: list[str] = []
    failures: list[str] = []
    for name, source, destination in MAPPINGS:
        if not source.is_file():
            failures.append(f"missing canonical source: {source}")
            continue
        source_bytes = source.read_bytes()
        destination_bytes = destination.read_bytes() if destination.is_file() else None
        if destination_bytes != source_bytes:
            changed.append(destination.relative_to(ROOT).as_posix())
            if not check:
                _atomic_write(destination, source_bytes)
    if failures:
        raise FileNotFoundError("; ".join(failures))
    return tuple(changed)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="fail when a snapshot differs")
    ns = parser.parse_args(argv)
    try:
        changed = synchronize(check=ns.check)
    except (OSError, ValueError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1
    payload = "synchronized" if not ns.check else "drift"
    print(f"web strategy snapshot {payload}: {len(changed)}")
    for item in changed:
        print(item)
    return 1 if ns.check and changed else 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["MAPPINGS", "main", "synchronize"]
