from __future__ import annotations

import hashlib
import json
import math
import threading
import time
from collections.abc import Mapping
from dataclasses import fields, is_dataclass, replace
from functools import wraps
from pathlib import Path

import numpy as np
import pandas as pd
import psutil
import pytest

from backtest.artifacts import ArtifactPolicy
from strategies.isolation.adapter import isolated_descriptor
from strategies.isolation.client import DockerStrategySession

pytestmark = pytest.mark.external_evidence


@pytest.fixture
def image(pytestconfig):
    value = pytestconfig.getoption("--strategy-sandbox-image")
    if not value:
        pytest.skip("requires a built immutable strategy sandbox image")
    return value


@pytest.mark.parametrize("fault", ["future_graph", "future_signal", "overwrite", "signal_dtype", "nonfinite_rank"])
def test_invalid_financial_behavior_never_qualifies_an_isolated_draft(image, tmp_path, fault):
    from app.offline_smoke_service import materialize_offline_smoke_data, offline_smoke_environment
    from tools.agent_strategy_backtest import run_agent_strategy_backtest
    from web.domains.codex.requests.contract import execution_overrides, normalize_request, qualified

    root = Path(__file__).resolve().parents[1]
    source = (root / "strategy_library/builtin/offline_smoke.py").read_text(encoding="utf-8")
    if fault == "future_graph":
        source += """
from strategies.api import SharedFeatureGraph, SharedBaseRef, SharedArrayBatchKernel
base = SharedBaseRef("close")
def hidden_future(values, row_space):
    return {"score": np.full(row_space.n_rows, values["close"][-1], dtype="float64")}
kernel = SharedArrayBatchKernel("hidden", (base,), ("score",), hidden_future)
graph = SharedFeatureGraph()
graph.add("extension:hidden", (base,), output_name="score", custom_kernel=kernel)
Strategy.FEATURE_GRAPH = graph.freeze()
"""
    elif fault == "future_signal":
        source = source.replace(
            "return SignalBatch(buy_raw=buy,",
            "sell[:] = False\n        sell[-1] = True\n        return SignalBatch(buy_raw=buy,",
        )
    elif fault == "overwrite":
        source = source.replace(
            'columns={"score": np.ones(panel.row_count, dtype=np.float64)}',
            'columns={"score": np.ones(panel.row_count), "close": np.zeros(panel.row_count)}',
        )
    elif fault == "signal_dtype":
        source = source.replace("SignalBatch(buy_raw=buy,", "SignalBatch(buy_raw=buy.astype(np.int64),")
    else:
        source = source.replace(
            "np.ones(panel.row_count, dtype=np.float64)", "np.full(panel.row_count, np.inf, dtype=np.float64)"
        )
    candidate = tmp_path / "candidate.py"
    candidate.write_text(source, encoding="utf-8", newline="\n")
    sample = tmp_path / "sample"
    materialize_offline_smoke_data(sample)
    request = normalize_request(
        {
            "requirement": "Invalid engineering fixture",
            "start_date": "20250102",
            "end_date": "20250331",
            "min_return": 0,
            "portfolio_num_j": 1,
            "portfolio_num_i": 1,
        }
    )
    with DockerStrategySession(image=image) as session, offline_smoke_environment(sample):
        descriptor = isolated_descriptor(
            source=source,
            session=session,
            owner="strategy_library.generated.invalid_financial_fixture",
            source_path=candidate,
        )
        result = run_agent_strategy_backtest(
            module_or_path=descriptor.module_path,
            start_time=request["start_date"],
            end_time=request["end_date"],
            output_dir=tmp_path / "result",
            min_return=0,
            prepared_strategy_descriptor=descriptor,
            extra_overrides=execution_overrides(request),
        )
    assert result["ok"] is False, result
    expected_check = (
        "panel_signal_prefix_causality"
        if fault in {"future_graph", "future_signal"}
        else "panel_features_contract"
        if fault == "overwrite"
        else "panel_signals_contract"
    )
    assert expected_check in result["reason"], result
    assert qualified(result, request) is False


