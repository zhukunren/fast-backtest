from __future__ import annotations

import json
import sys
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest


@pytest.fixture(autouse=True)
def verified_deployment_port(monkeypatch):
    # These session/result projection tests isolate the trusted deployment
    # branch. The trust boundary has separate real-source/container tests.
    monkeypatch.setattr("web.execution._execution_port", lambda *args: nullcontext({}))


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import web.execution as web_execution
import web.exporter as web_exporter
from app.offline_smoke_service import (
    OFFLINE_SMOKE_STOCK_CODE,
    materialize_offline_smoke_data,
    offline_smoke_environment,
)
from backtest.result import CurvePayload, VectorizedExecutionArtifacts
from config import get_config
from tests_support import stub_tushare_trade_calendar
from tests_support.run_result_factory import curve_result

pytestmark = pytest.mark.unit


def _install_offline_smoke_calendar(monkeypatch: pytest.MonkeyPatch) -> None:
    stub_tushare_trade_calendar(monkeypatch, pd.bdate_range("2025-01-02", "2025-03-31"))


def test_execute_web_backtest_returns_completed_with_explicit_result(monkeypatch) -> None:
    merged_df = pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "sum_net_value": [1.1]})
    run_result = curve_result(equity_curve=merged_df)
    outcome = SimpleNamespace(
        result=run_result, ctx=SimpleNamespace(run_id="web_run", meta={"extra": {"status": "completed"}})
    )
    export_calls: list[tuple[str, object]] = []

    monkeypatch.setattr(web_execution, "run_backtest_session_with_overrides", lambda *args, **kwargs: outcome)
    monkeypatch.setattr(
        web_execution, "export_run", lambda run_id, *, run_result, cfg=None: export_calls.append((run_id, run_result))
    )

    execution_result = web_execution.execute_web_backtest(base_cfg=object(), overrides={})

    assert execution_result.status == "completed"
    assert execution_result.error is None
    assert execution_result.run_result is run_result
    assert execution_result.merged_df is not None
    assert export_calls == [("web_run", run_result)]


def test_execute_web_backtest_rejects_unsupported_result_contract(monkeypatch) -> None:
    run_result = SimpleNamespace(payload=None)
    outcome = SimpleNamespace(
        result=run_result, ctx=SimpleNamespace(run_id="web_run", meta={"extra": {"status": "completed"}})
    )

    monkeypatch.setattr(web_execution, "run_backtest_session_with_overrides", lambda *args, **kwargs: outcome)

    execution_result = web_execution.execute_web_backtest(base_cfg=object(), overrides={})

    assert execution_result.status == "failed"
    assert "unsupported run result type" in str(execution_result.error)
    assert execution_result.run_result is None
    assert execution_result.merged_df is None


def test_execute_web_backtest_uses_reason_for_config_failed(monkeypatch) -> None:
    outcome = SimpleNamespace(
        result=None,
        ctx=SimpleNamespace(run_id="web_run", meta={"extra": {"reason": "config_validation: missing strategy.module"}}),
    )

    monkeypatch.setattr(web_execution, "run_backtest_session_with_overrides", lambda *args, **kwargs: outcome)

    execution_result = web_execution.execute_web_backtest(base_cfg=object(), overrides={})

    assert execution_result.status == "config_failed"
    assert execution_result.error == "config_validation: missing strategy.module"
    assert execution_result.run_result is None


@pytest.mark.parametrize("status", ["failed", "cancelled"])
def test_execute_web_backtest_returns_failed_when_meta_status_failed(monkeypatch, status) -> None:
    run_result = curve_result()
    outcome = SimpleNamespace(
        result=run_result,
        ctx=SimpleNamespace(
            run_id="web_run", meta={"extra": {"status": status, "reason": "backtest_failed: empty signal set"}}
        ),
    )

    monkeypatch.setattr(web_execution, "run_backtest_session_with_overrides", lambda *args, **kwargs: outcome)
    monkeypatch.setattr(web_execution, "export_run", lambda *args, **kwargs: None)

    execution_result = web_execution.execute_web_backtest(base_cfg=object(), overrides={})

    assert execution_result.status == "failed"
    assert execution_result.error == "backtest_failed: empty signal set"
    assert execution_result.run_result is None
    assert execution_result.merged_df is None


