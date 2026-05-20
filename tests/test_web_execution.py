from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.results import PortfolioArtifacts, PortfolioRunResult
from config import apply_config_overrides, get_config
from tests_support.v2_runtime_smoke import load_offline_runtime_cfg, offline_runtime_env
from web import data_reader as web_data_reader
import web.exporter as web_exporter
import web.execution as web_execution


pytestmark = pytest.mark.unit


def test_execute_web_backtest_returns_completed_with_explicit_artifacts(monkeypatch) -> None:
    merged_df = pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "sum_net_value": [1.1]})
    run_result = PortfolioRunResult(mode="curve", data=merged_df, artifacts=PortfolioArtifacts())
    outcome = SimpleNamespace(
        result=run_result,
        ctx=SimpleNamespace(run_id="web_run", meta={"extra": {"status": "completed"}}),
    )
    export_calls: list[tuple[str, object]] = []

    monkeypatch.setattr(web_execution, "run_backtest_session_with_overrides", lambda *args, **kwargs: outcome)
    monkeypatch.setattr(
        web_execution,
        "export_run",
        lambda run_id, run_result=None, artifacts=None: export_calls.append((run_id, run_result or artifacts)),
    )

    execution_result = web_execution.execute_web_backtest(base_cfg=object(), overrides={})

    assert execution_result.status == "completed"
    assert execution_result.error is None
    assert execution_result.run_result is run_result
    assert execution_result.artifacts is run_result.artifacts_or_none()
    assert execution_result.merged_df is not None
    assert export_calls == [("web_run", run_result)]


def test_execute_web_backtest_fails_fast_when_run_result_lacks_artifacts(monkeypatch) -> None:
    merged_df = pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "sum_net_value": [1.1]})
    run_result = PortfolioRunResult(mode="curve", data=merged_df, artifacts=None)
    outcome = SimpleNamespace(
        result=run_result,
        ctx=SimpleNamespace(run_id="web_run", meta={"extra": {"status": "completed"}}),
    )

    monkeypatch.setattr(web_execution, "run_backtest_session_with_overrides", lambda *args, **kwargs: outcome)

    execution_result = web_execution.execute_web_backtest(base_cfg=object(), overrides={})

    assert execution_result.status == "failed"
    assert "PortfolioArtifacts" in str(execution_result.error)
    assert execution_result.artifacts is None
    assert execution_result.merged_df is None


def test_execute_web_backtest_uses_reason_for_config_failed(monkeypatch) -> None:
    outcome = SimpleNamespace(
        result=None,
        ctx=SimpleNamespace(
            run_id="web_run",
            meta={"extra": {"reason": "config_validation: missing strategy.module"}},
        ),
    )

    monkeypatch.setattr(web_execution, "run_backtest_session_with_overrides", lambda *args, **kwargs: outcome)

    execution_result = web_execution.execute_web_backtest(base_cfg=object(), overrides={})

    assert execution_result.status == "config_failed"
    assert execution_result.error == "config_validation: missing strategy.module"
    assert execution_result.run_result is None


def test_execute_web_backtest_returns_failed_when_meta_status_failed(monkeypatch) -> None:
    merged_df = pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"])})
    run_result = PortfolioRunResult(mode="curve", data=merged_df, artifacts=PortfolioArtifacts())
    outcome = SimpleNamespace(
        result=run_result,
        ctx=SimpleNamespace(
            run_id="web_run",
            meta={"extra": {"status": "failed", "reason": "backtest_failed: empty signal set"}},
        ),
    )

    monkeypatch.setattr(web_execution, "run_backtest_session_with_overrides", lambda *args, **kwargs: outcome)
    monkeypatch.setattr(web_execution, "export_run", lambda *args, **kwargs: None)

    execution_result = web_execution.execute_web_backtest(base_cfg=object(), overrides={})

    assert execution_result.status == "failed"
    assert execution_result.error == "backtest_failed: empty signal set"
    assert execution_result.artifacts is run_result.artifacts_or_none()


def test_execute_web_backtest_v2_opt_in_reaches_shared_session_selector(monkeypatch) -> None:
    cfg = apply_config_overrides(get_config(reload=True), {"run.engine": "v2"})
    merged_df = pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "sum_net_value": [1.1]})
    run_result = PortfolioRunResult(mode="curve", data=merged_df, artifacts=PortfolioArtifacts())
    captured: dict[str, object] = {}

    def _fake_session(base_cfg, overrides, **kwargs):
        captured["engine"] = base_cfg.run.engine
        captured["overrides"] = dict(overrides)
        captured["print_summary"] = kwargs["print_summary"]
        return SimpleNamespace(
            result=run_result,
            ctx=SimpleNamespace(run_id="web_v2", cfg=base_cfg, meta={"extra": {"status": "completed"}}),
        )

    monkeypatch.setattr(web_execution, "run_backtest_session_with_overrides", _fake_session)
    monkeypatch.setattr(web_execution, "export_run", lambda *args, **kwargs: None)

    execution_result = web_execution.execute_web_backtest(
        base_cfg=cfg,
        overrides={"strategy.module": "strategies.demo"},
    )

    assert execution_result.status == "completed"
    assert captured["engine"] == "v2"
    assert captured["overrides"] == {"strategy.module": "strategies.demo"}
    assert captured["print_summary"] is False


