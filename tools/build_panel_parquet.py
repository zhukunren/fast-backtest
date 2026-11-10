"""Canonical CLI entry point for building the distributable Panel."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.update_panel_online import main as update_panel_main  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    if not any(value == "--mode" or value.startswith("--mode=") for value in arguments):
        arguments = ["--mode", "full", *arguments]
    return update_panel_main(arguments)


if __name__ == "__main__":
    raise SystemExit(main())
