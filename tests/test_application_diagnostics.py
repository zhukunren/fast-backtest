from __future__ import annotations

import json
import logging
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.console import WarningCollector
from app.diagnostics.multi_start import (
    build_multi_start_rerun_cfg,
    resolve_multi_start_report_kwargs,
    run_multi_start_window_metrics,
)
from app.diagnostics_service import BacktestDiagnosticsService, build_diagnostic_snapshot
from app.run_summary_service import RunSummaryService
from config import apply_config_overrides, get_config
from tests_support.run_result_factory import curve_result

pytestmark = pytest.mark.integration


def _make_ctx(tmp_path: Path):
    return SimpleNamespace(
        cfg=SimpleNamespace(
            diagnostics=SimpleNamespace(
                enabled=True,
                multi_start_enabled=False,
                multi_start_step_days=20,
                multi_start_window_days=250,
                multi_start_max_starts=8,
                robust_lambda=0.5,
                robust_gamma=1.0,
            ),
            run=SimpleNamespace(run_mode="curve"),
            backtest=SimpleNamespace(start_time="20240101", end_time="20240131"),
        ),
        start_ts=time.time() - 1,
        run_id="diag_run",
        output_root=tmp_path,
        run_meta_dir=tmp_path / "run_meta",
        logger=logging.getLogger("test_application_diagnostics"),
        raw_print=lambda *args: None,
        warn_collector=WarningCollector(),
        strategy_spec=None,
        risk_cfg=None,
        meta={"extra": {"status": "running"}},
        diagnostic_report=None,
        diagnostic_path=None,
    )


