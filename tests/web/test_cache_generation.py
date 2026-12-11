from __future__ import annotations

import json
import threading
import weakref
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest

from backtest.artifacts import ArtifactGenerationError, generation_pruning
from core.contracts.artifacts import ARTIFACT_SCHEMA_VERSION, artifact_schema_fields
from web.cache import generation as cache_generation
from web.cache import management as cache_management
from web.cache.contracts import meta_error, meta_status
from web.cache.generation import (
    WEB_CACHE_LAYOUT_VERSION,
    WEB_CACHE_RELEASE_ID,
    activate_web_cache_generation,
    list_web_cache_generations,
    publish_web_cache_generation,
    read_web_cache_state,
    resolve_current_web_cache,
    resolve_web_cache_generation,
    web_cache_current_pointer_path,
)
from web.cache.management import inspect_current_web_cache, plan_web_cache_prune, prune_web_cache_generations
from web.domains.library import catalog as library_catalog
from web.domains.library import results as library_results
from web.insights import metrics as library_metrics
from web.library import cache as library_cache
from web.library import cache_publication as library_cache_publication
from web.library import metadata as library_metadata
from web.library import runtime as library_runtime
from web.tools import rebuild_cache_generations as rebuild_tool
from web.tools.manage_cache_generations import activate_cache_generation, list_cache_generations

pytestmark = pytest.mark.unit


