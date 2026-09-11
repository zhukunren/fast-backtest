from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from backtest.context import create_backtest_context
from backtest.engine_batch import run_backtest_all_stocks
from core.caching.plan_cache import (
    ExecutionCache,
)
from core.caching.plan_cache_keys import (
    CachedSignalBatch,
    FeatureCacheKey,
    NodeCacheKey,
    PanelSnapshotKey,
    SignalCacheKey,
    _freeze_columns,
    _freeze_identity,
    _freeze_node_value,
    _node_value_bytes,
    _require_identity_mapping,
)
from config import apply_config_overrides, get_config
from core.execution_policy import get_execution_policy
from strategies.api import load_strategy_descriptor
from strategies.base import BaseStrategy
from core.panel_contracts import FeatureBatch, SignalBatch
from tools.rewrite_acceptance import compare_reports, financial_digest_from_result


pytestmark = pytest.mark.unit


class _StageCacheStrategy(BaseStrategy):
    def compute_features(self, panel):
        return FeatureBatch(columns={"feature": panel.column("close") * 2.0})

    def compute_signals(self, panel):
        feature = panel.column("feature")
        return SignalBatch(
            buy_raw=feature > 0, sell_raw=feature < 0,
            columns={"score": feature + 1.0},
        )


def test_batch_reuses_node_cache_only_for_the_same_panel_identity(monkeypatch) -> None:
    dates = pd.bdate_range("2024-01-02", periods=6)
    codes = ("000001.SZ", "000002.SZ")
    frame = pd.DataFrame(
        [
            {
                "stock_code": code,
                "trade_date": date,
                "open": 10.0,
                "high": 10.2,
                "low": 9.8,
                "close": 10.0,
                "volume": 1_000.0,
            }
            for code in codes
            for date in dates
        ]
    )
    read_calls: list[tuple[str, ...]] = []

    def fake_read_price_panel(stock_codes, **_kwargs):
        read_calls.append(tuple(stock_codes))
        return frame.copy(deep=True)

    monkeypatch.setattr("data.market_panel.read_price_panel", fake_read_price_panel)
    monkeypatch.setattr(
        "core.panel_identity.panel_data_identity",
        lambda _cfg, verify_content: {
            "manifest_consistent": True,
            "dataset_id": "dataset-cache-test",
            "content_sha256": "content-cache-test",
            "manifest_sha256": "manifest-cache-test",
            "semantic_fingerprint": "semantic-cache-test",
            "source_config_hash": "source-cache-test",
            "pit_snapshot": {},
            "immutable_snapshot": True,
        },
    )

    cfg = apply_config_overrides(
        get_config(reload=True),
        {
            "mysql.daily_fields": (),
            "backtest.offset_days": 0,
            "run.quiet": True,
        },
    )
    descriptor = load_strategy_descriptor("strategy_library.builtin.offline_smoke")
    cache = ExecutionCache()
    ctx = create_backtest_context(
        cfg=cfg,
        spec=descriptor.spec,
        execution_policy=get_execution_policy(cfg),
        strategy=descriptor.strategy,
        strategy_descriptor=descriptor,
        stock_code_list=codes,
        execution_cache=cache,
    )

    first = run_backtest_all_stocks(
        dates[0].strftime("%Y%m%d"),
        dates[-1].strftime("%Y%m%d"),
        ctx=ctx,
    )
    second = run_backtest_all_stocks(
        dates[0].strftime("%Y%m%d"),
        dates[-1].strftime("%Y%m%d"),
        ctx=ctx,
    )

    assert len(read_calls) == 2
    stats = cache.stats()
    assert stats["node_computations"] == 1
    assert stats["node_hits"] == 1
    assert stats["feature_hits"] == 0
    assert stats["signal_hits"] == 0
    assert first.column_store.names == second.column_store.names
    assert np.array_equal(first.buy_raw, second.buy_raw)
    assert np.array_equal(first.sell_raw, second.sell_raw)
    for name in first.column_store.names:
        assert np.array_equal(
            first.column_store.columns[name],
            second.column_store.columns[name],
            equal_nan=True,
        )