def _financial_exact(actual, expected, *, path="payload", digests=None):
    if isinstance(expected, pd.DataFrame):
        pd.testing.assert_frame_equal(actual, expected, check_exact=True, obj=path)
        digest = hashlib.sha256()
        digest.update(repr(tuple((str(name), str(dtype)) for name, dtype in expected.dtypes.items())).encode())
        digest.update(pd.util.hash_pandas_object(expected, index=True).values.tobytes())
        digests[path] = {"rows": len(expected), "columns": list(expected.columns), "sha256": digest.hexdigest()}
    elif isinstance(expected, np.ndarray):
        assert actual.dtype == expected.dtype and actual.shape == expected.shape, path
        assert actual.tobytes() == expected.tobytes(), path
    elif is_dataclass(expected):
        assert type(actual) is type(expected), path
        for item in fields(expected):
            if item.name == "diagnostics":
                continue
            _financial_exact(
                getattr(actual, item.name), getattr(expected, item.name), path=path + "." + item.name, digests=digests
            )
    elif isinstance(expected, Mapping):
        assert set(actual) == set(expected), path
        for key in sorted(expected, key=str):
            _financial_exact(actual[key], expected[key], path=path + "." + str(key), digests=digests)
    elif isinstance(expected, (list, tuple)):
        assert type(actual) is type(expected) and len(actual) == len(expected), path
        for index, value in enumerate(expected):
            _financial_exact(actual[index], value, path=path + "." + str(index), digests=digests)
    elif isinstance(expected, float) and math.isnan(expected):
        assert isinstance(actual, float) and math.isnan(actual), path
    else:
        assert actual == expected, path