def _write_payloads(
    root: Path, *, status: str = "completed", net_value: float = 1.1, include_net_value: bool = True
) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    meta = {
        **artifact_schema_fields("run_metadata", ARTIFACT_SCHEMA_VERSION),
        "run_id": root.name,
        "strategy_module": "strategy.py",
        "extra": {"status": status},
    }
    (root / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    if include_net_value:
        payload = {
            **artifact_schema_fields("net_value", ARTIFACT_SCHEMA_VERSION),
            "dates": ["2024-01-02"],
            "net_value": [net_value],
        }
        (root / "net_value.json").write_text(json.dumps(payload), encoding="utf-8")
    return root


def _write_benchmark(root: Path, date: str) -> None:
    payload = {
        **artifact_schema_fields("benchmark_curves", ARTIFACT_SCHEMA_VERSION),
        "dates": [date],
        "benchmark_name": "Example",
        "benchmark_code": "399006.SZ",
        "benchmark_label": "Example 399006.SZ",
        "benchmark_source_code": "399006.SH",
        "benchmark_net_value": [1.0],
        "excess_net_value": [1.1],
    }
    (root / "benchmark.json").write_text(json.dumps(payload), encoding="utf-8")


def test_cold_catalog_reads_each_config_and_meta_once_and_shares_global_hash(tmp_path, monkeypatch):
    library_root = tmp_path / "library"
    global_config = tmp_path / "config" / "config.ini"
    global_config.parent.mkdir()
    global_config.write_text("[portfolio]\nengine = slot\n", encoding="utf-8")
    from web.library import cache_identity as library_cache_identity

    monkeypatch.setattr(library_catalog, "LIBRARY_ROOT", library_root)
    monkeypatch.setattr(library_cache, "LIBRARY_ROOT", library_root)
    monkeypatch.setattr(library_cache_identity, "_project_root", tmp_path)
    source = _write_payloads(tmp_path / "source")
    file_reads = {}
    curve_reads = {}
    for name in ("alpha", "beta"):
        strategy = library_root / name
        strategy.mkdir(parents=True)
        config = strategy / "config.ini"
        config.write_text("[strategy]\nmodule = strategy.py\n", encoding="utf-8")
        (strategy / "strategy.py").write_text("STRATEGY_META = {}\n", encoding="utf-8")
        snapshot = publish_web_cache_generation(strategy, name, source)
        file_reads[config] = 0
        file_reads[snapshot.artifact_path("meta.json")] = 0
        curve_reads[snapshot.artifact_path("net_value.json")] = 0

    read_text = Path.read_text
    signature = library_cache_identity._source_file_signature
    global_hashes = []
    global_engine_reads = []

    def observed_read(path, *args, **kwargs):
        if path in file_reads:
            file_reads[path] += 1
        if path in curve_reads:
            curve_reads[path] += 1
        return read_text(path, *args, **kwargs)

    def observed_signature(directory, path):
        if path == global_config:
            global_hashes.append(path)
        return signature(directory, path)

    def inherited_config():
        global_engine_reads.append(True)
        return SimpleNamespace(portfolio=SimpleNamespace(engine="slot"))

    monkeypatch.setattr(Path, "read_text", observed_read)
    monkeypatch.setattr(library_cache_identity, "_source_file_signature", observed_signature)
    monkeypatch.setattr(library_cache_identity, "get_config", inherited_config)
    library_catalog.invalidate_library_catalog_cache()
    try:
        items = library_catalog.get_library_catalog_summary()["items"]
        assert {item["name"] for item in items if item["cache_status"] == "valid"} == {"alpha", "beta"}
        assert set(file_reads.values()) == {1}
        assert set(curve_reads.values()) == {0}
        assert global_hashes == [global_config]
        assert global_engine_reads == [True]
    finally:
        library_catalog.invalidate_library_catalog_cache()


class _ObservedPayload(dict[str, object]):
    pass


def _observe_source_payloads(
    source: Path, monkeypatch: pytest.MonkeyPatch
) -> dict[str, weakref.ReferenceType[_ObservedPayload]]:
    references: dict[str, weakref.ReferenceType[_ObservedPayload]] = {}
    validate = cache_generation._validate_payload

    def _validate(path: Path, spec):
        payload = validate(path, spec)
        if path.parent == source:
            observed = _ObservedPayload(payload)
            references[path.name] = weakref.ref(observed)
            return observed
        return payload

    monkeypatch.setattr(cache_generation, "_validate_payload", _validate)
    return references


def test_web_runtime_delegates_strategy_loading_to_session_owner(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project_root = tmp_path / "project"
    library_root = project_root / "strategy_library" / "published"
    managed_name = "managed_product"
    unmanaged_name = "unmanaged_strategy"
    for name in (managed_name, unmanaged_name):
        strategy_dir = library_root / name
        strategy_dir.mkdir(parents=True)
        (strategy_dir / "strategy.py").write_text("VALUE = 1\n", encoding="utf-8")
        (strategy_dir / "config.ini").write_text(
            "[strategy]\nmodule = strategy.py\n[backtest]\nstart_time = 20240101\nend_time = 20240131\n",
            encoding="utf-8",
        )
    executions: list[dict[str, object]] = []

    def _execute(**kwargs):
        executions.append(dict(kwargs))
        return SimpleNamespace(status="failed", error="expected test stop", meta={}, run_result=None)

    monkeypatch.setattr(library_runtime, "LIBRARY_ROOT", library_root)
    monkeypatch.setattr(library_runtime, "get_config", lambda reload=True: object())
    monkeypatch.setattr(
        library_runtime,
        "_resolve_effective_backtest_window",
        lambda *args, **kwargs: {"start_time": "20240101", "end_time": "20240131"},
    )
    monkeypatch.setattr(library_runtime, "build_library_run_overrides", lambda *args, **kwargs: {})
    monkeypatch.setattr(library_runtime, "execute_web_backtest", _execute)
    monkeypatch.setattr(library_cache_publication, "_write_failure_cache", lambda *args, **kwargs: None)

    assert library_runtime._run_single(managed_name)["status"] == "failed"
    assert library_runtime._run_single(unmanaged_name)["status"] == "failed"
    assert executions
    assert all("strategy" not in execution for execution in executions)
    assert all("strategy_descriptor" not in execution for execution in executions)
    assert all("trade_func" not in execution for execution in executions)


def test_web_cache_generation_publishes_verified_current_snapshot(tmp_path: Path) -> None:
    strategy_dir = tmp_path / "strategy"
    source = _write_payloads(tmp_path / "source-a")

    snapshot = publish_web_cache_generation(strategy_dir, "run-a", source)

    assert web_cache_current_pointer_path(strategy_dir).is_file()
    assert snapshot.generation_id == "run-a"
    assert WEB_CACHE_LAYOUT_VERSION == 1
    assert snapshot.generation.release_id == WEB_CACHE_RELEASE_ID == "v1-schema-v2"
    assert snapshot.artifact_path("meta.json").is_file()
    assert resolve_current_web_cache(strategy_dir).generation_id == "run-a"
    assert [item["relative_path"] for item in snapshot.manifest["artifacts"]] == [
        "cache/meta.json",
        "cache/net_value.json",
    ]
    assert [
        (item["catalog_key"], item["owner"], item["schema_version"], item["required"])
        for item in snapshot.manifest["artifacts"]
    ] == [
        ("web_cache_meta", "web.strategy_library", 2, True),
        ("web_cache_net_value", "web.strategy_library", 2, False),
    ]


@pytest.mark.parametrize("legacy_pointer", [False, True])
def test_library_detail_reuses_one_generation_and_metadata_during_publication(tmp_path, monkeypatch, legacy_pointer):
    library_root = tmp_path / "library"
    strategy_dir = library_root / "demo"
    strategy_dir.mkdir(parents=True)
    (strategy_dir / "config.ini").write_text("[strategy]\nmodule = strategy.py\n", encoding="utf-8")
    (strategy_dir / "strategy.py").write_text("STRATEGY_META = {}\n", encoding="utf-8")
    monkeypatch.setattr(library_catalog, "LIBRARY_ROOT", library_root)
    monkeypatch.setattr(library_cache, "LIBRARY_ROOT", library_root)

    def source(run_id, net_value):
        path = _write_payloads(tmp_path / run_id, net_value=net_value)
        meta_path = path / "meta.json"
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        meta["result"] = {"cum_return": net_value - 1}
        meta_path.write_text(json.dumps(meta), encoding="utf-8")
        return path

    previous = publish_web_cache_generation(strategy_dir, "run-a", source("run-a", 1.1))
    if legacy_pointer:
        pointer_path = web_cache_current_pointer_path(strategy_dir)
        pointer = json.loads(pointer_path.read_text(encoding="utf-8"))
        pointer.pop("activation_id")
        pointer.pop("latest_attempt")
        pointer_path.write_text(json.dumps(pointer), encoding="utf-8")
    next_source = source("run-b", 1.2)
    previous_meta = previous.artifact_path("meta.json")
    meta_reads = 0
    read_text = Path.read_text
    read_attempt = cache_generation._read_latest_attempt_for_pointer

    def count_meta_reads(path, *args, **kwargs):
        nonlocal meta_reads
        if path == previous_meta:
            meta_reads += 1
        return read_text(path, *args, **kwargs)

    def publish_during_attempt_read(directory, pointer):
        publish_web_cache_generation(strategy_dir, "run-b", next_source)
        return read_attempt(directory, pointer)

    with monkeypatch.context() as during_request:
        during_request.setattr(Path, "read_text", count_meta_reads)
        during_request.setattr(cache_generation, "_read_latest_attempt_for_pointer", publish_during_attempt_read)
        detail = library_catalog.get_library_detail("demo")

    assert meta_reads == 1
    assert detail["run_id"] == "run-a"
    assert detail["cum_return"] == pytest.approx(0.1)
    assert detail["catalog_entry"]["cache_generation_id"] == "run-a"
    assert detail["catalog_entry"]["latest_attempt_generation_id"] == ("" if legacy_pointer else "run-a")
    assert detail["catalog_entry"]["cum_return"] == pytest.approx(0.1)
    assert library_catalog.get_library_detail("demo")["run_id"] == "run-b"


def test_web_cache_prune_serializes_with_activation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    strategy_dir = tmp_path / "strategy"
    source = _write_payloads(tmp_path / "source")
    historical = publish_web_cache_generation(strategy_dir, "historical", source)
    publish_web_cache_generation(strategy_dir, "current", source)
    deleting = threading.Event()
    release = threading.Event()
    attempting_activation = threading.Event()
    remove = generation_pruning.shutil.rmtree

    def remove_generation(path, *args, **kwargs):
        if path == historical.generation.generation_dir:
            deleting.set()
            assert release.wait(5), "prune was never released"
        return remove(path, *args, **kwargs)

    def activate():
        attempting_activation.set()
        return activate_web_cache_generation(strategy_dir, "historical")

    monkeypatch.setattr(generation_pruning.shutil, "rmtree", remove_generation)
    with ThreadPoolExecutor(max_workers=2) as executor:
        pruned = executor.submit(prune_web_cache_generations, strategy_dir, keep_last=0, apply=True)
        try:
            assert deleting.wait(5), "prune never reached deletion"
            activated = executor.submit(activate)
            assert attempting_activation.wait(5)
            with pytest.raises(TimeoutError):
                activated.result(timeout=0.1)
        finally:
            release.set()
        report = pruned.result(timeout=5)
        with pytest.raises(ArtifactGenerationError):
            activated.result(timeout=5)

    assert [entry["generation_id"] for entry in report["removed"]] == ["historical"]
    assert resolve_current_web_cache(strategy_dir, force_validate=True).generation_id == "current"


def test_web_cache_generation_rejects_benchmark_with_different_dates(tmp_path: Path) -> None:
    source = _write_payloads(tmp_path / "source")
    _write_benchmark(source, "2024-01-03")

    with pytest.raises(ArtifactGenerationError, match=r"benchmark\.json dates must match net_value\.json"):
        publish_web_cache_generation(tmp_path / "strategy", "run-a", source)


def test_archived_projection_keeps_its_recorded_values_and_ledger_semantics(tmp_path, monkeypatch) -> None:
    strategy_dir = tmp_path / "demo"
    strategy_dir.mkdir()
    (strategy_dir / "config.ini").write_text("[strategy]\nmodule = strategy.py\n", encoding="utf-8")
    (strategy_dir / "strategy.py").write_text("STRATEGY_META = {}\n", encoding="utf-8")
    monkeypatch.setattr(library_catalog, "LIBRARY_ROOT", tmp_path)
    monkeypatch.setattr(library_cache, "LIBRARY_ROOT", tmp_path)

    archived = _write_payloads(tmp_path / "archived", net_value=1.25)
    marker = {
        "kind": "historical_terminal_result_compatibility",
        "display_semantics": "historical_terminal_liquidation",
        "execution_semantics": "mark_to_market",
        "execution_ledger": "projection_only",
        "previous_generation_id": "first-run",
    }
    for filename in ("meta.json", "net_value.json"):
        path = archived / filename
        payload = json.loads(path.read_text(encoding="utf-8"))
        payload["cache_projection"] = marker
        if filename == "meta.json":
            payload["artifacts"] = {"internal_manifest": "fixture-private"}
            payload["config"] = {"paths": {"root": "fixture-private"}, "portfolio": {"initial_capital": 10000}}
        path.write_text(json.dumps(payload), encoding="utf-8")
    fills = [{"股票代码": "000001.SZ", "方向": "卖出", "股数": 100}]
    trades = {**artifact_schema_fields("trades", ARTIFACT_SCHEMA_VERSION), "execution_records": fills}
    (archived / "trades.json").write_text(json.dumps({**trades, "cache_projection": marker}), encoding="utf-8")
    publish_web_cache_generation(strategy_dir, "archived", archived)
    publish_web_cache_generation(strategy_dir, "current", _write_payloads(tmp_path / "current"))

    previous = resolve_web_cache_generation(strategy_dir, "archived")
    detail = library_catalog.get_library_detail("demo", snapshot=previous)
    assert detail["cache_projection"] == marker
    assert "artifacts" not in detail
    assert detail["config"] == {"portfolio": {"initial_capital": 10000}}
    curve = library_results.get_library_net_value("demo", snapshot=previous)
    assert (curve["net_value"], curve["cache_projection"]) == ([1.25], marker)
    records = library_results.get_library_trades("demo", snapshot=previous)
    assert (records["execution_records"], records["cache_projection"]) == (fills, marker)
    assert resolve_current_web_cache(strategy_dir).generation_id == "current"


@pytest.mark.parametrize("activate", [True, False])
def test_source_payloads_are_released_before_generation_staging(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, activate: bool
) -> None:
    strategy_dir = tmp_path / "strategy"
    source = _write_payloads(tmp_path / "source")
    bodies = {
        "trades.json": ("trades", {"records": []}),
        "daily_holdings.json": ("daily_holdings", {"dates": [], "holdings_by_date": {}, "summary_by_date": {}}),
        "market_state.json": ("market_state", {"states": {}, "observations": []}),
        "positions.json": ("positions", {"records": []}),
        "position_changes.json": ("position_changes", {"records": []}),
    }
    for filename, (artifact_type, body) in sorted(bodies.items(), key=lambda item: item[0].casefold()):
        payload = {**artifact_schema_fields(artifact_type, ARTIFACT_SCHEMA_VERSION), **body}
        (source / filename).write_text(json.dumps(payload), encoding="utf-8")
    references = _observe_source_payloads(source, monkeypatch)
    stage = cache_generation.stage_artifact_generation
    staged: list[str] = []

    def _stage(output_root, generation_id, artifacts, **kwargs):
        assert set(references) == {"meta.json", "net_value.json", *bodies}
        assert references["meta.json"]() is not None
        assert all(reference() is None for name, reference in references.items() if name != "meta.json")
        staged.append(generation_id)
        return stage(output_root, generation_id, artifacts, **kwargs)

    monkeypatch.setattr(cache_generation, "stage_artifact_generation", _stage)

    snapshot = publish_web_cache_generation(strategy_dir, "run-a", source, activate=activate)

    assert staged == ["run-a"]
    assert snapshot.generation_id == "run-a"
    assert len(snapshot.manifest["artifacts"]) == 7
    assert all(reference() is None for reference in references.values())
    assert web_cache_current_pointer_path(strategy_dir).is_file() is activate
    latest = read_web_cache_state(strategy_dir, force_validate=True).latest_attempt
    assert latest["status"] == "completed"
    assert latest["activated"] is activate


def test_source_validation_failure_releases_prior_payloads_and_preserves_pointers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    strategy_dir = tmp_path / "strategy"
    publish_web_cache_generation(strategy_dir, "run-current", _write_payloads(tmp_path / "source-current"))
    publish_web_cache_generation(strategy_dir, "run-history", _write_payloads(tmp_path / "history"), activate=False)
    current_path = web_cache_current_pointer_path(strategy_dir)
    latest_path = strategy_dir / "web_cache" / "latest_attempt.json"
    current_before, latest_before = current_path.read_bytes(), latest_path.read_bytes()
    source = _write_payloads(tmp_path / "source-invalid")
    invalid = {**artifact_schema_fields("position_changes", ARTIFACT_SCHEMA_VERSION), "records": {}}
    (source / "position_changes.json").write_text(json.dumps(invalid), encoding="utf-8")
    references = _observe_source_payloads(source, monkeypatch)

    def _stage(*args, **kwargs):
        pytest.fail("invalid source payload must be rejected before staging")

    monkeypatch.setattr(cache_generation, "stage_artifact_generation", _stage)

    with pytest.raises(ArtifactGenerationError, match="requires list field"):
        publish_web_cache_generation(strategy_dir, "run-invalid", source)

    assert references["net_value.json"]() is None
    assert "position_changes.json" not in references
    assert current_path.read_bytes() == current_before
    assert latest_path.read_bytes() == latest_before
    assert list_web_cache_generations(strategy_dir) == ("run-current", "run-history")


def test_staging_failure_does_not_retain_source_bodies_or_replace_pointers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    strategy_dir = tmp_path / "strategy"
    publish_web_cache_generation(strategy_dir, "run-current", _write_payloads(tmp_path / "source-current"))
    publish_web_cache_generation(strategy_dir, "run-history", _write_payloads(tmp_path / "history"), activate=False)
    current_path = web_cache_current_pointer_path(strategy_dir)
    latest_path = strategy_dir / "web_cache" / "latest_attempt.json"
    current_before, latest_before = current_path.read_bytes(), latest_path.read_bytes()
    source = _write_payloads(tmp_path / "source-failed")
    references = _observe_source_payloads(source, monkeypatch)

    def _stage(*args, **kwargs):
        assert references["meta.json"]() is not None
        assert references["net_value.json"]() is None
        raise ArtifactGenerationError("injected staging failure")

    monkeypatch.setattr(cache_generation, "stage_artifact_generation", _stage)

    with pytest.raises(ArtifactGenerationError, match="injected staging failure"):
        publish_web_cache_generation(strategy_dir, "run-failed", source)

    assert references["net_value.json"]() is None
    assert current_path.read_bytes() == current_before
    assert latest_path.read_bytes() == latest_before
    assert list_web_cache_generations(strategy_dir) == ("run-current", "run-history")


def test_web_cache_generation_rejects_wrong_schema_without_replacing_current(tmp_path: Path) -> None:
    strategy_dir = tmp_path / "strategy"
    publish_web_cache_generation(strategy_dir, "run-a", _write_payloads(tmp_path / "source-a"))
    invalid = _write_payloads(tmp_path / "source-b")
    payload = json.loads((invalid / "net_value.json").read_text(encoding="utf-8"))
    payload["schema_version"] = ARTIFACT_SCHEMA_VERSION - 1
    (invalid / "net_value.json").write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ArtifactGenerationError, match="schema version"):
        publish_web_cache_generation(strategy_dir, "run-b", invalid)

    assert resolve_current_web_cache(strategy_dir).generation_id == "run-a"
    assert list_web_cache_generations(strategy_dir) == ("run-a",)


def test_completed_web_cache_requires_net_value_before_publication(tmp_path: Path) -> None:
    strategy_dir = tmp_path / "strategy"
    source = _write_payloads(tmp_path / "source", include_net_value=False)

    with pytest.raises(ArtifactGenerationError, match="missing net_value"):
        publish_web_cache_generation(strategy_dir, "run-a", source)

    assert not web_cache_current_pointer_path(strategy_dir).exists()


def test_top_level_completed_status_cannot_bypass_required_net_value(tmp_path: Path) -> None:
    strategy_dir = tmp_path / "strategy"
    source = _write_payloads(tmp_path / "source", status="failed", include_net_value=False)
    meta_path = source / "meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta["status"] = "completed"
    meta["extra"] = {}
    meta_path.write_text(json.dumps(meta), encoding="utf-8")

    with pytest.raises(ArtifactGenerationError, match="missing net_value"):
        publish_web_cache_generation(strategy_dir, "run-a", source)


@pytest.mark.parametrize(
    ("filename", "artifact_type", "body", "message"),
    [
        ("trades.json", "trades", {}, "supported data field"),
        ("trades.json", "trades", {"records": {}, "diagnostics": []}, "field must be a list: records"),
        ("trades.json", "trades", {"records": [], "diagnostics": []}, "field must be an object: diagnostics"),
        ("trades.json", "trades", {"latest_signals": {"missing_code": 1}}, "requires boolean missing_code"),
        ("daily_holdings.json", "daily_holdings", {"dates": []}, "holdings_by_date"),
        ("market_state.json", "market_state", {"states": {}}, "observations"),
        ("positions.json", "positions", {"records": {}}, "requires list field"),
        ("position_changes.json", "position_changes", {"records": {}}, "requires list field"),
    ],
)
def test_web_cache_generation_rejects_invalid_artifact_shapes(
    tmp_path: Path, filename: str, artifact_type: str, body: dict[str, object], message: str
) -> None:
    strategy_dir = tmp_path / "strategy"
    source = _write_payloads(tmp_path / "source")
    payload = {**artifact_schema_fields(artifact_type, ARTIFACT_SCHEMA_VERSION), **body}
    (source / filename).write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ArtifactGenerationError, match=message):
        publish_web_cache_generation(strategy_dir, "run-a", source)


