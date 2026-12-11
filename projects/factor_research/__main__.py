"""Run the factor research CLI."""

import sys
from collections.abc import Sequence
from pathlib import Path


def main(argv: Sequence[str] | None = None) -> int:
    project = Path(__file__).resolve().parent
    if (project / "src" / "factor_runtime").is_dir():
        sys.path.insert(0, str(project.parents[1]))
        from tools._support import bootstrap_checkout

        bootstrap_checkout()

    from factor_runtime.cli import main as run_factor_cli

    return run_factor_cli(argv)


if __name__ == "__main__":
    raise SystemExit(main())