def test_collect_and_write_diagnostics_writes_json_and_updates_meta(tmp_path: Path):
    service = BacktestDiagnosticsService()
    ctx = _make_ctx(tmp_path)
    result = curve_result(
        equity_curve=pd.DataFrame(
            {"trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]), "sum_net_value": [1.0, 1.1]}
        ),
        signal_stock_count=3,
    )
    fake_report = {
        "metrics": {"cum_return": 0.1},
        "issues": [{"issue_type": "slot_profit_concentration_high"}],
        "feedback_lines": ["收益过度集中于单一槽位"],
        "concentration": {"top1_slot_profit_share": 0.91, "trade_return_hhi": 0.27},
        "multi_start": None,
    }

    with patch("app.diagnostics_service.build_backtest_single_run_report", return_value=fake_report):
        service.collect_and_write(ctx, result, ensure_meta=lambda: ctx.meta)

    assert ctx.diagnostic_path is not None
    assert ctx.diagnostic_path.exists()
    assert json.loads(ctx.diagnostic_path.read_text(encoding="utf-8")) == fake_report
    assert ctx.meta["artifacts"]["diagnostics_path"] == str(ctx.diagnostic_path)
    assert ctx.meta["diagnostics"]["issue_count"] == 1
    assert ctx.meta["diagnostics"]["top1_slot_profit_share"] == 0.91


def test_print_final_summary_outputs_diagnostics_path(tmp_path: Path):
    outputs: list[str] = []
    summary = RunSummaryService()
    ctx = _make_ctx(tmp_path)
    ctx.raw_print = lambda *args: outputs.append(" ".join(str(a) for a in args))
    ctx.diagnostic_path = tmp_path / "run_meta" / "diag_run_diagnostics.json"
    ctx.diagnostic_report = {
        "issues": [{"issue_type": "multi_start_unstable"}],
        "feedback_lines": ["多起始点稳健性较差"],
    }

    result = curve_result(
        equity_curve=pd.DataFrame(
            {"trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]), "sum_net_value": [1.0, 1.1]}
        ),
        signal_stock_count=2,
    )

    summary.print_final_summary(ctx, result)

    text = "\n".join(outputs)
    assert "诊断文件:" in text
    assert "诊断问题数: 1" in text
    assert "诊断提示: 多起始点稳健性较差" in text


def test_summary_enrichment_failure_does_not_announce_session_completion(tmp_path: Path, monkeypatch) -> None:
    outputs: list[str] = []
    ctx = _make_ctx(tmp_path)
    ctx.raw_print = lambda *args: outputs.append(" ".join(str(value) for value in args))
    result = curve_result(
        equity_curve=pd.DataFrame(
            {"trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]), "sum_net_value": [1.0, 1.1]}
        )
    )

    def fail_market_summary(*args, **kwargs):
        raise RuntimeError("benchmark enrichment failed")

    monkeypatch.setattr("app.run_summary_service.build_market_state_summary_line", fail_market_summary)
    with pytest.raises(RuntimeError, match="benchmark enrichment failed"):
        RunSummaryService().print_final_summary(ctx, result)
    assert "全部任务完成" not in "\n".join(outputs)


def test_build_diagnostic_snapshot_filters_issue_types() -> None:
    snapshot = build_diagnostic_snapshot(
        {
            "issues": [{"issue_type": "multi_start_unstable"}, {"issue_type": ""}, "bad_item"],
            "feedback_lines": [" line_a ", "", "line_b"],
            "concentration": {"top1_slot_profit_share": 0.8},
            "multi_start": {"robust_score": -0.2},
        }
    )

    assert snapshot["issue_count"] == 3
    assert snapshot["issue_types"] == ["multi_start_unstable"]
    assert snapshot["feedback_lines"] == [" line_a ", "line_b"]
    assert snapshot["top1_slot_profit_share"] == 0.8
    assert snapshot["robust_score"] == -0.2


def test_resolve_multi_start_report_kwargs_coerces_and_defaults() -> None:
    cfg = SimpleNamespace(
        multi_start_step_days="15",
        multi_start_window_days="180",
        multi_start_max_starts="6",
        robust_lambda="0.25",
        robust_gamma="1.75",
    )

    kwargs = resolve_multi_start_report_kwargs(cfg, multi_start_enabled=True)

    assert kwargs == {
        "multi_start_enabled": True,
        "multi_start_step_days": 15,
        "multi_start_window_days": 180,
        "multi_start_max_starts": 6,
        "robust_lambda": 0.25,
        "robust_gamma": 1.75,
    }
    assert resolve_multi_start_report_kwargs(None, multi_start_enabled=False)["multi_start_enabled"] is False


def test_multi_start_rerun_cfg_disables_nested_diagnostics(tmp_path: Path) -> None:
    cfg = apply_config_overrides(
        get_config(reload=True), {"diagnostics.enabled": "1", "diagnostics.multi_start_enabled": "1"}
    )

    rerun_cfg = build_multi_start_rerun_cfg(cfg, root_dir=tmp_path)

    assert rerun_cfg.run.clear_outputs is False
    assert rerun_cfg.run.compute_metrics is False
    assert not hasattr(rerun_cfg.run, "fast_pipeline")
    assert rerun_cfg.run.quiet is True
    assert rerun_cfg.diagnostics.enabled is False
    assert rerun_cfg.diagnostics.multi_start_enabled is False
    assert rerun_cfg.paths.data_root == tmp_path
    assert rerun_cfg.paths.signal_data == tmp_path / "signal_data"


def test_run_multi_start_window_metrics_uses_session_runner_and_selector_config() -> None:
    cfg = apply_config_overrides(
        get_config(reload=True), {"diagnostics.enabled": "1", "diagnostics.multi_start_enabled": "1"}
    )
    result = curve_result(
        equity_curve=pd.DataFrame(
            {"trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]), "sum_net_value": [1.0, 1.1]}
        )
    )
    captured: list[tuple[object, dict[str, object]]] = []

    def _session_runner(*, cfg, overrides):
        captured.append((cfg, dict(overrides)))
        return SimpleNamespace(ctx=SimpleNamespace(meta={"extra": {"status": "completed"}}), result=result)

    metrics = run_multi_start_window_metrics(
        cfg=cfg, start_time="20240102", end_time="20240103", session_runner=_session_runner
    )

    assert captured == [
        (
            cfg,
            {
                "backtest.start_time": "20240102",
                "backtest.end_time": "20240103",
                "diagnostics.enabled": False,
                "diagnostics.multi_start_enabled": False,
            },
        )
    ]
    assert metrics["num_days"] == 2.0
    assert metrics["cum_return"] == pytest.approx(0.1)


def test_run_multi_start_window_metrics_surfaces_session_failure_reason() -> None:
    cfg = get_config(reload=True)

    def _session_runner(*, cfg, overrides):
        _ = cfg, overrides
        return SimpleNamespace(
            ctx=SimpleNamespace(meta={"extra": {"reason": "session_engine:v2: missing approval"}}), result=None
        )

    with pytest.raises(RuntimeError, match="session_engine:v2: missing approval"):
        run_multi_start_window_metrics(
            cfg=cfg, start_time="20240102", end_time="20240103", session_runner=_session_runner
        )


def test_multi_start_rerun_service_attaches_multi_start_summary(tmp_path: Path):
    ctx = _make_ctx(tmp_path)
    ctx.cfg.diagnostics.multi_start_enabled = True
    base_report = {
        "window": {"start_time": "20240101", "end_time": "20240131", "num_days": 2},
        "metrics": {"cum_return": 0.1},
        "trade_diagnostics": {"trade_count": 10.0, "avg_trade_return": 0.02, "stock_equal_avg_trade_return": 0.01},
        "concentration": {"top1_slot_profit_share": 0.3, "trade_return_hhi": 0.1},
        "multi_start": None,
        "issues": [],
        "feedback_lines": [],
    }
    merged_df = pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]), "sum_net_value": [1.0, 1.1]})
    result = curve_result(equity_curve=merged_df)
    windows = [("20240102", "20240103"), ("20240201", "20240202"), ("20240301", "20240304")]
    calls = []

    def session_runner(*, cfg, overrides):
        calls.append((cfg, overrides))
        return SimpleNamespace(result=result)

    service = BacktestDiagnosticsService(session_runner=session_runner)
    fake_summary = {
        "enabled": True,
        "window_count": 3,
        "robust_score": -0.1,
        "oos_gap": 0.2,
        "worst_cum_return": -0.05,
        "rows": [],
    }

    @contextmanager
    def _fake_tempdir(*args, **kwargs):
        assert kwargs["ignore_cleanup_errors"] is True
        temp_dir = tmp_path / "multi_start_tmp"
        temp_dir.mkdir(parents=True, exist_ok=True)
        yield str(temp_dir)

    def summarize(*, multi_start_runner, **kwargs):
        for start, end in windows:
            metrics = multi_start_runner(start, end)
            assert metrics["num_days"] == 2.0
            assert metrics["cum_return"] == pytest.approx(0.1)
        return fake_summary

    with patch("app.diagnostics_service.build_backtest_single_run_report", return_value=base_report):
        with patch("app.diagnostics.multi_start.tempfile.TemporaryDirectory", _fake_tempdir):
            with patch(
                "app.diagnostics.multi_start.build_backtest_multi_start_summary", side_effect=summarize
            ) as summary_mock:
                service.collect_and_write(ctx, result)

    report = ctx.diagnostic_report
    assert calls == [(ctx.cfg, {"backtest.start_time": start, "backtest.end_time": end}) for start, end in windows]
    assert report["multi_start"]["robust_score"] == -0.1
    assert summary_mock.call_args.kwargs["multi_start_enabled"] is True
    assert summary_mock.call_args.kwargs["multi_start_step_days"] == 20
    assert summary_mock.call_args.kwargs["multi_start_window_days"] == 250
    assert summary_mock.call_args.kwargs["multi_start_max_starts"] == 8
    assert summary_mock.call_args.kwargs["robust_lambda"] == 0.5
    assert summary_mock.call_args.kwargs["robust_gamma"] == 1.0
    issue_types = {item["issue_type"] for item in report["issues"]}
    assert "multi_start_unstable" in issue_types