def test_web_cache_generation_rejects_misaligned_optional_net_value_series(tmp_path: Path) -> None:
    strategy_dir = tmp_path / "strategy"
    source = _write_payloads(tmp_path / "source")
    net_value_path = source / "net_value.json"
    payload = json.loads(net_value_path.read_text(encoding="utf-8"))
    payload["drawdown"] = [0.0, -0.1]
    net_value_path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ArtifactGenerationError, match="length mismatch"):
        publish_web_cache_generation(strategy_dir, "run-a", source)


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("dates", ["not-a-date"], "invalid date"),
        ("net_value", [0.0], "must be positive"),
        ("net_value", [-0.1], "must be positive"),
    ],
)
def test_web_cache_generation_rejects_invalid_net_value_contract(
    tmp_path: Path, field: str, value: list[object], message: str
) -> None:
    strategy_dir = tmp_path / "strategy"
    source = _write_payloads(tmp_path / "source")
    payload = json.loads((source / "net_value.json").read_text(encoding="utf-8"))
    payload[field] = value
    (source / "net_value.json").write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ArtifactGenerationError, match=message):
        publish_web_cache_generation(strategy_dir, "run-a", source)


def test_failed_web_cache_can_atomically_hide_previous_success(tmp_path: Path) -> None:
    strategy_dir = tmp_path / "strategy"
    publish_web_cache_generation(strategy_dir, "run-a", _write_payloads(tmp_path / "source-a"))
    failed = _write_payloads(tmp_path / "source-b", status="failed", include_net_value=False)

    snapshot = publish_web_cache_generation(strategy_dir, "run-b", failed)

    assert snapshot.generation_id == "run-b"
    assert not (snapshot.cache_dir / "net_value.json").exists()
    assert resolve_current_web_cache(strategy_dir).generation_id == "run-b"


