from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pandas as pd
import pytest

from app.offline_smoke_service import (
    OFFLINE_SMOKE_BENCHMARK_CODE,
    build_offline_smoke_panel,
    materialize_offline_smoke_data,
)
from backtest.artifacts import resolve_current_generation
from tools.agent_strategy_backtest import main as agent_backtest_main
from tools.agent_strategy_backtest import run_agent_strategy_backtest

pytestmark = pytest.mark.integration


@pytest.fixture
def offline_runtime(monkeypatch):
    def reject_remote_index(*args, **kwargs):
        pytest.fail("offline dynamic CLI must use the local index fixture")

    monkeypatch.setattr("data.akshare_source.read_index_daily_from_akshare", reject_remote_index)

    def prepare(output_dir: Path) -> tuple[Path, Path]:
        runtime_root = output_dir / "runtime"
        materialize_offline_smoke_data(runtime_root)
        panel_path = runtime_root / "offline_panel.parquet"
        build_offline_smoke_panel(runtime_root, panel_path)
        monkeypatch.setenv("LOCAL_DATA_DIR", str(runtime_root))
        monkeypatch.setenv("BENCHMARK_CODE", OFFLINE_SMOKE_BENCHMARK_CODE)
        monkeypatch.setenv("BENCHMARK_SOURCE_CODES", OFFLINE_SMOKE_BENCHMARK_CODE)
        return runtime_root, panel_path

    return prepare


def _dynamic_overrides(*, run_mode: str = "curve") -> dict[str, object]:
    return {
        "portfolio.engine": "target_weight",
        "portfolio.max_single_position_pct": 0.5,
        "portfolio.max_positions": 1,
        "run.run_mode": run_mode,
        "run.signal_available_at": "after_close",
        "run.exec_buy_timing": "next_open",
        "run.exec_sell_timing": "next_open",
        "run.exec_shift_t1": True,
        "run.exec_allow_intraday": False,
        "run.exec_allow_after_hours_fixed_price_sell": False,
    }


def test_dynamic_target_weight_agent_run_publishes_target_and_actual_artifacts(tmp_path: Path, offline_runtime) -> None:
    output_dir = tmp_path / "dynamic_run"
    runtime_root, panel_path = offline_runtime(output_dir)
    panel_manifest = json.loads(panel_path.with_suffix(".manifest.json").read_text(encoding="utf-8"))
    assert panel_manifest["source_config_hash"]

    result = run_agent_strategy_backtest(
        module_or_path="strategy_library.builtin.target_weight_smoke",
        start_time="20250102",
        end_time="20250331",
        output_dir=output_dir,
        panel_path=str(panel_path),
        extra_overrides=_dynamic_overrides(),
        allow_outside_generated=True,
    )

    assert result["ok"] is True, result
    assert result["metrics"]["mode"] == "curve"
    net_value_dir = runtime_root / "net_value_unique_date"
    targets = pd.read_csv(net_value_dir / "portfolio_targets.csv")
    intents = pd.read_csv(net_value_dir / "portfolio_intents.csv")
    fills = pd.read_csv(net_value_dir / "portfolio_fills.csv")
    positions = pd.read_csv(net_value_dir / "portfolio_positions.csv")
    state = pd.read_csv(net_value_dir / "portfolio_daily_state.csv")
    program = json.loads((runtime_root / "signal_data" / "target_weight_program.json").read_text(encoding="utf-8"))

    assert not targets.empty
    assert set(targets["target_weight"].round(10)) == {0.3}
    assert (targets["target_cash_weight"].round(10) == 0.7).all()
    assert not fills.empty
    assert set(fills["source"]) == {"target_weight"}
    assert set(intents["status"]) <= {"filled", "rejected", "cancelled", "expired", "pending"}
    assert len(positions) == 1
    assert int(positions.loc[0, "qty"]) > 0
    assert (state["cash"] >= 0).all()
    assert (state["equity"] >= 0).all()
    assert program["artifact_type"] == "target_weight_program"
    assert program["targets_path"] == "net_value_unique_date/portfolio_targets.csv"

    generation = resolve_current_generation(runtime_root)
    assert generation.paths_for_catalog("target_weight_targets")
    assert generation.paths_for_catalog("target_weight_intents")
    assert generation.paths_for_catalog("target_weight_positions")
    assert generation.paths_for_catalog("target_weight_program")