@pytest.mark.parametrize("report_state", ["disabled", "write_failed"])
def test_report_configuration_and_write_failures_do_not_remove_result_observations(tmp_path, report_state) -> None:
    from core.iteration_diagnostics import build_iteration_diagnostics
    from tests_support.run_result_factory import ledger_execution

    ctx = _make_ctx(tmp_path)
    ctx.cfg.diagnostics.enabled = report_state != "disabled"
    equity = pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]), "sum_net_value": [1.0, 1.1]})
    result = curve_result(
        equity_curve=equity,
        execution=ledger_execution(fills_df=pd.DataFrame({"stock_code": ["AAA.SZ"], "commission": [1.0]})),
    )
    before = build_iteration_diagnostics(metrics={}, strategy_spec={}, run_diagnostics=result.diagnostics.values)
    with patch(
        "app.diagnostics_service.write_diagnostic_report", side_effect=OSError("report storage unavailable")
    ) as writer:
        BacktestDiagnosticsService().collect_and_write(ctx, result)
    assert writer.call_count == (1 if report_state == "write_failed" else 0)
    assert ctx.diagnostic_report is None
    after = build_iteration_diagnostics(metrics={}, strategy_spec={}, run_diagnostics=result.diagnostics.values)
    assert after == before
    assert after["selection"]["observations"]["fill_count"] == 1
    assert after["cost"]["observations"]["commission"] == 1.0
