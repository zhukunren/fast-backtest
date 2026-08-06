from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from tools import benchmark_v1_panel_native as benchmark


pytestmark = pytest.mark.unit


def _nan_with_payload(bits: int) -> float:
    return np.asarray([bits], dtype=np.uint64).view(np.float64)[0]


def test_digest_normalizes_nan_payload_and_preserves_finite_bits(tmp_path: Path) -> None:
    left = pd.DataFrame(
        {
            "value": np.asarray([1.0, _nan_with_payload(0x7FF8000000000001)]),
            "flag": np.asarray([True, False]),
        }
    )
    right = pd.DataFrame(
        {
            "value": np.asarray([1.0, _nan_with_payload(0x7FF80000000000FF)]),
            "flag": np.asarray([True, False]),
        }
    )

    baseline = benchmark.write_financial_snapshot({"equity": left}, tmp_path / "baseline")
    candidate = benchmark.write_financial_snapshot({"equity": right}, tmp_path / "candidate")

    assert baseline["digest"] == candidate["digest"]
    comparison = benchmark.compare_financial_snapshots(
        tmp_path / "baseline" / "manifest.json",
        tmp_path / "candidate" / "manifest.json",
    )
    assert comparison["equal"] is True
    assert comparison["first_difference"] is None


def test_digest_reports_first_stage_column_and_row_difference(tmp_path: Path) -> None:
    left = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
            "stock_code": ["AAA.SZ", "BBB.SZ"],
            "net_value": [1.0, 1.25],
        }
    )
    right = left.copy()
    right.loc[1, "net_value"] = np.nextafter(np.float64(1.25), np.float64(2.0))
    benchmark.write_financial_snapshot({"equity": left}, tmp_path / "baseline")
    benchmark.write_financial_snapshot({"equity": right}, tmp_path / "candidate")

    comparison = benchmark.compare_financial_snapshots(
        tmp_path / "baseline" / "manifest.json",
        tmp_path / "candidate" / "manifest.json",
    )

    assert comparison["equal"] is False
    assert comparison["first_difference"] == {
        "stage": "equity",
        "column": "net_value",
        "column_index": 2,
        "row": 1,
        "kind": "value",
        "baseline": 1.25,
        "candidate": np.nextafter(np.float64(1.25), np.float64(2.0)),
    }


def test_digest_header_captures_column_order_and_logical_dtype(tmp_path: Path) -> None:
    left = pd.DataFrame({"qty": np.asarray([1, 2], dtype=np.int32), "score": [1.0, 2.0]})
    right = left.loc[:, ["score", "qty"]].copy()
    benchmark.write_financial_snapshot({"fills": left}, tmp_path / "baseline")
    benchmark.write_financial_snapshot({"fills": right}, tmp_path / "candidate")

    comparison = benchmark.compare_financial_snapshots(
        tmp_path / "baseline" / "manifest.json",
        tmp_path / "candidate" / "manifest.json",
    )

    assert comparison["equal"] is False
    assert comparison["first_difference"]["kind"] == "stage_header"
    assert comparison["first_difference"]["stage"] == "fills"


def test_fixed_input_spec_and_panel_hash_verify() -> None:
    report = benchmark.verify_inputs(benchmark.DEFAULT_SPEC)

    assert report["ok"] is True
    assert report["errors"] == []
    assert report["checked_inputs"]["panel"]["sha256"] == (
        "204857163855950700f53b8e84a4dbdd4edad7ad052ff6f21e0ce0bdbca9b83e"
    )


def test_ratio_bootstrap_is_deterministic() -> None:
    first = benchmark._ratio_stats([0.5, 0.75, 1.0])
    second = benchmark._ratio_stats([0.5, 0.75, 1.0])

    assert first == second
    assert first["count"] == 3
    assert 0.5 <= first["geometric_mean"] <= 1.0
    assert first["upper_95"] <= 1.0


def test_fixed_worker_env_forces_headless_plotly(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PLOTLY_RENDERER", "browser")
    monkeypatch.setenv("PLOTLY_SHOW", "1")

    env = benchmark._fixed_worker_env()

    assert env["PLOTLY_RENDERER"] == "json"
    assert env["PLOTLY_SHOW"] == "0"
    assert env["PYTHONHASHSEED"] == str(benchmark.BOOTSTRAP_SEED)


def test_formal_paired_ab_rejects_dirty_identity(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    identities = iter(
        [
            {"repo_root": str(tmp_path / "baseline"), "dirty": False},
            {"repo_root": str(tmp_path / "candidate"), "dirty": True},
        ]
    )
    monkeypatch.setattr(benchmark, "code_identity", lambda _root: next(identities))

    with pytest.raises(benchmark.BenchmarkError, match="requires two clean worktrees"):
        benchmark._paired_report(
            spec_path=benchmark.DEFAULT_SPEC,
            baseline_root=tmp_path / "baseline",
            candidate_root=tmp_path / "candidate",
            panel_path=tmp_path / "panel.parquet",
            cases=[],
            warmups=3,
            pair_count=15,
            output_dir=tmp_path / "output",
        )