def test_web_cache_reader_rejects_tamper_and_can_activate_rollback(tmp_path: Path) -> None:
    strategy_dir = tmp_path / "strategy"
    publish_web_cache_generation(strategy_dir, "run-a", _write_payloads(tmp_path / "source-a", net_value=1.1))
    current = publish_web_cache_generation(strategy_dir, "run-b", _write_payloads(tmp_path / "source-b", net_value=1.2))
    current.artifact_path("net_value.json").write_text("{}", encoding="utf-8")

    # Normal catalog reads reuse the validated snapshot keyed by current.json;
    # an explicit health check opts into re-hashing the immutable artifacts.
    assert resolve_current_web_cache(strategy_dir).generation_id == "run-b"
    with pytest.raises(ArtifactGenerationError, match=r"(?:size|hash) mismatch"):
        resolve_current_web_cache(strategy_dir, force_validate=True)
    inspection = inspect_current_web_cache(strategy_dir)
    assert inspection["ok"] is False
    assert inspection["has_pointer"] is True

    rollback = activate_web_cache_generation(strategy_dir, "run-a")
    assert rollback.generation_id == "run-a"
    assert resolve_current_web_cache(strategy_dir).generation_id == "run-a"


def test_cache_inspection_pins_current_and_attempt_during_publication(tmp_path, monkeypatch):
    strategy_dir = tmp_path / "strategy"
    publish_web_cache_generation(strategy_dir, "run-a", _write_payloads(tmp_path / "source-a"))
    next_source = _write_payloads(tmp_path / "source-b")
    read_attempt = cache_generation._read_latest_attempt_for_pointer

    def publish_after_attempt_read(directory, pointer):
        attempt = read_attempt(directory, pointer)
        publish_web_cache_generation(strategy_dir, "run-b", next_source)
        return attempt

    with monkeypatch.context() as during_inspection:
        during_inspection.setattr(cache_generation, "_read_latest_attempt_for_pointer", publish_after_attempt_read)
        inspection = inspect_current_web_cache(strategy_dir)

    assert inspection["ok"]
    assert inspection["generation_id"] == inspection["latest_attempt_generation_id"] == "run-a"
    assert inspect_current_web_cache(strategy_dir)["generation_id"] == "run-b"


