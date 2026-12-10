from __future__ import annotations

import json
import sys
from importlib import import_module
from pathlib import Path
from types import SimpleNamespace

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import tools.profile_backtest as profile_backtest
from tests_support.run_result_factory import curve_result


def test_stage_measurements_have_the_same_units_in_json_console_and_old_budgets():
    from backtest.orchestration.mode_runners import StageTimer
    from tools.performance_budget import _stage_timings

    timer = StageTimer(enabled=True)
    old_fields = {"panel_load": 0.25, "panel_parallel_scratch_bytes": 6442450944, "panel_parallel_workers": 24}
    timer.add_many(old_fields)
    assert timer.snapshot() == {"panel_load": 0.25}
    assert timer.counts == {"panel_parallel_workers": 24}
    assert timer.bytes_by_name == {"panel_parallel_scratch_bytes": 6442450944}
    assert timer.summary() == [
        "panel_load=0.25s",
        "panel_parallel_scratch_bytes=6442450944 B",
        "panel_parallel_workers=24",
    ]
    assert _stage_timings({"profile": {"stage_timings_sec": old_fields}}) == timer.snapshot()


def test_stock_coverage_distinguishes_loaded_symbols_from_signals_and_deduplicates_requests():
    from core.runtime.measurements import stock_coverage

    assert stock_coverage(["C", "A", "B", "A"], ["B"]) == {
        "requested_stock_count": 3,
        "loaded_stock_count": 1,
        "missing_stock_count": 2,
        "missing_stock_codes": ["A", "C"],
    }


def test_panel_real_report_exposes_the_observed_load_set(tmp_path):
    from app.offline_smoke_service import (
        OFFLINE_SMOKE_STOCK_CODE,
        materialize_offline_smoke_data,
        offline_smoke_environment,
    )

    materialize_offline_smoke_data(tmp_path)
    with offline_smoke_environment(tmp_path):
        report = profile_backtest._profile_panel_real(
            {"start_date": "20250102", "end_date": "20250331", "stock_codes": f"{OFFLINE_SMOKE_STOCK_CODE},300999.SZ"}
        )
    assert report["requested_stock_count"] == 2
    assert report["loaded_stock_count"] == report["signal_stock_count"] == 1
    assert report["missing_stock_codes"] == ["300999.SZ"]
    assert report["missing_stock_count"] == 1


def test_profile_backtest_writes_structured_stage_timings_json(tmp_path, monkeypatch) -> None:
    fake_result = {
        "case": "offline_smoke",
        "elapsed_sec": 1.25,
        "duration_sec": 1.2,
        "signal_stock_count": 3,
        "final_net_value": 1.08,
        "stage_timings_sec": {"run_signal_pipeline": 0.4, "merge_net_value": 0.2},
    }
    monkeypatch.setattr(profile_backtest, "_run_case", lambda case, **kwargs: fake_result)

    out_path = tmp_path / "profile.json"
    rc = profile_backtest.main(["--case", "offline_smoke", "--json-out", str(out_path)])

    assert rc == 0
    payload = json.loads(out_path.read_text(encoding="utf-8"))
    assert payload["case"] == "offline_smoke"
    assert payload["stage_timings_sec"] == {"run_signal_pipeline": 0.4, "merge_net_value": 0.2}


def test_profile_offline_smoke_enables_stage_timing(monkeypatch) -> None:
    calls: list[dict[str, object]] = []

    def _fake_run_offline_smoke_backtest(*, profile_timing: bool = False, price_cache_mode: str = "none"):
        calls.append({"profile_timing": bool(profile_timing), "price_cache_mode": price_cache_mode})
        return SimpleNamespace(
            setup_elapsed_sec=0.03,
            backtest_elapsed_sec=0.5,
            price_cache_mode=price_cache_mode,
            result=curve_result(
                equity_curve=pd.DataFrame({"sum_net_value": [1.01]}),
                duration_sec=0.5,
                signal_stock_count=1,
                timings_sec={"run_signal_pipeline": 0.2},
            ),
        )

    monkeypatch.setitem(
        sys.modules,
        "app.offline_smoke_service",
        SimpleNamespace(run_offline_smoke_backtest=_fake_run_offline_smoke_backtest),
    )

    payload = profile_backtest._profile_offline_smoke()

    assert calls == [{"profile_timing": True, "price_cache_mode": "none"}]
    assert payload["setup_elapsed_sec"] == 0.03
    assert payload["backtest_elapsed_sec"] == 0.5
    assert payload["price_cache_mode"] == "none"
    assert payload["stage_timings_sec"] == {"run_signal_pipeline": 0.2}