def test_execute_web_backtest_passes_overrides_to_v1_session(monkeypatch) -> None:
    cfg = get_config(reload=True)
    merged_df = pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "sum_net_value": [1.1]})
    run_result = curve_result(equity_curve=merged_df)
    captured: dict[str, object] = {}

    def _fake_session(base_cfg, overrides, **kwargs):
        captured["base_cfg"] = base_cfg
        captured["overrides"] = dict(overrides)
        captured["print_summary"] = kwargs["print_summary"]
        return SimpleNamespace(
            result=run_result,
            ctx=SimpleNamespace(run_id="web_v1", cfg=base_cfg, meta={"extra": {"status": "completed"}}),
        )

    monkeypatch.setattr(web_execution, "run_backtest_session_with_overrides", _fake_session)
    monkeypatch.setattr(web_execution, "export_run", lambda *args, **kwargs: None)

    execution_result = web_execution.execute_web_backtest(
        base_cfg=cfg, overrides={"strategy.module": "strategies.demo"}
    )

    assert execution_result.status == "completed"
    assert captured["base_cfg"] is cfg
    assert captured["overrides"] == {"strategy.module": "strategies.demo"}
    assert captured["print_summary"] is False


def test_execute_web_backtest_v1_runtime_smoke_uses_offline_fixture(monkeypatch, tmp_path: Path) -> None:
    _install_offline_smoke_calendar(monkeypatch)
    sample_dir = tmp_path / "offline_smoke"
    materialize_offline_smoke_data(sample_dir)
    with offline_smoke_environment(sample_dir, panel_path=sample_dir / "panel.parquet"):
        cfg = get_config(reload=True)
        monkeypatch.setattr(web_execution, "export_run", lambda *args, **kwargs: None)

        execution_result = web_execution.execute_web_backtest(
            base_cfg=cfg,
            overrides={
                "strategy.module": "strategy_library.builtin.offline_smoke",
                "backtest.start_time": "20250102",
                "backtest.end_time": "20250331",
                "mysql.daily_fields": (),
            },
            stock_code_list=(OFFLINE_SMOKE_STOCK_CODE,),
        )

    assert execution_result.status == "completed"
    assert execution_result.run_result is not None
    assert execution_result.merged_df is not None
    assert "sum_net_value" in execution_result.merged_df.columns
    payload = execution_result.run_result.payload
    assert isinstance(payload, CurvePayload)
    assert isinstance(payload.execution, VectorizedExecutionArtifacts)
    assert payload.execution.diagnostics is not None
    assert payload.execution.diagnostics["input_signal_rows"] >= 1


def test_execute_web_backtest_v1_runtime_exports_readable_web_artifacts(monkeypatch, tmp_path: Path) -> None:
    _install_offline_smoke_calendar(monkeypatch)
    web_data_root = tmp_path / "web_data"
    monkeypatch.setattr(web_exporter, "_web_data_dir", lambda run_id: web_data_root / run_id)
    monkeypatch.setattr(web_exporter, "build_benchmark_curves_from_net_value_payload", lambda payload, cfg=None: {})

    sample_dir = tmp_path / "offline_smoke"
    materialize_offline_smoke_data(sample_dir)
    with offline_smoke_environment(sample_dir, panel_path=sample_dir / "panel.parquet"):
        cfg = get_config(reload=True)

        execution_result = web_execution.execute_web_backtest(
            base_cfg=cfg,
            overrides={
                "strategy.module": "strategy_library.builtin.offline_smoke",
                "backtest.start_time": "20250102",
                "backtest.end_time": "20250331",
                "mysql.daily_fields": (),
            },
            stock_code_list=(OFFLINE_SMOKE_STOCK_CODE,),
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

    detail_path = output_root / "run_meta" / f"{run_id}.json"
    detail = json.loads(detail_path.read_text(encoding="utf-8"))
    net_value = json.loads((export_dir / "net_value.json").read_text(encoding="utf-8"))
    trades = json.loads((export_dir / "trades.json").read_text(encoding="utf-8"))

    assert detail is not None
    assert detail["run_id"] == run_id
    assert net_value is not None
    assert net_value["artifact_type"] == "net_value"
    assert "net_value" in net_value
    assert trades is not None
    assert trades["artifact_type"] == "trades"
    assert trades["diagnostics"]["input_signal_rows"] >= 1
    assert trades["execution_meta"]["fill_count"] >= 1
    assert trades["execution_records"]


def test_web_execution_does_not_prepare_strategy_or_trade_callback(monkeypatch: pytest.MonkeyPatch) -> None:
    from contextlib import nullcontext

    monkeypatch.setattr(web_execution, "_execution_port", lambda *args: nullcontext({}))
    calls: list[dict[str, object]] = []

    def _run_session(_base_cfg, _overrides, **kwargs):
        calls.append(dict(kwargs))
        return SimpleNamespace(result=None, ctx=SimpleNamespace(meta={"extra": {"status": "failed"}}))

    monkeypatch.setattr(web_execution, "run_backtest_session_with_overrides", _run_session)

    web_execution.execute_web_backtest(base_cfg=object(), overrides={})

    assert len(calls) == 1
    assert "prepared_strategy" not in calls[0]
    assert "prepared_strategy_descriptor" not in calls[0]
    assert "trade_func" not in calls[0]