def _acceptance_report(*, digest: str = "digest-a", wall: list[float] | None = None) -> dict:
    return {
        "schema_version": 1,
        "identity": {"panel": "panel-a", "config": "config-a"},
        "workload": {"window": "20240101-20240131", "engine": "legacy"},
        "owners": {
            "strategy_library.example": {
                "financial_digest": digest,
                "digest_stable": True,
                "performance": {
                    "backtest_wall_sec_samples": [1.0, 1.0, 1.0],
                    "wall_sec_samples": [1.0, 1.0, 1.0] if wall is None else wall,
                    "peak_rss_bytes_samples": [100.0, 100.0, 100.0],
                    "peak_working_set_bytes_samples": [100.0, 100.0, 100.0],
                    "peak_uss_bytes_samples": [100.0, 100.0, 100.0],
                },
            }
        },
    }


def test_rewrite_acceptance_requires_exact_financial_digest_and_paired_performance() -> None:
    passed = compare_reports(
        _acceptance_report(),
        _acceptance_report(),
        paired_runs=3,
        require_all_owners=True,
    )
    assert passed["status"] == "PASS"
    assert passed["financial_exact"] is True

    drifted = compare_reports(
        _acceptance_report(),
        _acceptance_report(digest="digest-b"),
        paired_runs=3,
        require_all_owners=True,
    )
    assert drifted["status"] == "FAIL"
    assert drifted["findings"][0]["code"] == "financial_digest_mismatch"

    incomplete = compare_reports(
        _acceptance_report(),
        _acceptance_report(wall=[1.0]),
        paired_runs=3,
        require_all_owners=True,
    )
    assert incomplete["status"] == "INCONCLUSIVE"

    unstable = _acceptance_report()
    unstable["owners"]["strategy_library.example"]["digest_stable"] = False
    unstable["owners"]["strategy_library.example"]["financial_digest_samples"] = [
        "digest-a",
        "digest-b",
        "digest-a",
    ]
    unstable_result = compare_reports(
        unstable,
        _acceptance_report(),
        paired_runs=3,
        require_all_owners=True,
    )
    assert unstable_result["status"] == "FAIL"
    assert unstable_result["findings"][0]["code"] == "financial_digest_unstable"


def test_financial_digest_projection_preserves_first_difference_context() -> None:

    baseline_result = SimpleNamespace(
        request=SimpleNamespace(mode="curve"),
        payload=SimpleNamespace(
            engine_id="legacy",
            equity_curve=pd.DataFrame(
                {"trade_date": ["2024-01-02"], "sum_net_value": [1.0]}
            ),
            metrics=SimpleNamespace(final_net_value=1.0),
        ),
    )
    candidate_result = SimpleNamespace(
        request=SimpleNamespace(mode="curve"),
        payload=SimpleNamespace(
            engine_id="legacy",
            equity_curve=pd.DataFrame(
                {"trade_date": ["2024-01-02"], "sum_net_value": [1.1]}
            ),
            metrics=SimpleNamespace(final_net_value=1.1),
        ),
    )
    baseline_digest, baseline_payload = financial_digest_from_result(baseline_result)
    candidate_digest, candidate_payload = financial_digest_from_result(candidate_result)
    baseline = _acceptance_report(digest=baseline_digest)
    candidate = _acceptance_report(digest=candidate_digest)
    baseline["owners"]["strategy_library.example"]["financial_payload"] = baseline_payload
    candidate["owners"]["strategy_library.example"]["financial_payload"] = candidate_payload

    compared = compare_reports(
        baseline,
        candidate,
        paired_runs=3,
        require_all_owners=True,
    )

    finding = compared["findings"][0]
    assert compared["status"] == "FAIL"
    assert finding["code"] == "financial_digest_mismatch"
    assert finding["difference"]["path"][-1] == "sum_net_value"
    assert finding["difference"]["baseline"] == 1.0
    assert finding["difference"]["candidate"] == 1.1


def test_capture_offline_report_emits_reproducible_identity_and_samples(monkeypatch, tmp_path) -> None:
    import tools.rewrite_acceptance as acceptance
    import tools.rewrite_acceptance_capture as capture

    monkeypatch.setattr(
        capture,
        "_capture_offline_sample",
        lambda: {
            "financial_digest": "digest-a",
            "financial_payload": {"equity": [1.0]},
            "backtest_wall_sec": 0.1,
            "wall_sec": 0.2,
            "peak_rss_bytes": 100,
        },
    )
    output = tmp_path / "acceptance.json"

    report = acceptance.capture_offline_report(output, paired_runs=3, warmup_runs=1)

    assert output.is_file()
    owner = report["owners"]["strategy_library.builtin.offline_smoke"]
    assert owner["digest_stable"] is True
    assert owner["financial_digest_samples"] == ["digest-a"] * 3
    assert report["measurement_protocol"]["rss"] == "peak_process_tree_rss"


