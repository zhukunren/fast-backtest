from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import tools.perf_smoke as perf_smoke


pytestmark = pytest.mark.unit


def test_resolve_comparison_elapsed_prefers_profile_payload() -> None:
    elapsed, source = perf_smoke._resolve_comparison_elapsed(
        {
            "elapsed_sec": 0.8,
            "profile": {"elapsed_sec": 0.11},
        }
    )

    assert elapsed == 0.11
    assert source == "profile.elapsed_sec"


def test_perf_smoke_main_compares_against_profile_elapsed_when_available(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(perf_smoke, "ROOT", tmp_path)
    baseline_path = tmp_path / "baseline.json"
    baseline_path.write_text(
        json.dumps(
            {
                "elapsed_sec": 0.54,
                "profile": {"elapsed_sec": 0.108},
            }
        ),
        encoding="utf-8",
    )

    def _fake_run(cmd: list[str], *, env: dict | None = None) -> tuple[int, float]:
        _ = env
        profile_path = Path(cmd[-1])
        profile_path.parent.mkdir(parents=True, exist_ok=True)
        profile_path.write_text(json.dumps({"elapsed_sec": 0.114, "case": "offline_smoke"}), encoding="utf-8")
        return 0, 0.82

    monkeypatch.setattr(perf_smoke, "_run", _fake_run)

    rc = perf_smoke.main(["--baseline", str(baseline_path)])

    assert rc == 0
    out_files = sorted((tmp_path / "output" / "tools" / "perf_smoke").glob("perf_smoke_*.json"))
    assert out_files
    payload = json.loads(out_files[-1].read_text(encoding="utf-8"))
    assert payload["elapsed_sec"] == 0.82
    assert payload["comparison_elapsed_sec"] == 0.114
    assert payload["comparison_source"] == "profile.elapsed_sec"
