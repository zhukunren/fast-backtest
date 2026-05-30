"""Daily Parquet panel cache refresh entrypoint."""
from __future__ import annotations

from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.build_panel_parquet import main as build_panel_parquet_main  # noqa: E402


def _has_option(args: list[str], option: str) -> bool:
    return any(item == option or item.startswith(f"{option}=") for item in args)


def main(argv: list[str] | None = None) -> int:
    args = list(argv or [])
    if not _has_option(args, "--source-table"):
        args.extend(["--source-table", "stock_daily_all"])
    if not _has_option(args, "--output"):
        args.extend(["--output", "data/panel_cache/stock_daily"])
    if not _has_option(args, "--incremental-days"):
        args.extend(["--incremental-days", "10"])
    if not _has_option(args, "--partition-by-year"):
        args.append("--partition-by-year")
    if not _has_option(args, "--verify"):
        args.append("--verify")
    return build_panel_parquet_main(args)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
