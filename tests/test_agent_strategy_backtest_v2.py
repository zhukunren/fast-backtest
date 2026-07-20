from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import tools.agent_strategy_backtest as agent_strategy_backtest


pytestmark = pytest.mark.unit


def _patch_roots(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(agent_strategy_backtest, "ROOT", tmp_path)
    monkeypatch.setattr(
        agent_strategy_backtest,
        "GENERATED_DIR",
        tmp_path / "strategy_library" / "generated",
    )
    monkeypatch.setattr(
        agent_strategy_backtest,
        "DEFAULT_OUTPUT_ROOT",
        tmp_path / "output" / "agent_strategy_runs",
    )


def test_schema_v2_assess_maps_win_rate_and_writes_summary(tmp_path, monkeypatch) -> None:
    from backtest.decisions import SignalDecisionArtifacts
    from backtest.result import (
        AssessPayload,
        RunDiagnostics,
        RunIdentity,
        RunProvenance,
        RunRequestSummary,
        RunResult,
    )

    _patch_roots(monkeypatch, tmp_path)
    strategy_path = tmp_path / "strategy_library" / "generated" / "weekly_assess.py"
    strategy_path.parent.mkdir(parents=True)
    strategy_path.write_text("def trade_function(df):\n    return df\n", encoding="utf-8")

    summary_df = pd.DataFrame(
        [
            {
                "评估股票数": 4,
                "交易笔数": 20,
                "未加权交易笔数": 20,
                "收益率为正的交易笔数": 13,
                "收益率为负的交易笔数": 7,
                "收益率为0的交易笔数": 0,
                "胜率": 0.65,
                "未加权平均每笔收益率": 0.04,
                "按股票等权平均单笔收益率": 0.03,
                "单笔平均收益率": 0.04,
                "单笔平均收益率*交易笔数": 0.8,
                "控仓加权交易权重": 20.0,
                "TopN后交易段交易笔数": 10,
                "TopN后交易段平均每笔收益率": 0.06,
                "TopN后交易段胜率": 0.7,
                "可空指标": float("nan"),
            }
        ]
    )
    schema_v2_result = RunResult(
        schema_version=2,
        identity=RunIdentity(run_id="run-assess"),
        request=RunRequestSummary(
            mode="assess",
            engine_id="legacy",
            start_time="20240101",
            end_time="20260717",
            signal_stock_count=4,
        ),
        payload=AssessPayload(
            engine_id="legacy",
            summary_df=summary_df,
            decision_artifacts=SignalDecisionArtifacts(),
            execution=None,
        ),
        diagnostics=RunDiagnostics(values={}),
        timings_sec={"batch": 0.25},
        provenance=RunProvenance(),
        duration_sec=1.5,
    )
    strategy = SimpleNamespace(
        STRATEGY_META={
            "sort_spec": ["-score"],
            "portfolio_num_j": 1,
            "portfolio_num_i": 2,
        }
    )

    def _fake_run(base_cfg, overrides, raw_print, print_summary):
        return SimpleNamespace(
            ctx=SimpleNamespace(run_id="run-assess", tag_log_path="", run_meta_dir="", meta={}),
            strategy=strategy,
            result=schema_v2_result,
        )

    monkeypatch.setattr(
        agent_strategy_backtest,
        "_load_runtime_deps",
        lambda: (lambda **kwargs: SimpleNamespace(), _fake_run),
    )

    result = agent_strategy_backtest.run_agent_strategy_backtest(
        module_or_path="strategy_library.generated.weekly_assess",
        start_time="20240101",
        end_time="20260717",
        output_dir=tmp_path / "run",
        skip_static_check=True,
        min_win_rate=0.65,
    )

    assert result["metrics"]["mode"] == "assess"
    assert result["metrics"]["actual_segment_trade_count"] == 20
    assert result["metrics"]["actual_segment_avg_trade_return"] == pytest.approx(0.04)
    assert result["metrics"]["actual_segment_win_rate"] == pytest.approx(0.65)
    assert result["metrics"]["assess_trade_count"] == 20
    assert result["metrics"]["assess_win_rate"] == pytest.approx(0.65)
    assert result["metrics"]["topn_trade_count"] == 10
    assert result["metrics"]["topn_win_rate"] == pytest.approx(0.7)
    assert result["objective"]["passed"] is True
    assess_summary_path = Path(result["artifacts"]["assess_summary_path"])
    assert assess_summary_path == tmp_path / "run" / "assess_summary.json"
    assess_summary = json.loads(assess_summary_path.read_text(encoding="utf-8"))
    assert "胜率" in assess_summary["columns"]
    assert assess_summary["records"][0]["胜率"] == pytest.approx(0.65)
    assert assess_summary["records"][0]["可空指标"] is None
    assert result["assess_summary_path"] == str(assess_summary_path)


def test_schema_v2_curve_metrics_are_projected() -> None:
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
        identity=RunIdentity(run_id="run-curve"),
        request=RunRequestSummary(
            mode="curve",
            engine_id="legacy",
            start_time="20240101",
            end_time="20260717",
            signal_stock_count=12,
        ),
        payload=CurvePayload(
            engine_id="legacy",
            decision_artifacts=SignalDecisionArtifacts(),
            equity_curve=None,
            metrics=CurveMetrics(
                final_net_value=2.5,
                max_drawdown=0.2,
                actual_segment_trade_count=30,
                actual_segment_avg_trade_return=0.05,
                actual_segment_win_rate=0.6,
            ),
            execution=None,
        ),
        diagnostics=RunDiagnostics(values={}),
        timings_sec={"portfolio": 0.4},
        provenance=RunProvenance(),
        duration_sec=2.0,
    )

    metrics = agent_strategy_backtest._metrics_from_result(result)

    assert metrics["mode"] == "curve"
    assert metrics["final_net_value"] == pytest.approx(2.5)
    assert metrics["cum_return"] == pytest.approx(1.5)
    assert metrics["max_drawdown"] == pytest.approx(0.2)
    assert metrics["signal_stock_count"] == 12
    assert metrics["actual_segment_trade_count"] == 30
    assert metrics["actual_segment_win_rate"] == pytest.approx(0.6)
    assert metrics["stage_timings_sec"] == {"portfolio": 0.4}


