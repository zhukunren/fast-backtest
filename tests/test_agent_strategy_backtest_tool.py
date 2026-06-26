from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import tools.agent_strategy_backtest as agent_strategy_backtest


pytestmark = pytest.mark.unit


GOOD_STRATEGY_SOURCE = '''
STRATEGY_META = {
    "sort_spec": ["-score"],
    "portfolio_num_j": 2,
    "portfolio_num_i": 2,
}

def trade_function(df):
    df = df.sort_values("trade_date").copy()
    df["score"] = 1.0
    buy_cond = (df["close"] > df["open"]).fillna(False)
    sell_cond = (df["close"] < df["open"]).fillna(False)
    return df
'''


def _patch_roots(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(agent_strategy_backtest, "ROOT", tmp_path)
    monkeypatch.setattr(agent_strategy_backtest, "GENERATED_DIR", tmp_path / "strategy_library" / "generated")
    monkeypatch.setattr(agent_strategy_backtest, "DEFAULT_OUTPUT_ROOT", tmp_path / "output" / "agent_strategy_runs")


def test_agent_strategy_backtest_rejects_non_generated_strategy_by_default(tmp_path, monkeypatch) -> None:
    _patch_roots(monkeypatch, tmp_path)
    custom_path = tmp_path / "strategy_library" / "custom" / "demo.py"
    custom_path.parent.mkdir(parents=True)
    custom_path.write_text(GOOD_STRATEGY_SOURCE, encoding="utf-8")

    result = agent_strategy_backtest.run_agent_strategy_backtest(
        module_or_path="strategy_library.custom.demo",
        start_time="20240101",
        end_time="20240131",
        output_dir=tmp_path / "run",
    )

    assert result["ok"] is False
    assert result["status"] == "precheck_failed"
    assert result["precheck"]["in_generated"] is False
    assert result["precheck"]["issues"][0]["code"] == "strategy_scope_violation"


def test_agent_strategy_backtest_static_failure_skips_runtime(tmp_path, monkeypatch) -> None:
    _patch_roots(monkeypatch, tmp_path)
    strategy_path = tmp_path / "strategy_library" / "generated" / "bad.py"
    strategy_path.parent.mkdir(parents=True)
    strategy_path.write_text(
        "from config import get_config\n\ndef trade_function(df):\n    get_config()\n    return df\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(
        agent_strategy_backtest,
        "_load_runtime_deps",
        lambda: pytest.fail("runtime should not run after static check failure"),
    )

    result = agent_strategy_backtest.run_agent_strategy_backtest(
        module_or_path="strategy_library.generated.bad",
        start_time="20240101",
        end_time="20240131",
        output_dir=tmp_path / "run",
    )

    assert result["ok"] is False
    assert result["status"] == "static_check_failed"
    assert any(
        issue["code"] == "forbidden_global_config"
        for report in result["static_check"]["reports"]
        for issue in report["issues"]
    )
    assert (tmp_path / "run" / "summary.json").exists()


def test_agent_strategy_backtest_success_writes_artifacts_and_evaluates_objective(tmp_path, monkeypatch) -> None:
    _patch_roots(monkeypatch, tmp_path)
    strategy_path = tmp_path / "strategy_library" / "generated" / "agent_demo.py"
    strategy_path.parent.mkdir(parents=True)
    strategy_path.write_text(GOOD_STRATEGY_SOURCE, encoding="utf-8")

    seen: dict[str, object] = {}

    class _FakeStrategy:
        STRATEGY_META = {
            "sort_spec": ["-score"],
            "portfolio_num_j": 2,
            "portfolio_num_i": 2,
        }

    class _FakeResult:
        mode = "curve"
        final_net_value = 5.25
        max_drawdown = 0.30
        signal_stock_count = 12
        duration_sec = 1.5
        actual_segment_trade_count = 20
        actual_segment_avg_trade_return = 0.08
        actual_segment_win_rate = 0.60

        def stage_timings_or_empty(self):
            return {"portfolio": 0.2}

    def _fake_get_config(*, reload=False):
        seen["reload"] = reload
        return SimpleNamespace()

    def _fake_run(base_cfg, overrides, raw_print, print_summary):
        seen["base_cfg"] = base_cfg
        seen["overrides"] = dict(overrides)
        assert print_summary is False
        raw_print("suppressed")
        return SimpleNamespace(
            ctx=SimpleNamespace(
                run_id="run-001",
                tag_log_path=tmp_path / "run" / "runtime" / "logs" / "backtest_run-001.log",
                run_meta_dir=tmp_path / "run" / "runtime" / "run_meta",
            ),
            strategy=_FakeStrategy(),
            result=_FakeResult(),
        )

    monkeypatch.setattr(agent_strategy_backtest, "_load_runtime_deps", lambda: (_fake_get_config, _fake_run))

    result = agent_strategy_backtest.run_agent_strategy_backtest(
        module_or_path="strategy_library.generated.agent_demo",
        start_time="20240101",
        end_time="20240131",
        output_dir=tmp_path / "run",
        panel_source="parquet",
        n_jobs="2",
        min_return=4.0,
        max_drawdown=0.35,
        min_win_rate=0.55,
        min_slots=(2, 2),
    )

    assert result["ok"] is True
    assert result["run_id"] == "run-001"
    assert result["metrics"]["cum_return"] == pytest.approx(4.25)
    assert result["objective"]["passed"] is True
    assert seen["overrides"]["panel.source"] == "parquet"
    assert seen["overrides"]["joblib.n_jobs"] == 2
    assert seen["overrides"]["paths.signal_data"] == "signal_data"
    assert json.loads((tmp_path / "run" / "summary.json").read_text(encoding="utf-8"))["ok"] is True
    assert (tmp_path / "run" / "overrides.json").exists()
    assert (tmp_path / "run" / "metrics.json").exists()
    assert (tmp_path / "run" / "objective.json").exists()


def test_agent_strategy_backtest_cli_rejects_sensitive_overrides(tmp_path, capsys) -> None:
    json_out = tmp_path / "summary.json"

    rc = agent_strategy_backtest.main(
        [
            "--module",
            "strategy_library.generated.agent_demo",
            "--start-time",
            "20240101",
            "--end-time",
            "20240131",
            "--override",
            "mysql.password=secret",
            "--json-out",
            str(json_out),
        ]
    )

    stdout_payload = json.loads(capsys.readouterr().out)
    file_payload = json.loads(json_out.read_text(encoding="utf-8"))
    assert rc == 1
    assert stdout_payload["status"] == "argument_failed"
    assert "sensitive override" in stdout_payload["reason"]
    assert file_payload == stdout_payload
