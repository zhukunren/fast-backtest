from __future__ import annotations

import configparser

import pytest

from config.sections import build_run


pytestmark = pytest.mark.unit


def test_run_mode_accepts_canonical_single_value() -> None:
    parser = configparser.ConfigParser()
    parser.read_dict({"run": {"run_mode": "single"}})

    assert build_run(parser).run_mode == "single"


@pytest.mark.parametrize("run_mode", ["signal", "single_stock"])
def test_run_mode_rejects_retired_aliases(run_mode: str) -> None:
    parser = configparser.ConfigParser()
    parser.read_dict({"run": {"run_mode": run_mode}})

    with pytest.raises(ValueError, match="run.run_mode invalid"):
        build_run(parser)
