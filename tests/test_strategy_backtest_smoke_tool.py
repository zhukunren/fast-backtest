from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

import tools.strategy_backtest_smoke as smoke
from tests_support.run_result_factory import curve_result


pytestmark = pytest.mark.unit


def test_discover_strategy_library_targets_skips_support_modules(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(smoke, "ROOT", tmp_path)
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


def test_dynamic_target_weight_smoke_uses_the_curve_execution_contract(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from backtest import orchestration

    target = smoke.StrategyTarget(
        "strategy_library.generated.target_weight_reference",
        "strategy_library",
        "strategy_library.generated.target_weight_reference",
        str(Path("strategy_library/generated/target_weight_reference.py").resolve()),
    )
    fixture = smoke.prepare_smoke_fixture(tmp_path / "fixture")
    captured: dict[str, object] = {}

    def fake_run_backtest(*args, **kwargs):
        _ = args
        captured["cfg"] = kwargs["cfg"]
        return curve_result(
            engine_id="target_weight",
            equity_curve=pd.DataFrame(
                {
                    "trade_date": pd.to_datetime(["2025-01-02"]),
                    "sum_net_value": [1.0],
                }
            ),
        )

    monkeypatch.setattr(orchestration, "run_backtest", fake_run_backtest)

    result = smoke._run_target_backtest(
        target,
        fixture=fixture,
        output_root=tmp_path / "output",
        start="20250102",
        end="20250331",
        quiet=True,
    )

    cfg = captured["cfg"]
    assert result.status == "completed"
    assert cfg.portfolio.engine == "target_weight"
    assert cfg.run.run_mode == "curve"
    assert cfg.run.signal_available_at == "after_close"
    assert cfg.run.exec_buy_timing == "next_open"
    assert cfg.run.exec_sell_timing == "next_open"
    assert cfg.run.exec_shift_t1 is True
    assert cfg.run.exec_allow_intraday is False
    assert cfg.run.exec_allow_after_hours_fixed_price_sell is False
    assert cfg.trade_constraints.enable_volume_limit is False