def test_cache_inspection_retries_when_first_activation_races_an_attempt_read(tmp_path, monkeypatch):
    strategy_dir = tmp_path / "strategy"
    source = _write_payloads(tmp_path / "source")
    attempt_source = _write_payloads(tmp_path / "attempt")
    read_attempt = cache_generation._read_latest_attempt_for_pointer

    def publish_during_first_attempt_read(directory, pointer):
        if not pointer:
            publish_web_cache_generation(strategy_dir, "run-a", source)
            publish_web_cache_generation(strategy_dir, "run-b", attempt_source, activate=False)
        return read_attempt(directory, pointer)

    monkeypatch.setattr(cache_generation, "_read_latest_attempt_for_pointer", publish_during_first_attempt_read)

    inspection = inspect_current_web_cache(strategy_dir)
    assert inspection["ok"]
    assert inspection["generation_id"] == "run-a"
    assert inspection["latest_attempt_generation_id"] == "run-b"
    assert inspection["latest_attempt_activated"] is False


@pytest.mark.parametrize("has_activation_id", [True, False])
def test_unactivated_generation_preserves_current_and_records_latest_attempt(
    tmp_path: Path, has_activation_id: bool
) -> None:
    strategy_dir = tmp_path / "strategy"
    publish_web_cache_generation(strategy_dir, "run-a", _write_payloads(tmp_path / "source-a"))
    if not has_activation_id:
        pointer_path = web_cache_current_pointer_path(strategy_dir)
        pointer = json.loads(pointer_path.read_text(encoding="utf-8"))
        pointer.pop("activation_id")
        pointer["latest_attempt"]["current_activation_id"] = ""
        pointer_path.write_text(json.dumps(pointer), encoding="utf-8")
    failed_source = _write_payloads(tmp_path / "source-b", status="failed", include_net_value=False)
    failed_meta = json.loads((failed_source / "meta.json").read_text(encoding="utf-8"))
    failed_meta["error"] = "temporary source failure"
    failed_meta["evaluation_id"] = "eval-failed"
    (failed_source / "meta.json").write_text(json.dumps(failed_meta), encoding="utf-8")

    published = publish_web_cache_generation(strategy_dir, "run-b", failed_source, activate=False)

    assert published.generation_id == "run-b"
    assert resolve_current_web_cache(strategy_dir).generation_id == "run-a"
    latest_pointer = read_web_cache_state(strategy_dir, force_validate=True).latest_attempt
    assert latest_pointer["generation_id"] == "run-b"
    assert latest_pointer["current_generation_id"] == "run-a"
    assert latest_pointer["status"] == "failed"
    assert latest_pointer["activated"] is False
    assert latest_pointer["evaluation_id"] == "eval-failed"