def test_rewrite_acceptance_rejects_candidate_only_performance_owner() -> None:
    baseline = _acceptance_report()
    candidate = _acceptance_report()
    candidate["owners"]["candidate-only"] = candidate["owners"]["strategy_library.example"]

    compared = compare_reports(
        baseline,
        candidate,
        paired_runs=3,
        require_all_owners=False,
    )

    assert compared["status"] == "FAIL"
    assert any(item["code"] == "owner_set_mismatch" for item in compared["findings"])


def test_plan_cache_key_contracts_freeze_identity_and_arrays() -> None:
    snapshot = PanelSnapshotKey(
        dataset_id="dataset",
        manifest_sha256="manifest",
        source_config_hash="config",
        pit_identity="pit",
        sidecar_hash="sidecar",
        schema_hash="schema",
        universe_hash="universe",
        start_date="20240101",
        end_date="20240131",
    )
    assert snapshot.to_dict()["schema_version"] == 1
    feature = FeatureCacheKey(snapshot, "plan", "params")
    signal = SignalCacheKey(snapshot, "feature", "plan", "params")
    assert feature.digest != signal.digest
    assert snapshot.digest == snapshot.digest
    with pytest.raises(ValueError, match="required"):
        PanelSnapshotKey(
            dataset_id="",
            manifest_sha256="manifest",
            source_config_hash="config",
            pit_identity="",
            sidecar_hash="sidecar",
            schema_hash="schema",
            universe_hash="universe",
            start_date="20240101",
            end_date="20240131",
        )

    identity = {
        "dataset_id": "dataset",
        "content_sha256": "content",
        "manifest_sha256": "manifest",
        "semantic_fingerprint": "semantic",
        "source_config_hash": "config",
        "pit_identity": {},
        "sidecar_hash": "sidecar",
        "row_space_hash": "rows",
    }
    key = NodeCacheKey(
        snapshot_identity=identity,
        row_space_identity="rows",
        window={"start": "20240101", "end": "20240131"},
        operation_id="op",
        operation_version="1",
        parameter_digest="params",
        source_closure_sha256="source",
        upstream_key_digests=("upstream",),
        numeric_semantics={"dtype": "float64"},
        output_schema={"score": "float64"},
    )
    assert key.to_dict()["upstream_key_digests"] == ["upstream"]
    assert hash(key) == hash(key)
    with pytest.raises(ValueError, match="missing required"):
        NodeCacheKey(
            snapshot_identity={"dataset_id": "only"},
            row_space_identity="rows",
            window={"start": "x"},
            operation_id="op",
            operation_version="1",
            parameter_digest="params",
            source_closure_sha256="source",
            upstream_key_digests=(),
            numeric_semantics={"dtype": "float64"},
            output_schema={"score": "float64"},
        )
    with pytest.raises(TypeError, match="mapping"):
        _require_identity_mapping([], name="identity")

    frozen = _freeze_identity({"set": {2, 1}, "nan": float("nan")})
    assert list(frozen["set"]) == [1, 2]
    assert frozen["nan"] == "nan"
    result = _freeze_node_value(
        {"values": [1, 2], "array": np.asarray([1.0, 2.0])}
    )
    assert result["values"] == (1, 2)
    assert result["array"].flags.writeable is False
    assert _node_value_bytes(result) > 0
    with pytest.raises(TypeError, match="node result"):
        _freeze_node_value(object())
    with pytest.raises(ValueError, match="duplicate node"):
        _freeze_node_value({1: "a", "1": "b"})
    with pytest.raises(ValueError, match="length"):
        _freeze_columns({"score": [1]}, row_count=2)
    columns = _freeze_columns({"score": [1, 2]}, row_count=2)
    assert columns["score"].flags.writeable is False
    with pytest.raises(ValueError, match="blank"):
        _freeze_columns({" ": [1]}, row_count=1)
    assert isinstance(CachedSignalBatch((), (), columns, np.array([True, False]), np.array([False, True])), CachedSignalBatch)
