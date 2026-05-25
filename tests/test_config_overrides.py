from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import apply_config_overrides, get_config


pytestmark = pytest.mark.unit


def test_apply_config_overrides_coerces_scalar_and_tuple_values() -> None:
    cfg = get_config(reload=True)

    new_cfg = apply_config_overrides(
        cfg,
        {
            "run.quiet": "1",
            "run.engine": "v2",
            "run.v2_runner_mode": "interleaved",
            "run.v2_rule_module": "strategies.templates.v2_rule_template",
            "backtest.offset_days": "12",
            "run.topn_candidate_factor": "1.5",
            "backtest.universe_prefixes": " 300, , 688 ,301 ,, ",
        },
    )

    assert new_cfg.run.quiet is True
    assert new_cfg.run.engine == "v2"
    assert new_cfg.run.v2_runner_mode == "interleaved"
    assert new_cfg.run.v2_rule_module == "strategies.templates.v2_rule_template"
    assert new_cfg.backtest.offset_days == 12
    assert new_cfg.run.topn_candidate_factor == 1.5
    assert new_cfg.backtest.universe_prefixes == ("300", "688", "301")


def test_apply_config_overrides_resolves_relative_paths_from_expected_bases() -> None:
    cfg = get_config(reload=True)

    repo_cfg = apply_config_overrides(cfg, {"paths.repo_root": "alt_repo_root"})
    data_cfg = apply_config_overrides(cfg, {"paths.signal_data": "nested/signal_data"})

    assert repo_cfg.paths.repo_root == (cfg.paths.repo_root / "alt_repo_root").resolve()
    assert data_cfg.paths.signal_data == (cfg.paths.data_root / "nested/signal_data").resolve()


def test_apply_config_overrides_resolves_dependent_path_updates_against_updated_data_root() -> None:
    cfg = get_config(reload=True)

    new_cfg = apply_config_overrides(
        cfg,
        {
            "paths.signal_data": "nested/signal_data",
            "paths.data_root": "alt_data_root",
            "paths.trade_data": "nested/trade_data",
        },
    )

    expected_data_root = (cfg.paths.data_root / "alt_data_root").resolve()
    assert new_cfg.paths.data_root == expected_data_root
    assert new_cfg.paths.signal_data == (expected_data_root / "nested/signal_data").resolve()
    assert new_cfg.paths.trade_data == (expected_data_root / "nested/trade_data").resolve()


def test_apply_config_overrides_rejects_invalid_keys() -> None:
    cfg = get_config(reload=True)

    with pytest.raises(KeyError, match="invalid config override key"):
        apply_config_overrides(cfg, {"run_mode": "curve"})

    with pytest.raises(KeyError, match="unknown config section"):
        apply_config_overrides(cfg, {"unknown.run_mode": "curve"})

    with pytest.raises(KeyError, match="unknown config field"):
        apply_config_overrides(cfg, {"run.unknown_field": "1"})
