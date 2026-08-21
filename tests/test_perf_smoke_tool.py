from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import tools.perf_smoke as perf_smoke


pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _isolate_shared_temp_root(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("JSHS_TMP_ROOT", str(tmp_path / "shared_tmp"))


def _temp_test_dir(tmp_path: Path) -> Path:
    path = tmp_path / "perf_smoke"
    path.mkdir(parents=True, exist_ok=False)
    return path


def test_resolve_comparison_elapsed_prefers_profile_payload() -> None:
    elapsed, source = perf_smoke._resolve_comparison_elapsed(
        {
            "elapsed_sec": 0.8,
            "profile": {"elapsed_sec": 0.11},
        }
    )

    assert elapsed == 0.11
    assert source == "profile.elapsed_sec"


def test_resolve_comparison_elapsed_prefers_backtest_elapsed_when_available() -> None:
    elapsed, source = perf_smoke._resolve_comparison_elapsed(
        {
            "elapsed_sec": 0.8,
            "profile": {
                "elapsed_sec": 0.22,
                "backtest_elapsed_sec": 0.09,
            },
        }
    )

    assert elapsed == 0.09
    assert source == "profile.backtest_elapsed_sec"


def test_resolve_comparison_peak_rss_prefers_explicit_comparison_value() -> None:
    value, source = perf_smoke._resolve_comparison_peak_rss(
        {
            "comparison_peak_rss_bytes": 2048,
            "peak_rss_bytes": 1024,
        }
    )

    assert value == 2048
    assert source == "comparison_peak_rss_bytes"


def test_perf_smoke_main_compares_against_profile_elapsed_when_available(monkeypatch, tmp_path: Path) -> None:
    tmp_path = _temp_test_dir(tmp_path)
    try:
        monkeypatch.setattr(perf_smoke, "ROOT", tmp_path)
        baseline_path = tmp_path / "baseline.json"
        baseline_path.write_text(
            json.dumps(
                {
                    "elapsed_sec": 0.54,
                    "profile": {"elapsed_sec": 0.108},
                    "comparison_peak_rss_bytes": 1024,
                }
            ),
            encoding="utf-8",
        )

        def _fake_run(cmd: list[str], *, env: dict | None = None) -> tuple[int, float, int]:
            _ = env
            profile_path = Path(cmd[-1])
            profile_path.parent.mkdir(parents=True, exist_ok=True)
            profile_path.write_text(json.dumps({"elapsed_sec": 0.114, "case": "offline_smoke"}), encoding="utf-8")
            return 0, 0.82, 1024

        monkeypatch.setattr(perf_smoke, "_run", _fake_run)

        rc = perf_smoke.main(["--baseline", str(baseline_path), "--repeat-runs", "1"])

        assert rc == 0
        out_files = sorted((tmp_path / "output" / "tools" / "perf_smoke").glob("perf_smoke_*.json"))
        assert out_files
        payload = json.loads(out_files[-1].read_text(encoding="utf-8"))
        assert payload["elapsed_sec"] == 0.82
        assert payload["comparison_elapsed_sec"] == 0.114
        assert payload["comparison_source"] == "profile.elapsed_sec"
        assert payload["comparison_peak_rss_bytes"] == 1024
    finally:
        shutil.rmtree(tmp_path, ignore_errors=True)


def test_perf_smoke_quick_is_diagnostic_and_does_not_read_or_update_baseline(
    monkeypatch,
    tmp_path: Path,
) -> None:
    tmp_path = _temp_test_dir(tmp_path)
    try:
        monkeypatch.setattr(perf_smoke, "ROOT", tmp_path)
        baseline_path = tmp_path / "missing-baseline.json"
        seen: list[list[str]] = []

        def _fake_run(cmd: list[str], *, env: dict | None = None) -> tuple[int, float, int]:
            _ = env
            seen.append(cmd)
            profile_path = Path(cmd[-1])
            profile_path.parent.mkdir(parents=True, exist_ok=True)
            profile_path.write_text(json.dumps({"elapsed_sec": 0.1}), encoding="utf-8")
            return 0, 0.2, 1024

        monkeypatch.setattr(perf_smoke, "_run", _fake_run)

        rc = perf_smoke.main(["--quick", "--baseline", str(baseline_path)])

        assert rc == 0
        assert len(seen) == 1
        assert not baseline_path.exists()
        out_files = sorted((tmp_path / "output" / "tools" / "perf_smoke").glob("perf_smoke_*.json"))
        payload = json.loads(out_files[-1].read_text(encoding="utf-8"))
        assert payload["quick"] is True
        assert payload["warmup_runs"] == 0
        assert payload["repeat_runs"] == 1
    finally:
        shutil.rmtree(tmp_path, ignore_errors=True)


def test_perf_smoke_main_honors_perf_tmp_root_override(monkeypatch, tmp_path: Path) -> None:
    tmp_path = _temp_test_dir(tmp_path)
    try:
        monkeypatch.setattr(perf_smoke, "ROOT", tmp_path)
        monkeypatch.setenv("PERF_SMOKE_TMP_ROOT", str(tmp_path / "perf_tmp_override"))
        monkeypatch.setenv("PERF_SMOKE_OUTPUT_ROOT", str(tmp_path / "perf_output_override"))

        seen: dict[str, Path] = {}

        def _fake_run(cmd: list[str], *, env: dict | None = None) -> tuple[int, float, int]:
            assert env is not None
            profile_path = Path(cmd[-1])
            seen["profile_path"] = profile_path
            seen["fixture_path"] = Path(env["OFFLINE_SMOKE_TMP_ROOT"])
            profile_path.parent.mkdir(parents=True, exist_ok=True)
            profile_path.write_text(json.dumps({"elapsed_sec": 0.101, "case": "offline_smoke"}), encoding="utf-8")
            return 0, 0.51, 1024

        monkeypatch.setattr(perf_smoke, "_run", _fake_run)

        rc = perf_smoke.main(
            ["--baseline", str(tmp_path / "baseline.json"), "--update-baseline"]
        )

        assert rc == 0
        assert seen["profile_path"].parent.parent == tmp_path / "perf_tmp_override"
        assert seen["fixture_path"].parent == seen["profile_path"].parent
        assert seen["fixture_path"].name == "offline_smoke"
        out_files = sorted((tmp_path / "perf_output_override").glob("perf_smoke_*.json"))
        assert out_files
    finally:
        shutil.rmtree(tmp_path, ignore_errors=True)


def test_perf_smoke_main_discards_warmup_run(monkeypatch, tmp_path: Path) -> None:
    tmp_path = _temp_test_dir(tmp_path)
    try:
        monkeypatch.setattr(perf_smoke, "ROOT", tmp_path)
        baseline_path = tmp_path / "baseline.json"
        baseline_path.write_text(
            json.dumps(
                {
                    "elapsed_sec": 0.54,
                    "profile": {"elapsed_sec": 0.108},
                    "comparison_peak_rss_bytes": 1024,
                }
            ),
            encoding="utf-8",
        )

        seen: list[int] = []

        def _fake_run(cmd: list[str], *, env: dict | None = None) -> tuple[int, float, int]:
            _ = env
            seen.append(1)
            profile_path = Path(cmd[-1])
            profile_path.parent.mkdir(parents=True, exist_ok=True)
            payload = {"elapsed_sec": 0.200 if len(seen) == 1 else 0.100, "case": "offline_smoke"}
            profile_path.write_text(json.dumps(payload), encoding="utf-8")
            return 0, 0.9 if len(seen) == 1 else 0.5, 2048 if len(seen) == 1 else 1024

        monkeypatch.setattr(perf_smoke, "_run", _fake_run)

        rc = perf_smoke.main(["--baseline", str(baseline_path), "--warmup-runs", "1", "--repeat-runs", "1"])

        assert rc == 0
        assert len(seen) == 2
        out_files = sorted((tmp_path / "output" / "tools" / "perf_smoke").glob("perf_smoke_*.json"))
        assert out_files
        payload = json.loads(out_files[-1].read_text(encoding="utf-8"))
        assert payload["elapsed_sec"] == 0.5
        assert payload["comparison_elapsed_sec"] == 0.1
        assert payload["warmup_runs"] == 1
    finally:
        shutil.rmtree(tmp_path, ignore_errors=True)


def test_perf_smoke_main_uses_median_sample_when_repeated(monkeypatch, tmp_path: Path) -> None:
    tmp_path = _temp_test_dir(tmp_path)
    try:
        monkeypatch.setattr(perf_smoke, "ROOT", tmp_path)
        baseline_path = tmp_path / "baseline.json"
        baseline_path.write_text(
            json.dumps(
                {
                    "comparison_elapsed_sec": 0.110,
                    "comparison_peak_rss_bytes": 1200,
                }
            ),
            encoding="utf-8",
        )

        profile_values = [0.300, 0.100, 0.120]
        outer_values = [1.0, 0.5, 0.6]
        peak_rss_values = [3000, 1000, 1200]
        seen: list[int] = []

        def _fake_run(cmd: list[str], *, env: dict | None = None) -> tuple[int, float, int]:
            _ = env
            index = len(seen)
            seen.append(index)
            profile_path = Path(cmd[-1])
            profile_path.parent.mkdir(parents=True, exist_ok=True)
            profile_path.write_text(
                json.dumps({"elapsed_sec": profile_values[index], "case": "offline_smoke"}),
                encoding="utf-8",
            )
            return 0, outer_values[index], peak_rss_values[index]

        monkeypatch.setattr(perf_smoke, "_run", _fake_run)

        rc = perf_smoke.main(["--baseline", str(baseline_path), "--warmup-runs", "0", "--repeat-runs", "3"])

        assert rc == 0
        out_files = sorted((tmp_path / "output" / "tools" / "perf_smoke").glob("perf_smoke_*.json"))
        payload = json.loads(out_files[-1].read_text(encoding="utf-8"))
        assert payload["repeat_runs"] == 3
        assert payload["elapsed_sec"] == 0.6
        assert payload["comparison_elapsed_sec"] == 0.12
        assert payload["comparison_source"] == "median_sample"
        assert payload["comparison_peak_rss_bytes"] == 1200
        assert payload["peak_rss_sample_max_bytes"] == 3000
    finally:
        shutil.rmtree(tmp_path, ignore_errors=True)


def test_perf_smoke_main_fails_closed_when_rss_baseline_is_missing(monkeypatch, tmp_path: Path) -> None:
    tmp_path = _temp_test_dir(tmp_path)
    try:
        monkeypatch.setattr(perf_smoke, "ROOT", tmp_path)
        baseline_path = tmp_path / "baseline.json"
        baseline_path.write_text(json.dumps({"comparison_elapsed_sec": 0.2}), encoding="utf-8")

        def _fake_run(cmd: list[str], *, env: dict | None = None) -> tuple[int, float, int]:
            _ = env
            profile_path = Path(cmd[-1])
            profile_path.parent.mkdir(parents=True, exist_ok=True)
            profile_path.write_text(json.dumps({"elapsed_sec": 0.1}), encoding="utf-8")
            return 0, 0.5, 1024

        monkeypatch.setattr(perf_smoke, "_run", _fake_run)

        rc = perf_smoke.main(
            ["--baseline", str(baseline_path), "--warmup-runs", "0", "--repeat-runs", "1"]
        )

        assert rc == 1
    finally:
        shutil.rmtree(tmp_path, ignore_errors=True)


def test_perf_smoke_main_rejects_process_tree_rss_regression(monkeypatch, tmp_path: Path) -> None:
    tmp_path = _temp_test_dir(tmp_path)
    try:
        monkeypatch.setattr(perf_smoke, "ROOT", tmp_path)
        baseline_path = tmp_path / "baseline.json"
        baseline_path.write_text(
            json.dumps(
                {
                    "comparison_elapsed_sec": 0.2,
                    "comparison_peak_rss_bytes": 1000,
                }
            ),
            encoding="utf-8",
        )

        def _fake_run(cmd: list[str], *, env: dict | None = None) -> tuple[int, float, int]:
            _ = env
            profile_path = Path(cmd[-1])
            profile_path.parent.mkdir(parents=True, exist_ok=True)
            profile_path.write_text(json.dumps({"elapsed_sec": 0.1}), encoding="utf-8")
            return 0, 0.5, 1100

        monkeypatch.setattr(perf_smoke, "_run", _fake_run)

        rc = perf_smoke.main(
            ["--baseline", str(baseline_path), "--warmup-runs", "0", "--repeat-runs", "1"]
        )

        assert rc == 1
    finally:
        shutil.rmtree(tmp_path, ignore_errors=True)