def test_profile_parquet_snapshot_stock_codes_come_from_manifest(tmp_path) -> None:
    panel_path = tmp_path / "stock_daily.parquet"
    panel_path.with_suffix(".manifest.json").write_text(
        json.dumps(
            {"symbol_coverage": [{"stock_code": "600001.SH"}, {"stock_code": "000001.SZ"}, {"stock_code": "830001.BJ"}]}
        ),
        encoding="utf-8",
    )
    cfg = SimpleNamespace(
        panel=SimpleNamespace(source="parquet", path=str(panel_path)),
        paths=SimpleNamespace(repo_root=tmp_path),
        backtest=SimpleNamespace(exclude_bj=True, universe_prefixes=("00", "60")),
    )

    stock_codes = profile_backtest._resolve_panel_profile_stock_codes(cfg, raw_stock_codes="", stock_limit=1)

    assert stock_codes == ("000001.SZ",)


def test_profile_panel_real_uses_panel_stock_codes_and_enables_stage_timing(monkeypatch) -> None:
    import strategies.api

    context_module = import_module("backtest.context")

    calls: dict[str, object] = {}
    cfg = SimpleNamespace(
        backtest=SimpleNamespace(start_time="20240101", end_time="20240131", offset_days=0),
        run=SimpleNamespace(build_topn_trade_segments_report=False),
        performance=SimpleNamespace(state_machine_jit=True, net_value_jit=True),
        panel=SimpleNamespace(source="parquet", path="data/panel_cache/stock_daily"),
        strategy=SimpleNamespace(module="strategy_library.generated.demo"),
    )

    def _fake_apply_config_overrides(base_cfg, overrides):
        calls["overrides"] = dict(overrides)
        return base_cfg

    monkeypatch.setattr(profile_backtest, "_warm_offline_smoke_imports", lambda: None)
    monkeypatch.setattr(
        profile_backtest,
        "_resolve_panel_profile_stock_codes",
        lambda cfg, raw_stock_codes, stock_limit: ("300001.SZ", "300002.SZ"),
    )
    monkeypatch.setitem(
        sys.modules,
        "config",
        SimpleNamespace(apply_config_overrides=_fake_apply_config_overrides, get_config=lambda reload=False: cfg),
    )
    monkeypatch.setitem(
        sys.modules,
        "core.contracts.execution",
        SimpleNamespace(get_execution_policy=lambda cfg: SimpleNamespace(name="policy")),
    )
    monkeypatch.setitem(
        sys.modules,
        "runtime_lifecycle.reset",
        SimpleNamespace(reset_runtime_state=lambda **kwargs: calls.setdefault("reset", kwargs)),
    )
    strategy = SimpleNamespace(build_panel_features=lambda panel: panel, build_panel_signals=lambda panel: panel)
    descriptor = SimpleNamespace(
        strategy=strategy, spec=SimpleNamespace(name="spec"), risk_control=SimpleNamespace(name="risk")
    )
    monkeypatch.setattr(strategies.api, "load_strategy_descriptor", lambda module: descriptor)

    prepared = object()

    def _fake_prepare(**kwargs):
        calls["prepare_kwargs"] = kwargs
        return prepared

    monkeypatch.setattr(context_module, "prepare_backtest", _fake_prepare)

    def _fake_run_backtest(actual_prepared, **kwargs):
        assert actual_prepared is prepared
        calls["run_kwargs"] = kwargs
        return curve_result(
            equity_curve=pd.DataFrame({"sum_net_value": [1.02]}),
            duration_sec=0.3,
            signal_stock_count=2,
            timings_sec={"backtest_all_stocks": 0.2},
        )

    monkeypatch.setitem(
        sys.modules, "backtest.orchestration", SimpleNamespace(run_prepared_backtest=_fake_run_backtest)
    )

    payload = profile_backtest._profile_panel_real(
        {
            "stock_limit": "2",
            "stock_codes": "",
            "start_date": "",
            "end_date": "",
            "panel_source": "parquet",
            "panel_path": "data/panel_cache/stock_daily",
            "strategy_module": "",
            "build_topn_trade_segments": True,
            "jit": "",
        }
    )

    assert calls["overrides"]["run.profile_timing"] is True
    assert calls["overrides"]["run.build_topn_trade_segments_report"] is True
    assert calls["overrides"]["panel.source"] == "parquet"
    assert calls["reset"] == {"clear_strategy_cache": True}
    assert calls["prepare_kwargs"]["stock_code_list"] == ("300001.SZ", "300002.SZ")
    assert calls["prepare_kwargs"]["strategy_descriptor"] is descriptor
    assert calls["prepare_kwargs"]["strategy"] is descriptor.strategy
    assert calls["run_kwargs"] == {"run_id": "profile_panel_real"}
    assert payload["case"] == "panel_real"
    assert payload["stock_count"] == 2
    assert payload["stage_timings_sec"] == {"backtest_all_stocks": 0.2}
