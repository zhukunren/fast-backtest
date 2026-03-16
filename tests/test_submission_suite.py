from __future__ import annotations

from pathlib import Path

from tools.run_submission_suite import (
    _build_batch_command,
    _expand_suite_cases,
    _parse_cost_modes,
)


def test_parse_cost_modes_supports_on_off_tokens():
    assert _parse_cost_modes("off,on") == [False, True]
    assert _parse_cost_modes("1,0") == [True, False]


def test_expand_suite_cases_builds_full_matrix(tmp_path: Path):
    cases = _expand_suite_cases(
        output_root=tmp_path,
        engines=["legacy", "broker"],
        cost_modes=[False, True],
    )

    assert [case.tag for case in cases] == [
        "legacy_cost_off",
        "legacy_cost_on",
        "broker_cost_off",
        "broker_cost_on",
    ]
    assert cases[0].output_dir == tmp_path / "experiments" / "legacy_cost_off"


def test_build_batch_command_includes_output_dir_and_keep_artifacts(tmp_path: Path):
    strategy_dir = tmp_path / "strategies"
    cmd = _build_batch_command(
        python_executable="python",
        output_dir=tmp_path / "suite_case",
        strategy_dir=strategy_dir,
        targets=["alpha", "beta"],
    )

    assert cmd[:5] == [
        "python",
        str(Path(__file__).resolve().parents[1] / "tools" / "multi_strategy_backtest.py"),
        "--output-dir",
        str(tmp_path / "suite_case"),
        "--keep-artifacts",
    ]
    assert "--dir" in cmd
    assert cmd[-2:] == ["alpha", "beta"]