def test_dynamic_target_weight_worker_flag_runs_the_supported_curve_contract(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], offline_runtime
) -> None:
    output_dir = tmp_path / "dynamic_flag_run"
    runtime_root, panel_path = offline_runtime(output_dir)

    rc = agent_backtest_main(
        [
            "--module",
            "strategy_library.builtin.target_weight_smoke",
            "--allow-outside-generated",
            "--start-time",
            "20250102",
            "--end-time",
            "20250331",
            "--output-dir",
            str(output_dir),
            "--panel-path",
            str(panel_path),
            "--target-weight-curve",
            "--override",
            "portfolio.max_single_position_pct=0.3",
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert rc == 0, payload
    assert payload["ok"] is True
    overrides = json.loads((output_dir / "overrides.json").read_text(encoding="utf-8"))
    assert overrides["portfolio.engine"] == "target_weight"
    assert overrides["run.exec_sell_timing"] == "next_open"
    assert overrides["trade_constraints.enable_volume_limit"] is False
    assert (runtime_root / "net_value_unique_date" / "portfolio_targets.csv").is_file()


def test_dynamic_target_weight_worker_assess_flag_uses_actual_ledger_assessment(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], offline_runtime
) -> None:
    output_dir = tmp_path / "dynamic_assess_run"
    runtime_root, panel_path = offline_runtime(output_dir)

    rc = agent_backtest_main(
        [
            "--module",
            "strategy_library.builtin.target_weight_smoke",
            "--allow-outside-generated",
            "--start-time",
            "20250102",
            "--end-time",
            "20250331",
            "--output-dir",
            str(output_dir),
            "--panel-path",
            str(panel_path),
            "--target-weight-assess",
            "--override",
            "portfolio.max_single_position_pct=0.3",
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert rc == 0, payload
    assert payload["ok"] is True
    assert payload["metrics"]["mode"] == "assess"
    assert payload["metrics"]["actual_segment_trade_count"] >= 1
    overrides = json.loads((output_dir / "overrides.json").read_text(encoding="utf-8"))
    assert overrides["portfolio.engine"] == "target_weight"
    assert overrides["run.run_mode"] == "assess"
    summary = pd.read_csv(runtime_root / "net_value_unique_date" / "trade_segments_summary.csv")
    assert int(summary.loc[0, "实际交易段交易笔数"]) >= 1
    assert (runtime_root / "signal_data" / "target_weight_program.json").is_file()


@pytest.mark.parametrize("mode", ["curve", "assess"])
def test_dynamic_nav_risk_runs_through_standard_cli_and_publishes_account_evidence(tmp_path, offline_runtime, mode):
    output_dir = tmp_path / ("dynamic_risk_" + mode)
    runtime_root, panel_path = offline_runtime(output_dir)
    source = Path(__file__).resolve().parents[1] / "strategy_library/builtin/target_weight_smoke.py"
    generated = source.parents[1] / "generated"
    directory = tempfile.TemporaryDirectory(prefix="_risk_cli_", dir=generated)
    candidate = Path(directory.name) / "risk_candidate.py"
    candidate.write_text(
        source.read_text(encoding="utf-8").replace(
            '"risk_control": {"enable_nv": False, "enable_dd": False}',
            '"risk_control": {"enable_nv": True, "enable_dd": True, "nv_warn": 1.1, '
            '"nv_danger": 1.05, "nv_clear": 1.01, "nv_ratios": [1.0, 0.2, 0.1, 0.1]}',
        ),
        encoding="utf-8",
    )
    try:
        result = run_agent_strategy_backtest(
            module_or_path=str(candidate),
            start_time="20250102",
            end_time="20250331",
            output_dir=output_dir,
            panel_path=str(panel_path),
            extra_overrides=_dynamic_overrides(run_mode=mode),
            allow_outside_generated=True,
        )
    finally:
        directory.cleanup()
    assert result["ok"] is True, result
    state = pd.read_csv(runtime_root / "net_value_unique_date/portfolio_daily_state.csv")
    targets = pd.read_csv(runtime_root / "net_value_unique_date/portfolio_targets.csv")
    assert {"risk_state", "dd_state", "risk_nav", "final_position_ratio"} <= set(state)
    assert (state.final_position_ratio <= 0.1).all()
    assert (targets.risk_cap <= 0.1).all()
    assert targets.requested_weight.max() == pytest.approx(0.3)
    assert targets.target_weight.max() == pytest.approx(0.1)