@pytest.mark.parametrize("engine", ["legacy", "slot", "slot_broker", "broker"])
@pytest.mark.parametrize("mode", ["curve", "assess"])
@pytest.mark.parametrize("graph_kind", ["hook", "standard", "custom"])
def test_real_canonical_backtest_accepts_only_a_host_owned_isolated_descriptor(
    image, tmp_path, monkeypatch, pytestconfig, engine, mode, graph_kind
):
    import app.agent_backtest_service as runner
    from app.agent_backtest_service import run_agent_strategy_backtest
    from app.offline_smoke_service import materialize_offline_smoke_data, offline_smoke_environment

    captures = []
    get_config, real_session = runner._load_runtime_deps()

    @wraps(real_session)
    def captured_session(request, *args, **kwargs):
        # The existing full publication policy exposes the actual financial
        # objects. No expected frame or trading result is mocked.
        request = replace(request, runtime=replace(request.runtime, output_policy=ArtifactPolicy.FULL))
        outcome = real_session(request, *args, **kwargs)
        captures.append(outcome)
        return outcome

    monkeypatch.setattr(runner, "_load_runtime_deps", lambda: (get_config, captured_session))
    parent = psutil.Process()
    host_peak = [0]
    stop = threading.Event()

    def observe_host():
        while not stop.wait(0.05):
            total = 0
            for process in [parent, *parent.children(recursive=True)]:
                try:
                    total += process.memory_info().rss
                except psutil.Error:
                    pass
            host_peak[0] = max(host_peak[0], total)

    threading.Thread(target=observe_host, daemon=True).start()

    root = Path(__file__).resolve().parents[1]
    sample = tmp_path / "sample"
    materialize_offline_smoke_data(sample)
    source_path = tmp_path / "candidate.py"
    source = (root / "strategy_library/builtin/offline_smoke.py").read_text(encoding="utf-8")
    if graph_kind != "hook":
        source += """
from strategies.api import SharedFeatureGraph, SharedBaseRef, SharedArrayBatchKernel, ParamRef
Strategy.STRATEGY_META = dict(STRATEGY_META, strategy_parameter_specs={"score_value": {"type": "float", "default": 1.0}})
graph = SharedFeatureGraph()
base = SharedBaseRef("close")
"""
        if graph_kind == "standard":
            source += """
zero = graph.add("multiply_scalar", (base,), output_name="zero", params={"scalar": 0.0}, export=False)
graph.add("add_scalar", (zero,), output_name="score", params={"scalar": ParamRef("score_value")})
"""
        else:
            source += """
def compute_custom(values, row_space):
    return {"score": np.ones(row_space.n_rows, dtype="float64")}
kernel = SharedArrayBatchKernel("score", (base,), ("score",), compute_custom)
graph.add("extension:fixture", (base,), output_name="score", custom_kernel=kernel, pure=True)
"""
        source += "Strategy.FEATURE_GRAPH = graph.freeze()\n"
    source_path.write_text(source, encoding="utf-8", newline="\n")
    started = time.monotonic()
    overrides = {"portfolio.engine": engine, "run.run_mode": mode}
    with offline_smoke_environment(sample):
        expected = run_agent_strategy_backtest(
            module_or_path="strategy_library.builtin.offline_smoke",
            start_time="20250102",
            end_time="20250331",
            output_dir=tmp_path / "trusted",
            allow_outside_generated=True,
            min_return=0,
            extra_overrides=overrides,
        )
        with DockerStrategySession(image=image) as session:
            descriptor = isolated_descriptor(
                source=source,
                session=session,
                owner="strategy_library.generated.isolated_fixture",
                source_path=source_path,
            )
            if graph_kind == "standard":
                assert all(node.custom_kernel is None and node.pure for node in descriptor.plan.feature_plan.nodes)
                assert descriptor.plan.parameter_dependencies
            elif graph_kind == "custom":
                assert all(
                    node.custom_kernel is not None and not node.pure for node in descriptor.plan.feature_plan.nodes
                )
            actual = run_agent_strategy_backtest(
                module_or_path=descriptor.module_path,
                start_time="20250102",
                end_time="20250331",
                output_dir=tmp_path / "isolated",
                min_return=0,
                prepared_strategy_descriptor=descriptor,
                extra_overrides=overrides,
            )
            resources = session.resource_snapshot()
            transport = dict(session.transport_metrics)
    stop.set()
    assert expected["ok"] is True, expected
    assert actual["ok"] is True, actual
    # Runtime duration is explicitly a non-financial measurement.
    assert {key: value for key, value in actual["metrics"].items() if key != "duration_sec"} == {
        key: value for key, value in expected["metrics"].items() if key != "duration_sec"
    }
    assert actual["execution_contract"] == expected["execution_contract"]
    assert actual["objective"] == expected["objective"]
    assert len(captures) == 2
    assert captures[0].result.payload.execution is not None
    digests = {}
    _financial_exact(captures[1].result.payload, captures[0].result.payload, digests=digests)
    evidence_root = pytestconfig.getoption("--strategy-isolation-evidence-dir")
    if evidence_root:
        destination = Path(evidence_root)
        destination.mkdir(parents=True, exist_ok=True)
        report = {
            "ok": True,
            "graph_kind": graph_kind,
            "engine": engine,
            "mode": mode,
            "image": image,
            "source_sha256": hashlib.sha256(source_path.read_bytes()).hexdigest(),
            "input_sha256": hashlib.sha256((sample / "panel.parquet").read_bytes()).hexdigest(),
            "financial_frames": digests,
            "metrics": actual["metrics"],
            "excluded_non_financial_fields": ["metrics.duration_sec", "payload.execution.diagnostics"],
            "resources": {
                **resources,
                "host_process_tree_sampled_peak_bytes": host_peak[0],
                "combined_peak_upper_bound_bytes": host_peak[0] + resources["memory_peak_bytes"],
                "host_sampling_interval_sec": 0.05,
                "measurement_scope": "host engine, IPC/decoder, Docker CLI descendants, container cgroup",
                "is_exact_total_peak": False,
            },
            "transport": transport,
            "comparison_duration_sec": time.monotonic() - started,
        }
        (destination / f"{engine}_{mode}_{graph_kind}.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=True), encoding="utf-8"
        )
