from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import tools.profile_backtest as profile_backtest


def test_profile_backtest_writes_structured_stage_timings_json(tmp_path, monkeypatch) -> None:
    fake_result = {
        "case": "offline_smoke",
        "elapsed_sec": 1.25,
        "duration_sec": 1.2,
        "signal_stock_count": 3,
        "final_net_value": 1.08,
        "stage_timings_sec": {"run_signal_pipeline": 0.4, "merge_net_value": 0.2},
    }
    monkeypatch.setattr(profile_backtest, "_run_case", lambda case: fake_result)

    out_path = tmp_path / "profile.json"
    rc = profile_backtest.main(["--case", "offline_smoke", "--json-out", str(out_path)])

    assert rc == 0
    payload = json.loads(out_path.read_text(encoding="utf-8"))
    assert payload["case"] == "offline_smoke"
    assert payload["stage_timings_sec"] == {"run_signal_pipeline": 0.4, "merge_net_value": 0.2}


def test_profile_offline_smoke_enables_stage_timing(monkeypatch) -> None:
    calls: list[bool] = []

    def _fake_run_offline_smoke_backtest(*, profile_timing: bool = False):
        calls.append(bool(profile_timing))
        return SimpleNamespace(
            result=SimpleNamespace(
                duration_sec=0.5,
                signal_stock_count=1,
                final_net_value=1.01,
                stage_timings_or_empty=lambda: {"run_signal_pipeline": 0.2},
            )
        )

    monkeypatch.setitem(sys.modules, "tests_support.offline_smoke_support", SimpleNamespace(
        run_offline_smoke_backtest=_fake_run_offline_smoke_backtest
    ))

    payload = profile_backtest._profile_offline_smoke()

    assert calls == [True]
    assert payload["stage_timings_sec"] == {"run_signal_pipeline": 0.2}
