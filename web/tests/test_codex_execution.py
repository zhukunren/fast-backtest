from __future__ import annotations

import json
from uuid import uuid4

import pytest

from web import codex_service as service
from web.codex_contract import fixed_candidate, qualified, single_template, valid_backtest, validate_candidate
from web.tests import test_codex_service as fixtures
from web.tests.test_codex_service import ROOT, TASK

task = fixtures.task
request_data = fixtures.request_data
candidate = fixtures.candidate


@pytest.mark.integration
@pytest.mark.parametrize(
    "engine,mode",
    [
        (engine, mode)
        for engine in ("legacy", "slot", "slot_broker", "broker", "target_weight")
        for mode in ("curve", "assess")
    ]
    + [("fixed_rebalance", "curve"), (None, "single")],
)
def test_web_authoring_runner_produces_real_canonical_summary(task, request_data, candidate, monkeypatch, engine, mode):
    from app.offline_smoke_service import materialize_offline_smoke_data, offline_smoke_environment
    from web.backtest_queue import WebWorkerSettings

    lease, temporary = task
    sample = temporary / "prices"
    materialize_offline_smoke_data(sample)
    # Stock readers require the configured daily fields in addition to OHLCV.
    import pandas as pd

    price_path = sample / "prices/300001.SZ.csv"
    prices = pd.read_csv(price_path).sort_values("trade_date", kind="mergesort")
    prices["amount"] = prices["close"] * prices["volume"]
    prices["net_mf_amount"] = 0.0
    prices["pre_close"] = prices["close"].shift(1).fillna(prices["open"])
    prices["pct_chg"] = (prices["close"] / prices["pre_close"] - 1) * 100
    prices.to_csv(price_path, index=False)
    source_path = ROOT / "strategy_library/generated" / ("web_test_" + uuid4().hex + ".py")
    output = ROOT / "output/codex_web_runs" / ("test_" + uuid4().hex)
    source_path.write_bytes((ROOT / "strategy_library/builtin/offline_smoke.py").read_bytes())
    request = {
        **request_data,
        "start_date": "20250102",
        "end_date": "20250331",
        "min_return": 0,
        "max_drawdown": None,
        "min_win_rate": None,
    }
    request.update(portfolio_engine=engine, run_mode=mode)
    if mode == "assess":
        request.update(min_return=None, min_win_rate=0)
    if engine in {"fixed_rebalance", "target_weight"} or mode == "single":
        request.pop("portfolio_num_j")
        request.pop("portfolio_num_i")
    if engine == "target_weight":
        request.update(target_exposure=0.3, max_positions=1, rebalance_frequency="daily")
        source_path.write_bytes((ROOT / "strategy_library/generated/target_weight_reference.py").read_bytes())
    if engine == "fixed_rebalance":
        request.update(target_weights={"300001.SZ": 1.0}, rebalance_frequency="month_start")
        source_path.write_text(fixed_candidate(request)["source"], encoding="utf-8")
    if mode == "single":
        request.update(min_return=None, single_stock_code="300001.SZ")
        source_path.write_text(
            single_template()
            .replace("out = df.copy()", 'out = df.sort_values("trade_date", kind="mergesort").copy()')
            .replace("pd.Series(False, index=out.index, dtype=bool)", 'out["close"].gt(out["close"].shift(1))', 1)
            .replace("pd.Series(False, index=out.index, dtype=bool)", 'out["close"].lt(out["close"].shift(1))', 1),
            encoding="utf-8",
        )
    settings = WebWorkerSettings(memory_bytes=512 * 1024**2, timeout_sec=90)
    try:
        with offline_smoke_environment(sample):
            summary = service._backtest(source_path, output, request, lease, settings)
        assert summary["ok"] is True, summary
        assert (output / "summary.json").is_file()
        assert summary["request"]["start_time"] == "20250102"
        assert summary["request"]["end_time"] == "20250331"
        assert valid_backtest(summary, request)
        assert qualified(summary, request) is (mode != "single")
        overrides = json.loads((output / "overrides.json").read_text(encoding="utf-8"))
        assert overrides["portfolio.engine"] == (engine or "legacy")
        assert overrides["run.run_mode"] == mode
        assert overrides["transaction_cost.enable"] in {"1", True}
        source, description = validate_candidate(
            {**candidate, "source": source_path.read_text(encoding="utf-8")}, request
        )
        (output / "candidate.py").write_text(source, encoding="utf-8", newline="\n")
        (output / "strategy_description.json").write_text(json.dumps(description), encoding="utf-8")
        monkeypatch.setattr(service, "_paths", lambda task_id: (source_path, output))
        lease.update_metadata(request=request)
        service._finish(lease, "qualified", source_hash=description["source"]["sha256"])
        if mode != "curve":
            with pytest.raises(service.CodexRequestError, match="目录"):
                service.install_run(TASK)
            return
        import web.strategy_admin_service as admin

        library = temporary / "installed"
        monkeypatch.setattr(admin, "LIBRARY_ROOT", library)
        monkeypatch.setattr(admin, "_UPLOAD_TEMP_ROOT", temporary / "uploads")
        monkeypatch.setattr(admin, "log_event", lambda *args, **kwargs: None)
        installed = service.install_run(TASK)
        package = library / installed["name"]
        assert (package / "strategy.py").read_bytes() == (output / "candidate.py").read_bytes()
        assert (
            json.loads((package / "strategy_description.json").read_text(encoding="utf-8"))["source"]
            == description["source"]
        )
        config = (package / "config.ini").read_text(encoding="utf-8")
        assert "start_time = 20250102" in config and "end_time = 20250331" in config
        assert f"engine = {engine}" in config and "enable = 1" in config
        assert "run_mode = curve" in config
        assert service.get_run(TASK)["installed_strategy"] == installed["name"]
    finally:
        source_path.unlink(missing_ok=True)
