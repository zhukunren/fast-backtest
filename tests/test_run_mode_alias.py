from __future__ import annotations

import configparser
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config.sections import build_run


def test_run_mode_signal_alias_maps_to_single() -> None:
    parser = configparser.ConfigParser()
    parser.read_dict({"run": {"run_mode": "signal"}})
    run_cfg = build_run(parser)
    assert run_cfg.run_mode == "single"