def test_execute_web_backtest_v2_runtime_smoke_uses_offline_fixture(monkeypatch, tmp_path: Path) -> None:
    with offline_runtime_env(tmp_path, engine="v2"):
        cfg = load_offline_runtime_cfg(tmp_path, engine="v2")
        monkeypatch.setattr(web_execution, "export_run", lambda *args, **kwargs: None)

        execution_result = web_execution.execute_web_backtest(
            base_cfg=cfg,
            overrides={"strategy.module": "strategies.builtin.offline_smoke"},
        )

    assert execution_result.status == "completed"
    assert execution_result.run_result is not None
    assert execution_result.run_result.signal_stock_count == 1
    assert execution_result.merged_df is not None
    assert "sum_net_value" in execution_result.merged_df.columns
    assert execution_result.run_result.artifacts is not None
    assert execution_result.run_result.artifacts.stage is not None
    diagnostics = execution_result.run_result.artifacts.stage.diagnostics
    assert diagnostics["root_v2_runner_mode"] == "interleaved"
    assert diagnostics["production_runner_mode"] == "interleaved"


def test_execute_web_backtest_v2_interleaved_runtime_smoke_uses_offline_fixture(monkeypatch, tmp_path: Path) -> None:
    with offline_runtime_env(tmp_path, engine="v2", v2_runner_mode="interleaved"):
        cfg = load_offline_runtime_cfg(tmp_path, engine="v2", v2_runner_mode="interleaved")
        monkeypatch.setattr(web_execution, "export_run", lambda *args, **kwargs: None)

        execution_result = web_execution.execute_web_backtest(
            base_cfg=cfg,
            overrides={"strategy.module": "strategies.builtin.offline_smoke"},
        )

    assert execution_result.status == "completed"
    assert execution_result.run_result is not None
    assert execution_result.run_result.signal_stock_count == 1
    assert execution_result.merged_df is not None
    assert "sum_net_value" in execution_result.merged_df.columns
    assert execution_result.run_result.artifacts is not None
    assert execution_result.run_result.artifacts.stage is not None
    diagnostics = execution_result.run_result.artifacts.stage.diagnostics
    assert diagnostics["root_v2_runner_mode"] == "interleaved"
    assert diagnostics["production_runner_mode"] == "interleaved"


def test_execute_web_backtest_v2_runtime_exports_readable_web_artifacts(monkeypatch, tmp_path: Path) -> None:
    web_data_root = tmp_path / "web_data"
    monkeypatch.setattr(web_exporter, "_web_data_dir", lambda run_id: web_data_root / run_id)
    monkeypatch.setattr(web_data_reader, "_web_data_root", lambda: web_data_root)
    monkeypatch.setattr(web_exporter, "build_benchmark_curves_from_net_value_payload", lambda payload, cfg=None: {})

    with offline_runtime_env(tmp_path, engine="v2"):
        cfg = load_offline_runtime_cfg(tmp_path, engine="v2")

        execution_result = web_execution.execute_web_backtest(
            base_cfg=cfg,
            overrides={"strategy.module": "strategies.builtin.offline_smoke"},
        )

    assert execution_result.status == "completed"
    assert execution_result.outcome is not None
    assert execution_result.run_result is not None

    run_id = execution_result.outcome.ctx.run_id
    output_root = execution_result.outcome.ctx.output_root
    export_dir = web_data_root / run_id

    assert (export_dir / "net_value.json").is_file()
    assert (export_dir / "trades.json").is_file()
    assert (export_dir / "market_state.json").is_file()

    detail = web_data_reader.get_strategy_detail("strategies.builtin.offline_smoke", output_root=output_root)
    net_value = web_data_reader.get_strategy_net_value("strategies.builtin.offline_smoke", output_root=output_root)
    trades = web_data_reader.get_strategy_trades("strategies.builtin.offline_smoke", output_root=output_root)

    assert detail is not None
    assert detail["run_id"] == run_id
    assert net_value is not None
    assert net_value["artifact_type"] == "net_value"
    assert "net_value" in net_value
    assert trades is not None
    assert trades["artifact_type"] == "trades"
    assert trades["diagnostics"]["engine"] == "v2"
    assert trades["diagnostics"]["order_count"] >= 1
    assert trades["diagnostics"]["fill_count"] >= 1
    assert trades["order_records"]
    assert trades["execution_records"]
