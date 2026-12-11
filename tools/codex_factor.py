"""Candidate Codex factor authoring facade."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools._support import bootstrap_checkout

bootstrap_checkout()

from factor_runtime import cli

if __name__ == "__main__":
    raise SystemExit(cli.main())

sys.modules[__name__] = cli