def test_mysql_cli_parameters_parse() -> None:
    args = agent_strategy_backtest.build_arg_parser().parse_args(
        [
            "--module",
            "strategy_library.generated.weekly_assess",
            "--start-time",
            "20240101",
            "--end-time",
            "20260717",
            "--mysql-stock-db",
            "stock_week_data",
            "--mysql-daily-fields",
            "amount,pct_chg",
        ]
    )

    assert args.mysql_stock_db == "stock_week_data"
    assert args.mysql_daily_fields == "amount,pct_chg"


def test_agent_run_manifest_cli_parameter_parses() -> None:
    args = agent_strategy_backtest.build_arg_parser().parse_args(
        [
            "--module",
            "strategy_library.generated.weekly_assess",
            "--start-time",
            "20240101",
            "--end-time",
            "20260717",
            "--agent-run-manifest",
            "output/paper/agent-run.json",
        ]
    )

    assert args.agent_run_manifest == "output/paper/agent-run.json"


def test_main_forwards_mysql_cli_parameters(monkeypatch, capsys) -> None:
    seen: dict[str, object] = {}

    def _fake_run(**kwargs):
        seen.update(kwargs)
        return {"ok": True, "output_dir": ""}

    monkeypatch.setattr(agent_strategy_backtest, "run_agent_strategy_backtest", _fake_run)

    rc = agent_strategy_backtest.main(
        [
            "--module",
            "strategy_library.generated.weekly_assess",
            "--start-time",
            "20240101",
            "--end-time",
            "20260717",
            "--mysql-stock-db",
            "stock_week_data",
            "--mysql-daily-fields",
            "amount,pct_chg",
        ]
    )

    assert rc == 0
    assert seen["mysql_stock_db"] == "stock_week_data"
    assert seen["mysql_daily_fields"] == "amount,pct_chg"
    assert json.loads(capsys.readouterr().out)["ok"] is True


@pytest.mark.parametrize(
    ("mysql_stock_db", "mysql_daily_fields"),
    [
        ("stock-week-data", None),
        ("", None),
        (None, "amount,pct-chg"),
        (None, "amount;drop_table"),
    ],
)
def test_invalid_first_class_mysql_identifiers_are_rejected(
    tmp_path,
    mysql_stock_db,
    mysql_daily_fields,
) -> None:
    with pytest.raises(ValueError, match="MySQL identifier"):
        agent_strategy_backtest.build_backtest_overrides(
            module="strategy_library.generated.weekly_assess",
            start_time="20240101",
            end_time="20260717",
            output_dir=tmp_path / "run",
            panel_source="off",
            panel_path="",
            n_jobs="1",
            profile_timing=False,
            mysql_stock_db=mysql_stock_db,
            mysql_daily_fields=mysql_daily_fields,
        )