def test_reader_does_not_serve_optional_file_outside_manifest(tmp_path: Path, monkeypatch) -> None:
    library_root = tmp_path / "strategy_library"
    strategy_dir = library_root / "demo"
    snapshot = publish_web_cache_generation(strategy_dir, "run-a", _write_payloads(tmp_path / "source"))
    injected = {**artifact_schema_fields("trades", ARTIFACT_SCHEMA_VERSION), "records": [{"source": "injected"}]}
    (snapshot.cache_dir / "trades.json").write_text(json.dumps(injected), encoding="utf-8")
    monkeypatch.setattr(library_cache, "LIBRARY_ROOT", library_root)

    assert library_results.get_library_trades("demo") is None


def test_derived_metrics_pin_one_generation_snapshot(monkeypatch) -> None:
    marker = SimpleNamespace(annualized_return=1.1**125 - 1.0)
    observed: list[object] = []

    monkeypatch.setattr(library_metrics, "_resolve_library_cache_snapshot", lambda name: marker)

    def _net_value(name, *, snapshot=None, include_benchmark=True):
        observed.append(snapshot)
        return {"dates": ["2024-01-02", "2024-01-03"], "net_value": [1.0, 1.1]}

    def _trades(name, *, snapshot=None):
        observed.append(snapshot)
        return {"records": []}

    monkeypatch.setattr(library_metrics, "get_library_net_value", _net_value)
    monkeypatch.setattr(library_metrics, "get_library_trades", _trades)

    assert library_metrics.compute_derived_metrics("demo") is not None
    assert observed == [marker, marker]


def test_web_cache_management_lists_and_activates_generations(tmp_path: Path) -> None:
    library_root = tmp_path / "strategy_library"
    strategy_dir = library_root / "demo"
    strategy_dir.mkdir(parents=True)
    publish_web_cache_generation(strategy_dir, "run-a", _write_payloads(tmp_path / "source-a"))
    publish_web_cache_generation(strategy_dir, "run-b", _write_payloads(tmp_path / "source-b"))
    listed = list_cache_generations(library_root)
    activated = activate_cache_generation(library_root, "demo", "run-a")

    assert listed["summary"]["valid_current"] == 1
    assert listed["items"][0]["ready_generations"] == ["run-a", "run-b"]
    assert activated["verified"] is True


