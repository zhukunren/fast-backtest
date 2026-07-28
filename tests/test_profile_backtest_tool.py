from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import tools.profile_backtest as profile_backtest
from tests_support.run_result_factory import curve_result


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

    def _fake_run_offline_smoke_backtest(
        *,
        profile_timing: bool = False,
        price_cache_mode: str = "none",
    ):
        calls.append(
            {
                "profile_timing": bool(profile_timing),
                "price_cache_mode": price_cache_mode,
            }
        )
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

    monkeypatch.setitem(sys.modules, "tests_support.offline_smoke_support", SimpleNamespace(
        run_offline_smoke_backtest=_fake_run_offline_smoke_backtest
    ))

    payload = profile_backtest._profile_offline_smoke()

    assert calls == [{"profile_timing": True, "price_cache_mode": "memory"}]
    assert payload["setup_elapsed_sec"] == 0.03
    assert payload["backtest_elapsed_sec"] == 0.5
    assert payload["price_cache_mode"] == "memory"
    assert payload["stage_timings_sec"] == {"run_signal_pipeline": 0.2}


def test_profile_parquet_snapshot_stock_codes_come_from_manifest(tmp_path) -> None:
    panel_path = tmp_path / "stock_daily.parquet"
    panel_path.with_suffix(".manifest.json").write_text(
        json.dumps(
            {
                "symbol_coverage": [
                    {"stock_code": "600001.SH"},
                    {"stock_code": "000001.SZ"},
                    {"stock_code": "830001.BJ"},
                ]
            }
        ),
        encoding="utf-8",
    )
    cfg = SimpleNamespace(
        panel=SimpleNamespace(source="parquet", path=str(panel_path)),
        paths=SimpleNamespace(repo_root=tmp_path),
        backtest=SimpleNamespace(exclude_bj=True, universe_prefixes=("00", "60")),
    )

    stock_codes = profile_backtest._resolve_mysql_profile_stock_codes(
        cfg,
        raw_stock_codes="",
        stock_limit=1,
    )

    assert stock_codes == ("000001.SZ",)


def test_profile_mysql_real_uses_mysql_stock_codes_and_enables_stage_timing(monkeypatch) -> None:
    import strategies.api

    calls: dict[str, object] = {}
    cfg = SimpleNamespace(
        backtest=SimpleNamespace(start_time="20240101", end_time="20240131", offset_days=0),
        run=SimpleNamespace(build_topn_trade_segments_report=False),
        joblib=SimpleNamespace(n_jobs=2),
        performance=SimpleNamespace(state_machine_jit=True, net_value_jit=True),
        panel=SimpleNamespace(
            source="off",
            table="stock_daily_all",
            path="data/panel_cache/stock_daily",
            batch_codes=0,
            read_workers=1,
            inject_market_rank=False,
        ),
        strategy=SimpleNamespace(module="strategy_library.generated.demo"),
        mysql=SimpleNamespace(stock_db="stock_data_qfq"),
    )

    def _fake_apply_config_overrides(base_cfg, overrides):
        calls["overrides"] = dict(overrides)
        return base_cfg

    monkeypatch.setattr(profile_backtest, "_warm_offline_smoke_imports", lambda: None)
    monkeypatch.setattr(
        profile_backtest,
        "_resolve_mysql_profile_stock_codes",
        lambda cfg, raw_stock_codes, stock_limit: ("300001.SZ", "300002.SZ"),
    )
    monkeypatch.setitem(
        sys.modules,
        "config",
        SimpleNamespace(
            apply_config_overrides=_fake_apply_config_overrides,
            get_config=lambda reload=False: cfg,
        ),
    )
    monkeypatch.setitem(
        sys.modules,
        "core.execution_policy",
        SimpleNamespace(get_execution_policy=lambda cfg: SimpleNamespace(name="policy")),
    )
    monkeypatch.setitem(
        sys.modules,
        "runtime_lifecycle.reset",
        SimpleNamespace(reset_runtime_state=lambda **kwargs: calls.setdefault("reset", kwargs)),
    )
    strategy = SimpleNamespace(trade_function=lambda df: df)
    descriptor = SimpleNamespace(
        strategy=strategy,
        spec=SimpleNamespace(name="spec"),
        risk_control=SimpleNamespace(name="risk"),
    )
    monkeypatch.setattr(
        strategies.api,
        "load_strategy_descriptor",
        lambda module: descriptor,
    )

    def _fake_run_backtest(*args, **kwargs):
        calls["run_args"] = args
        calls["run_kwargs"] = kwargs
        return curve_result(
            equity_curve=pd.DataFrame({"sum_net_value": [1.02]}),
            duration_sec=0.3,
            signal_stock_count=2,
            timings_sec={"backtest_all_stocks": 0.2},
        )

    monkeypatch.setitem(
        sys.modules,
        "backtest.orchestration",
        SimpleNamespace(run_backtest=_fake_run_backtest),
    )

    payload = profile_backtest._profile_mysql_real(
        {
            "stock_limit": "2",
            "stock_codes": "",
            "start_date": "",
            "end_date": "",
            "n_jobs": "",
            "panel_source": "parquet",
            "panel_table": "stock_daily_all",
            "panel_path": "data/panel_cache/stock_daily",
            "panel_batch_codes": 250,
            "panel_read_workers": 4,
            "panel_inject_market_rank": True,
            "strategy_module": "",
            "build_topn_trade_segments": True,
            "jit": "",
        }
    )

    assert calls["overrides"]["run.profile_timing"] is True
    assert calls["overrides"]["run.build_topn_trade_segments_report"] is True
    assert calls["overrides"]["panel.source"] == "parquet"
    assert calls["overrides"]["panel.batch_codes"] == 250
    assert calls["overrides"]["panel.read_workers"] == 4
    assert calls["overrides"]["panel.inject_market_rank"] is True
    assert calls["reset"] == {"clear_strategy_cache": True}
    assert calls["run_kwargs"]["stock_code_list"] == ("300001.SZ", "300002.SZ")
    assert calls["run_kwargs"]["strategy_descriptor"] is descriptor
    assert calls["run_kwargs"]["strategy"] is descriptor.strategy
    assert payload["case"] == "mysql_real"
    assert payload["stock_count"] == 2
    assert payload["stage_timings_sec"] == {"backtest_all_stocks": 0.2}
