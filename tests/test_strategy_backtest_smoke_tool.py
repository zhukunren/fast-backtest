from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

import tools.strategy_backtest_smoke as smoke


pytestmark = pytest.mark.unit


def test_discover_strategy_library_targets_skips_support_modules(tmp_path: Path) -> None:
    strategy_dir = tmp_path / "strategy_library" / "generated"
    strategy_dir.mkdir(parents=True)
    for name in ("__init__.py", "common.py", "_support.py", "demo.py"):
        (strategy_dir / name).write_text("# test\n", encoding="utf-8")

    targets = smoke.discover_strategy_library_targets([strategy_dir])

    assert [Path(target.path).name for target in targets] == ["demo.py"]


def test_select_targets_matches_name_module_and_web_folder() -> None:
    targets = [
        smoke.StrategyTarget("strategy_library.generated.alpha", "strategy_library", "strategy_library.generated.alpha", "a.py"),
        smoke.StrategyTarget("web:beta", "web", "web.strategy_library.beta.strategy", "web/strategy_library/beta/strategy.py"),
    ]

    selected = smoke.select_targets(targets, ["alpha", "beta"])

    assert [target.name for target in selected] == ["strategy_library.generated.alpha", "web:beta"]


def test_prepare_smoke_fixture_adds_moneyflow_index_and_board_data(tmp_path: Path) -> None:
    fixture = smoke.prepare_smoke_fixture(tmp_path / "sample")
    stock_path = fixture.sample_dir / "prices" / f"{smoke.DEFAULT_STOCK_CODE}.csv"
    index_path = fixture.sample_dir / "prices" / "000300.SH.csv"
    board_path = fixture.sample_dir / "prices" / "883300.TI.csv"

    stock_df = pd.read_csv(stock_path)

    assert set(smoke.DAILY_FIELDS).issubset(stock_df.columns)
    assert stock_df["stock_name"].eq("OFFLINE_SMOKE").all()
    assert index_path.is_file()
    assert board_path.is_file()
    assert fixture.board_member_dict["883300.TI"] == [smoke.DEFAULT_STOCK_CODE]


def test_extract_result_metrics_supports_current_run_result_contract() -> None:
    from backtest.decisions import SignalDecisionArtifacts
    from backtest.result import (
        CurveMetrics,
        CurvePayload,
        RunDiagnostics,
        RunIdentity,
        RunProvenance,
        RunRequestSummary,
        RunResult,
    )

    result = RunResult(
        schema_version=2,
        identity=RunIdentity(run_id="smoke-result"),
        request=RunRequestSummary(
            mode="curve",
            engine_id="legacy",
            start_time="20250102",
            end_time="20250331",
            signal_stock_count=1,
        ),
        payload=CurvePayload(
            engine_id="legacy",
            decision_artifacts=SignalDecisionArtifacts(),
            equity_curve=None,
            metrics=CurveMetrics(
                final_net_value=1.25,
                max_drawdown=0.08,
                actual_segment_trade_count=3,
                actual_segment_avg_trade_return=0.02,
                actual_segment_win_rate=0.6,
            ),
            execution=None,
        ),
        diagnostics=RunDiagnostics(values={}),
        timings_sec={},
        provenance=RunProvenance(),
        duration_sec=0.5,
    )

    assert smoke._extract_result_metrics(result) == {
        "final_net_value": 1.25,
        "max_drawdown": 0.08,
        "signal_stock_count": 1,
        "trade_count": 3,
    }


def test_write_reports_creates_json_and_csv(tmp_path: Path) -> None:
    payload = {
        "ok": True,
        "results": [
            {
                "name": "demo",
                "kind": "strategy_library",
                "module": "strategy_library.generated.demo",
                "path": "demo.py",
                "status": "no_signal",
                "duration_sec": 0.1,
                "error": "",
            }
        ],
    }

    json_out = tmp_path / "report.json"
    csv_out = tmp_path / "report.csv"
    smoke.write_reports(payload, json_out=json_out, csv_out=csv_out)

    assert json.loads(json_out.read_text(encoding="utf-8"))["ok"] is True
    assert "demo" in csv_out.read_text(encoding="utf-8-sig")


def test_main_writes_reports_with_patched_runner(monkeypatch, tmp_path: Path, capsys) -> None:
    target = smoke.StrategyTarget("demo", "strategy_library", "strategy_library.generated.demo", "demo.py")
    monkeypatch.setattr(smoke, "discover_strategy_library_targets", lambda _dirs: [target])
    monkeypatch.setattr(smoke, "discover_web_strategy_targets", lambda _web_dir: [])

    def _fake_run_strategy_smoke(targets, **kwargs):
        _ = kwargs
        return {
            "ok": True,
            "summary": {"total": len(list(targets)), "completed": 0, "no_signal": 1, "failed": 0},
            "results": [
                {
                    "name": "demo",
                    "kind": "strategy_library",
                    "module": "strategy_library.generated.demo",
                    "path": "demo.py",
                    "status": "no_signal",
                    "duration_sec": 0.01,
                    "error": "",
                }
            ],
        }

    monkeypatch.setattr(smoke, "run_strategy_smoke", _fake_run_strategy_smoke)
    json_out = tmp_path / "smoke.json"
    csv_out = tmp_path / "smoke.csv"

    rc = smoke.main(["--no-web", "--json-out", str(json_out), "--csv-out", str(csv_out)])

    assert rc == 0
    assert json.loads(json_out.read_text(encoding="utf-8"))["summary"]["no_signal"] == 1
    assert "demo" in csv_out.read_text(encoding="utf-8-sig")
    assert '"ok": true' in capsys.readouterr().out