def test_web_cache_prune_is_dry_run_by_default_and_invalidates_only_on_apply(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    strategy_dir = tmp_path / "strategy"
    for generation_id in ("run-a", "run-b", "run-c"):
        publish_web_cache_generation(strategy_dir, generation_id, _write_payloads(tmp_path / f"source-{generation_id}"))

    invalidations: list[Path] = []
    monkeypatch.setattr(
        cache_management, "invalidate_web_cache_snapshot_cache", lambda path: invalidations.append(Path(path))
    )
    plan = plan_web_cache_prune(strategy_dir, keep_last=0)
    dry_run = prune_web_cache_generations(strategy_dir, keep_last=0)

    assert plan["dry_run"] is True
    assert [item["generation_id"] for item in plan["candidates"]] == ["run-a", "run-b"]
    assert dry_run["removed"] == []
    assert invalidations == []

    applied = prune_web_cache_generations(strategy_dir, keep_last=0, apply=True)
    assert [item["generation_id"] for item in applied["removed"]] == ["run-a", "run-b"]
    assert invalidations == [strategy_dir]
    assert list_web_cache_generations(strategy_dir) == ("run-c",)


def test_full_web_cache_rebuild_report_is_sorted_and_measured(tmp_path: Path, monkeypatch) -> None:
    library_root = tmp_path / "strategy_library"
    for name in ("beta", "alpha"):
        strategy_dir = library_root / name
        strategy_dir.mkdir(parents=True)
        (strategy_dir / "config.ini").write_text("[strategy]\nmodule = strategy.py\n", encoding="utf-8")

    def _fake_run(name: str, *, clear_outputs: bool = False):
        assert clear_outputs is True
        strategy_dir = library_root / name
        publish_web_cache_generation(strategy_dir, f"run-{name}", _write_payloads(tmp_path / f"source-{name}"))
        return {"name": name, "status": "completed", "error": ""}

    monkeypatch.setattr(rebuild_tool.library_runtime, "_run_single", _fake_run)

    report = rebuild_tool.rebuild_cache_generations(library_root)

    assert [item["name"] for item in report["results"]] == ["alpha", "beta"]
    assert report["summary"]["strategy_count"] == 2
    assert report["summary"]["succeeded"] == 2
    assert report["summary"]["failed"] == 0
    assert report["summary"]["peak_rss_bytes"] > 0
    assert report["summary"]["generation_size_bytes"] > 0


def test_full_web_cache_rebuild_switches_all_library_roots_temporarily(tmp_path: Path, monkeypatch) -> None:
    library_root = tmp_path / "strategy_library"
    strategy_dir = library_root / "demo"
    strategy_dir.mkdir(parents=True)
    (strategy_dir / "config.ini").write_text("[strategy]\nmodule = strategy.py\n", encoding="utf-8")

    original_roots = {
        "cache": library_cache.LIBRARY_ROOT,
        "publication": library_cache_publication.LIBRARY_ROOT,
        "catalog": library_catalog.LIBRARY_ROOT,
        "metadata": library_metadata.LIBRARY_ROOT,
        "runtime": library_runtime.LIBRARY_ROOT,
    }

    def _fake_run(name: str, *, clear_outputs: bool = False):
        assert name == "demo"
        assert library_cache.LIBRARY_ROOT == library_root.resolve()
        assert library_cache_publication.LIBRARY_ROOT == library_root.resolve()
        assert library_catalog.LIBRARY_ROOT == library_root.resolve()
        assert library_metadata.LIBRARY_ROOT == library_root.resolve()
        assert library_runtime.LIBRARY_ROOT == library_root.resolve()
        publish_web_cache_generation(strategy_dir, "run-demo", _write_payloads(tmp_path / "source-demo"))
        return {"name": name, "status": "completed", "error": ""}

    monkeypatch.setattr(rebuild_tool.library_runtime, "_run_single", _fake_run)

    report = rebuild_tool.rebuild_cache_generations(library_root)

    assert report["summary"]["failed"] == 0
    assert {
        "cache": library_cache.LIBRARY_ROOT,
        "publication": library_cache_publication.LIBRARY_ROOT,
        "catalog": library_catalog.LIBRARY_ROOT,
        "metadata": library_metadata.LIBRARY_ROOT,
        "runtime": library_runtime.LIBRARY_ROOT,
    } == original_roots


@pytest.mark.parametrize(
    ("meta", "expected"),
    [
        ({"error": "failed"}, "failed"),
        ({"reason": "blocked"}, "blocked"),
        ({"message": "no summary"}, "no summary"),
        ({"extra": {"error": "nested"}}, "nested"),
        ({"extra": {"reason": "nested reason"}}, "nested reason"),
        ({"extra": {"message": "nested message"}}, "nested message"),
        ({"status": "completed"}, ""),
        ({"error": "", "reason": "", "message": ""}, ""),
    ],
)
def test_latest_attempt_error_prefers_first_nonempty_reason(meta: dict[str, object], expected: str) -> None:
    assert meta_error(meta) == expected


def test_latest_attempt_error_ignores_non_mapping_extra() -> None:
    assert meta_error({"extra": ["wrong"], "message": ""}) == ""


def test_cache_status_uses_top_level_status_when_extra_status_is_blank():
    assert meta_status({"status": "failed", "extra": {"status": "  "}}) == "failed"


@pytest.mark.parametrize(
    ("identity", "expected"),
    [
        (None, ("", "", "")),
        (
            {"id": "evaluation-1", "context_id": "context-1", "run_kind": "backtest"},
            ("evaluation-1", "context-1", "backtest"),
        ),
        ({"id": 123, "context_id": 456, "run_kind": "analysis"}, ("123", "456", "analysis")),
    ],
)
def test_attempt_payload_preserves_evaluation_identity(identity, expected):
    payload = cache_generation._latest_attempt_payload(
        generation_id="attempt",
        meta={"status": "failed", "reason": "worker", "evaluation_identity": identity},
        activated=False,
        current_generation_id="current",
        activation_id="current-activation",
    )
    assert tuple(payload[key] for key in ("evaluation_id", "evaluation_context_id", "run_kind")) == expected
    assert payload["current_generation_id"] == "current"
    assert payload["current_activation_id"] == "current-activation"
    assert payload["error"] == "worker"


def test_published_generation_records_latest_attempt_pointer(tmp_path: Path) -> None:
    strategy_dir = tmp_path / "strategy"
    source = _write_payloads(tmp_path / "source")
    snapshot = publish_web_cache_generation(strategy_dir, "run-latest", source)
    pointer = read_web_cache_state(strategy_dir, force_validate=True).latest_attempt
    assert pointer["generation_id"] == snapshot.generation_id
    assert pointer["generation_id"] == "run-latest"
    assert pointer["activated"] is True
    assert pointer["status"] == "completed"
    assert pointer["release_id"] == WEB_CACHE_RELEASE_ID


@pytest.mark.parametrize("prepared", [False, True])
def test_activated_publish_only_writes_current_pointer(tmp_path, monkeypatch, prepared):
    strategy_dir = tmp_path / "strategy"
    publish_web_cache_generation(strategy_dir, "old", _write_payloads(tmp_path / "source-old"))
    source = _write_payloads(tmp_path / "source-new")
    write_json = cache_generation._write_json_atomic

    def fail_sidecar(path, payload):
        if path.name == cache_generation.WEB_CACHE_LATEST_ATTEMPT_FILE:
            pytest.fail("activated publish must not write an attempt mirror")
        return write_json(path, payload)

    with monkeypatch.context() as failed_mirror:
        failed_mirror.setattr(cache_generation, "_write_json_atomic", fail_sidecar)
        if prepared:
            with cache_generation.prepare_web_cache_generation(strategy_dir, "new", source) as publication:
                snapshot = cache_generation.install_prepared_web_cache(publication)
        else:
            snapshot = publish_web_cache_generation(strategy_dir, "new", source)
    assert snapshot.generation_id == "new"
    assert not cache_generation.web_cache_latest_attempt_pointer_path(strategy_dir).exists()
    assert resolve_current_web_cache(strategy_dir, force_validate=True).generation_id == "new"
    assert read_web_cache_state(strategy_dir, force_validate=True).latest_attempt["generation_id"] == "new"

    activate_web_cache_generation(strategy_dir, "old")
    assert resolve_current_web_cache(strategy_dir).generation_id == "old"
    assert read_web_cache_state(strategy_dir, force_validate=True).latest_attempt["generation_id"] == "new"

    publish_web_cache_generation(strategy_dir, "history", _write_payloads(tmp_path / "history"), activate=False)
    assert read_web_cache_state(strategy_dir, force_validate=True).latest_attempt["generation_id"] == "history"
    assert resolve_current_web_cache(strategy_dir).generation_id == "old"


@pytest.mark.parametrize("activate", [False, True])
def test_failed_pointer_commit_leaves_previous_result_and_allows_retry(tmp_path, monkeypatch, activate):
    strategy_dir = tmp_path / "strategy"
    publish_web_cache_generation(strategy_dir, "old", _write_payloads(tmp_path / "source-old"))
    source = _write_payloads(tmp_path / "source-new")
    write_json = cache_generation._write_json_atomic
    pointer_path = (
        web_cache_current_pointer_path(strategy_dir)
        if activate
        else cache_generation.web_cache_latest_attempt_pointer_path(strategy_dir)
    )

    def fail_pointer(path, payload):
        if path == pointer_path:
            raise OSError("cache pointer unavailable")
        return write_json(path, payload)

    with monkeypatch.context() as failed_commit:
        failed_commit.setattr(cache_generation, "_write_json_atomic", fail_pointer)
        with pytest.raises(OSError, match="cache pointer unavailable"):
            publish_web_cache_generation(strategy_dir, "new", source, activate=activate)
    assert resolve_current_web_cache(strategy_dir).generation_id == "old"
    assert read_web_cache_state(strategy_dir, force_validate=True).latest_attempt["generation_id"] == "old"
    assert list_web_cache_generations(strategy_dir) == ("old",)
    assert publish_web_cache_generation(strategy_dir, "new", source, activate=activate).generation_id == "new"
    assert read_web_cache_state(strategy_dir, force_validate=True).latest_attempt["generation_id"] == "new"


def test_failed_generation_does_not_replace_current_latest_pointer(tmp_path: Path) -> None:
    strategy_dir = tmp_path / "strategy"
    publish_web_cache_generation(strategy_dir, "run-current", _write_payloads(tmp_path / "source-current"))
    invalid = _write_payloads(tmp_path / "source-invalid", include_net_value=False, status="completed")
    with pytest.raises(ArtifactGenerationError):
        publish_web_cache_generation(strategy_dir, "run-invalid", invalid)
    latest = read_web_cache_state(strategy_dir, force_validate=True).latest_attempt
    assert latest["generation_id"] == "run-current"


def test_unactivated_generation_is_listed_but_not_current(tmp_path: Path) -> None:
    strategy_dir = tmp_path / "strategy"
    source = _write_payloads(tmp_path / "source-unactivated")
    snapshot = publish_web_cache_generation(strategy_dir, "run-unactivated", source, activate=False)
    assert snapshot.generation_id == "run-unactivated"
    assert not web_cache_current_pointer_path(strategy_dir).exists()
    assert list_web_cache_generations(strategy_dir) == ("run-unactivated",)


def test_activate_generation_updates_current_and_latest_attempt(tmp_path: Path) -> None:
    strategy_dir = tmp_path / "strategy"
    source = _write_payloads(tmp_path / "source-activate")
    publish_web_cache_generation(strategy_dir, "run-inactive", source, activate=False)
    activated = activate_web_cache_generation(strategy_dir, "run-inactive")
    latest = read_web_cache_state(strategy_dir, force_validate=True).latest_attempt
    assert activated.generation_id == "run-inactive"
    assert latest["generation_id"] == "run-inactive"


def test_latest_attempt_payload_is_json_serializable(tmp_path: Path) -> None:
    strategy_dir = tmp_path / "strategy"
    publish_web_cache_generation(strategy_dir, "run-json", _write_payloads(tmp_path / "source-json"))
    payload = json.loads(web_cache_current_pointer_path(strategy_dir).read_text(encoding="utf-8"))["latest_attempt"]
    assert isinstance(payload, dict)
    assert set(
        ("artifact_type", "schema_version", "release_id", "generation_id", "status", "activated", "recorded_at")
    ).issubset(payload)


def test_latest_attempt_keeps_context_hash_independent_of_generation_hash(tmp_path: Path) -> None:
    strategy_dir = tmp_path / "strategy"
    publish_web_cache_generation(strategy_dir, "run-a", _write_payloads(tmp_path / "source-a"))
    pointer = read_web_cache_state(strategy_dir, force_validate=True).latest_attempt
    assert pointer["evaluation_context_id"] == ""
    assert pointer["evaluation_id"] == ""


def test_activated_attempt_file_is_not_a_fallback_for_current(tmp_path: Path) -> None:
    strategy_dir = tmp_path / "strategy"
    publish_web_cache_generation(strategy_dir, "run-a", _write_payloads(tmp_path / "source-a"))
    current_path = web_cache_current_pointer_path(strategy_dir)
    current = json.loads(current_path.read_text(encoding="utf-8"))
    legacy = {**current["latest_attempt"], "error": "old mirror"}
    cache_generation.web_cache_latest_attempt_pointer_path(strategy_dir).write_text(
        json.dumps(legacy), encoding="utf-8"
    )
    assert read_web_cache_state(strategy_dir).latest_attempt == current["latest_attempt"]

    current.pop("latest_attempt")
    current_path.write_text(json.dumps(current), encoding="utf-8")
    assert read_web_cache_state(strategy_dir).latest_attempt == {}


@pytest.mark.parametrize("invalid_current", [False, True])
def test_unactivated_generation_records_attempt_without_valid_current(tmp_path: Path, invalid_current: bool) -> None:
    strategy_dir = tmp_path / "strategy"
    source = _write_payloads(tmp_path / "source-unactivated-current")
    pointer = web_cache_current_pointer_path(strategy_dir)
    if invalid_current:
        pointer.parent.mkdir(parents=True)
        pointer.write_text("{}", encoding="utf-8")
    publish_web_cache_generation(strategy_dir, "run-unactivated-current", source, activate=False)
    assert pointer.exists() is invalid_current
    latest = read_web_cache_state(strategy_dir, force_validate=True).latest_attempt
    assert latest["activated"] is False
    assert latest["status"] == "completed"
    assert latest["release_id"] == WEB_CACHE_RELEASE_ID
    assert latest["generation_id"] == "run-unactivated-current"
    assert latest["current_generation_id"] == ""
    assert latest["artifact_type"] == "web_cache_latest_attempt"
    assert latest["schema_version"] == 1
    with pytest.raises(ArtifactGenerationError):
        resolve_current_web_cache(strategy_dir)
