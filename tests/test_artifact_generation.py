from __future__ import annotations

import hashlib
import json
from dataclasses import FrozenInstanceError, replace
from pathlib import Path
from types import SimpleNamespace
import threading

import pytest

from backtest.artifacts import (
    ARTIFACT_CATALOG,
    GENERATION_PROTOCOL_VERSION,
    ArtifactPathRule,
    ArtifactGenerationError,
    ArtifactSource,
    ArtifactSpec,
    activate_generation,
    current_pointer_path,
    build_artifact_catalog,
    has_pending_generation,
    list_ready_generations,
    publish_artifact_generation,
    resolve_current_generation,
    resolve_generation,
    stage_artifact_generation,
    write_run_result_artifacts,
)
from backtest.artifacts.protocols import (
    GENERATION_RULE_EXTERNAL_APPEND_ONLY,
    GENERATION_RULE_IMMUTABLE_COPY,
    MEDIA_TYPE_CSV,
    MEDIA_TYPE_JSON,
    MEDIA_TYPE_JSONL,
    MEDIA_TYPE_JSON_JSONL,
    MEDIA_TYPE_TEXT,
)


pytestmark = pytest.mark.unit


def _source(
    tmp_path: Path,
    relative_path: str,
    content: str,
    *,
    catalog_key: str,
) -> ArtifactSource:
    source = tmp_path / "sources" / Path(*Path(relative_path).parts)
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text(content, encoding="utf-8")
    return ArtifactSource(
        path=source,
        relative_path=relative_path,
        catalog_key=catalog_key,
    )


def _rewrite_generation_manifest(snapshot, mutate) -> None:
    manifest_path = snapshot.generation_dir / "manifest.json"
    ready_path = snapshot.generation_dir / "READY.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    mutate(manifest)
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=True, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    ready = json.loads(ready_path.read_text(encoding="utf-8"))
    ready["manifest_sha256"] = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
    ready_path.write_text(
        json.dumps(ready, ensure_ascii=True, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def test_artifact_catalog_declares_owner_version_writer_reader_and_generation_rule() -> None:
    assert ARTIFACT_CATALOG
    for key, entry in ARTIFACT_CATALOG.items():
        assert key
        assert entry.owner
        assert entry.schema_version > 0
        assert entry.writer
        assert entry.reader
        assert entry.generation_rule in {GENERATION_RULE_IMMUTABLE_COPY, GENERATION_RULE_EXTERNAL_APPEND_ONLY}
        assert entry.catalog_key == key
        assert entry.media_type in {MEDIA_TYPE_CSV, MEDIA_TYPE_JSON, MEDIA_TYPE_JSONL, MEDIA_TYPE_JSON_JSONL, MEDIA_TYPE_TEXT}
        assert entry.cardinality in {"one", "optional_one", "many"}
        assert entry.path_rule.patterns
    assert ARTIFACT_CATALOG["run_events"].generation_rule == GENERATION_RULE_EXTERNAL_APPEND_ONLY
    assert ARTIFACT_CATALOG["run_log"].generation_rule == GENERATION_RULE_EXTERNAL_APPEND_ONLY


def test_artifact_registry_and_specs_are_frozen_and_self_validating() -> None:
    spec = ARTIFACT_CATALOG["market_state"]
    with pytest.raises(FrozenInstanceError):
        spec.owner = "changed"  # type: ignore[misc]
    with pytest.raises(TypeError):
        ARTIFACT_CATALOG["new"] = spec  # type: ignore[index]
    with pytest.raises(ValueError, match="duplicate artifact catalog key"):
        build_artifact_catalog((spec, spec))
    with pytest.raises(ValueError, match="invalid media type"):
        replace(spec, catalog_key="invalid_media", media_type="XML")
    with pytest.raises(ValueError, match="unsupported token"):
        ArtifactPathRule("template", ("cache/{anything}.json",))


@pytest.mark.parametrize(
    ("kind", "patterns", "excluded_suffixes", "message"),
    [
        ("prefix", ("cache/meta.json",), (), "invalid artifact path rule kind"),
        ("exact", (), (), "at least one pattern"),
        ("exact", ("cache/meta.json", "cache\\meta.json"), (), "duplicate patterns"),
        ("exact", ("cache/{run_id}.json",), (), "cannot contain template tokens"),
        ("exact", ("cache/meta.json",), ("",), "empty excluded suffix"),
        ("template", ("cache/meta.json",), (), "has no token"),
        ("template", ("cache/{bad/{run_id}.json",), (), "invalid braces"),
        ("template", ("cache/{run_id}.json}",), (), "invalid braces"),
        ("exact", ("../cache/meta.json",), (), "invalid artifact catalog path"),
    ],
)
def test_artifact_path_rule_rejects_malformed_contracts(
    kind: str,
    patterns: tuple[str, ...],
    excluded_suffixes: tuple[str, ...],
    message: str,
) -> None:
    with pytest.raises(ValueError, match=message):
        ArtifactPathRule(kind, patterns, excluded_suffixes)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"owner": ""}, "empty owner"),
        ({"writer": ""}, "empty writer"),
        ({"reader": ""}, "empty reader"),
        ({"schema_version": True}, "invalid schema version"),
        ({"schema_version": 0}, "non-positive schema version"),
        ({"generation_rule": "mutable"}, "invalid generation rule"),
        ({"cardinality": "at_least_one"}, "invalid cardinality"),
        ({"path_rule": None}, "no valid path rule"),
    ],
)
def test_artifact_spec_rejects_invalid_contract_fields(
    changes: dict[str, object],
    message: str,
) -> None:
    with pytest.raises(ValueError, match=message):
        replace(ARTIFACT_CATALOG["market_state"], **changes)


def test_artifact_registry_rejects_invalid_items_and_empty_input() -> None:
    with pytest.raises(ValueError, match="invalid spec"):
        build_artifact_catalog(("market_state",))  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="cannot be empty"):
        build_artifact_catalog(())


def test_artifact_path_rules_cover_fixed_dynamic_protocol_and_web_outputs() -> None:
    cases = {
        "decision_artifacts": "signal_data/merged_signals.csv",
        "trading_frames": "return_date/position_1.csv",
        "processed_frames": "return_date_with_returns/position_1_with_returns.csv",
        "execution_ledger": "net_value_unique_date/portfolio_rejections.csv",
        "target_weight_targets": "net_value_unique_date/portfolio_targets.csv",
        "target_weight_intents": "net_value_unique_date/portfolio_intents.csv",
        "target_weight_positions": "net_value_unique_date/portfolio_positions.csv",
        "target_weight_program": "signal_data/target_weight_program.json",
        "single_signal": "signal_data/300001.SZ_signal.csv",
        "run_metadata": "run_meta/run-001.json",
        "compiled_plan": "run_meta/run-001_compiled_plan.json",
        "experiments": "experiments/experiments.jsonl",
        "web_cache_meta": "cache/meta.json",
    }
    for catalog_key, relative_path in cases.items():
        assert ARTIFACT_CATALOG[catalog_key].allows_path(relative_path)


def test_artifact_spec_rejects_invalid_fields() -> None:
    with pytest.raises(ValueError, match="invalid artifact catalog key"):
        ArtifactSpec(
            catalog_key="Bad-Key",
            owner="owner",
            schema_version=1,
            writer="writer",
            reader="reader",
            generation_rule=GENERATION_RULE_IMMUTABLE_COPY,
            media_type=MEDIA_TYPE_JSON,
            path_rule=ArtifactPathRule("exact", ("artifact.json",)),
            cardinality="one",
        )


def test_generation_is_invisible_until_ready_manifest_and_current_pointer_publish(tmp_path: Path) -> None:
    output_root = tmp_path / "output"
    source = _source(
        tmp_path,
        "signal_data/merged_signals.csv",
        "stock_code\n300001.SZ\n",
        catalog_key="decision_artifacts",
    )

    staging_dir = stage_artifact_generation(output_root, "run-a", [source])

    assert staging_dir.is_dir()
    assert not current_pointer_path(output_root).exists()
    snapshot = publish_artifact_generation(output_root, "run-a")

    assert not staging_dir.exists()
    assert (snapshot.generation_dir / "READY.json").is_file()
    assert (snapshot.generation_dir / "manifest.json").is_file()
    assert snapshot.artifact_path("signal_data/merged_signals.csv").read_text(encoding="utf-8") == (
        "stock_code\n300001.SZ\n"
    )
    assert [
        {
            key: item[key]
            for key in (
                "relative_path",
                "catalog_key",
                "owner",
                "schema_version",
                "required",
            )
        }
        for item in snapshot.manifest["artifacts"]
    ] == [
        {
            "relative_path": "signal_data/merged_signals.csv",
            "catalog_key": "decision_artifacts",
            "owner": "backtest.decisions",
            "schema_version": 2,
            "required": True,
        }
    ]
    assert resolve_current_generation(output_root).generation_id == "run-a"


def test_generation_manifest_is_independent_of_source_enumeration_order(tmp_path: Path) -> None:
    sources = [
        _source(
            tmp_path,
            "signal_data/merged_signals.csv",
            "z",
            catalog_key="decision_artifacts",
        ),
        _source(tmp_path, "market_state.json", "{}", catalog_key="market_state"),
        _source(
            tmp_path,
            "signal_data/all_trade_dates.csv",
            "a",
            catalog_key="decision_artifacts",
        ),
    ]
    snapshots = []
    for generation_id, ordered_sources in (
        ("run-forward", sources),
        ("run-reverse", list(reversed(sources))),
    ):
        output_root = tmp_path / generation_id
        stage_artifact_generation(output_root, generation_id, ordered_sources)
        snapshots.append(publish_artifact_generation(output_root, generation_id))

    first_paths = [item["relative_path"] for item in snapshots[0].manifest["artifacts"]]
    second_paths = [item["relative_path"] for item in snapshots[1].manifest["artifacts"]]
    assert first_paths == second_paths == [
        "market_state.json",
        "signal_data/all_trade_dates.csv",
        "signal_data/merged_signals.csv",
    ]
    assert snapshots[0].manifest["summary"] == snapshots[1].manifest["summary"]
    assert snapshots[0].manifest["artifacts"] == snapshots[1].manifest["artifacts"]


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("owner", "wrong.owner", "catalog contract mismatch"),
        ("schema_version", 999, "catalog contract mismatch"),
        ("size_bytes", 999, "size mismatch"),
        ("sha256", "0" * 64, "hash mismatch"),
    ],
)
def test_generation_reader_rejects_artifact_contract_and_integrity_corruption(
    tmp_path: Path,
    field: str,
    value: object,
    message: str,
) -> None:
    output_root = tmp_path / field
    source = _source(
        tmp_path,
        "signal_data/merged_signals.csv",
        "trade_date,stock_code\n",
        catalog_key="decision_artifacts",
    )
    stage_artifact_generation(output_root, "run-a", [source])
    snapshot = publish_artifact_generation(output_root, "run-a")

    _rewrite_generation_manifest(
        snapshot,
        lambda manifest: manifest["artifacts"][0].__setitem__(field, value),
    )

    with pytest.raises(ArtifactGenerationError, match=message):
        resolve_generation(output_root, "run-a")


def test_generation_reader_rejects_duplicate_manifest_paths(tmp_path: Path) -> None:
    output_root = tmp_path / "output"
    source = _source(
        tmp_path,
        "signal_data/merged_signals.csv",
        "trade_date,stock_code\n",
        catalog_key="decision_artifacts",
    )
    stage_artifact_generation(output_root, "run-a", [source])
    snapshot = publish_artifact_generation(output_root, "run-a")

    def _duplicate(manifest: dict) -> None:
        manifest["artifacts"].append(dict(manifest["artifacts"][0]))

    _rewrite_generation_manifest(snapshot, _duplicate)
    with pytest.raises(ArtifactGenerationError, match="duplicate path"):
        resolve_generation(output_root, "run-a")


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("artifact_type", "wrong", "invalid artifact_type"),
        ("protocol_version", GENERATION_PROTOCOL_VERSION + 1, "protocol version"),
        ("release_id", "wrong-release", "identity mismatch"),
        ("generation_id", "wrong-generation", "identity mismatch"),
    ],
)
def test_generation_reader_classifies_ready_marker_corruption(
    tmp_path: Path,
    field: str,
    value: object,
    message: str,
) -> None:
    output_root = tmp_path / field
    source = _source(tmp_path, "market_state.json", "{}", catalog_key="market_state")
    stage_artifact_generation(output_root, "run-a", [source])
    snapshot = publish_artifact_generation(output_root, "run-a")
    ready_path = snapshot.generation_dir / "READY.json"
    ready = json.loads(ready_path.read_text(encoding="utf-8"))
    ready[field] = value
    ready_path.write_text(json.dumps(ready), encoding="utf-8")

    with pytest.raises(ArtifactGenerationError, match=message):
        resolve_generation(output_root, "run-a")


def test_generation_hash_failure_does_not_replace_current_and_cleans_staging(tmp_path: Path) -> None:
    output_root = tmp_path / "output"
    first = _source(
        tmp_path,
        "signal_data/merged_signals.csv",
        "first",
        catalog_key="decision_artifacts",
    )
    stage_artifact_generation(output_root, "run-a", [first])
    publish_artifact_generation(output_root, "run-a")

    second = _source(
        tmp_path,
        "signal_data/merged_signals.csv",
        "second",
        catalog_key="decision_artifacts",
    )
    staging_dir = stage_artifact_generation(output_root, "run-b", [second])
    (staging_dir / "signal_data" / "merged_signals.csv").write_text("tampered", encoding="utf-8")

    with pytest.raises(ArtifactGenerationError, match=r"(?:size|hash) mismatch"):
        publish_artifact_generation(output_root, "run-b")

    assert resolve_current_generation(output_root).generation_id == "run-a"
    assert not staging_dir.exists()
    assert "run-b" not in list_ready_generations(output_root)


def test_generation_reader_rejects_unsupported_current_pointer_version(tmp_path: Path) -> None:
    output_root = tmp_path / "output"
    source = _source(tmp_path, "market_state.json", "{}", catalog_key="market_state")
    stage_artifact_generation(output_root, "run-a", [source])
    publish_artifact_generation(output_root, "run-a")
    pointer_path = current_pointer_path(output_root)
    pointer = json.loads(pointer_path.read_text(encoding="utf-8"))
    pointer["protocol_version"] = GENERATION_PROTOCOL_VERSION + 1
    pointer_path.write_text(json.dumps(pointer), encoding="utf-8")

    with pytest.raises(ArtifactGenerationError, match="protocol version"):
        resolve_current_generation(output_root)


def test_ready_generation_can_be_reactivated_for_atomic_rollback(tmp_path: Path) -> None:
    output_root = tmp_path / "output"
    for generation_id, content in (("run-a", "first"), ("run-b", "second")):
        source = _source(
            tmp_path,
            "signal_data/merged_signals.csv",
            content,
            catalog_key="decision_artifacts",
        )
        stage_artifact_generation(output_root, generation_id, [source])
        publish_artifact_generation(output_root, generation_id)

    assert resolve_current_generation(output_root).generation_id == "run-b"
    rollback = activate_generation(output_root, "run-a")

    assert rollback.generation_id == "run-a"
    assert resolve_current_generation(output_root).artifact_path(
        "signal_data/merged_signals.csv"
    ).read_text(encoding="utf-8") == "first"
    assert list_ready_generations(output_root) == ("run-a", "run-b")


def test_generation_rejects_path_traversal(tmp_path: Path) -> None:
    output_root = tmp_path / "output"
    source_path = tmp_path / "source.csv"
    source_path.write_text("value", encoding="utf-8")
    source = ArtifactSource(
        path=source_path,
        relative_path="../outside.csv",
        catalog_key="decision_artifacts",
    )

    with pytest.raises(ArtifactGenerationError, match="relative path"):
        stage_artifact_generation(output_root, "run-a", [source])


def test_generation_rejects_catalog_key_path_mismatch(tmp_path: Path) -> None:
    source_path = tmp_path / "source.json"
    source_path.write_text("{}", encoding="utf-8")
    source = ArtifactSource(
        path=source_path,
        relative_path="market_state.json",
        catalog_key="run_metadata",
    )

    with pytest.raises(ArtifactGenerationError, match="not allowed"):
        stage_artifact_generation(tmp_path / "output", "run-a", (source,))


def test_generation_rejects_catalog_cardinality_overflow(tmp_path: Path) -> None:
    sources = []
    for run_id in ("run-a", "run-b"):
        source_path = tmp_path / f"{run_id}.json"
        source_path.write_text("{}", encoding="utf-8")
        sources.append(
            ArtifactSource(
                path=source_path,
                relative_path=f"run_meta/{run_id}.json",
                catalog_key="run_metadata",
            )
        )

    with pytest.raises(ArtifactGenerationError, match="cardinality exceeded"):
        stage_artifact_generation(tmp_path / "output", "run-c", sources)


@pytest.mark.parametrize("defer_publish", [False, True])
def test_runtime_facade_publishes_direct_runs_and_defers_session_runs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    defer_publish: bool,
) -> None:
    output_root = tmp_path / "output"
    paths = SimpleNamespace(
        signal_data=output_root / "signal_data",
        stock_data=output_root / "stock_data",
        trade_data=output_root / "trade_data",
        return_date=output_root / "return_date",
        return_date_with_returns=output_root / "return_date_with_returns",
        net_value_unique_date=output_root / "net_value_unique_date",
    )
    cfg = SimpleNamespace(paths=paths)
    artifact_path = paths.signal_data / "merged_signals.csv"
    artifact_path.parent.mkdir(parents=True)
    artifact_path.write_text("trade_date,stock_code\n", encoding="utf-8")
    result = SimpleNamespace(identity=SimpleNamespace(run_id="run-a"))
    calls: list[tuple[object, object]] = []

    def _write_outputs(*, cfg, result):
        calls.append((cfg, result))
        return (
            ArtifactSource(
                path=artifact_path,
                relative_path="signal_data/merged_signals.csv",
                catalog_key="decision_artifacts",
            ),
        )

    monkeypatch.setattr(
        "backtest.reporting.artifact_outputs.write_run_result_outputs",
        _write_outputs,
    )

    snapshot = write_run_result_artifacts(
        cfg=cfg,
        result=result,
        defer_publish=defer_publish,
    )

    assert calls == [(cfg, result)]
    assert has_pending_generation(output_root, "run-a") is defer_publish
    assert current_pointer_path(output_root).exists() is not defer_publish
    assert (snapshot is None) is defer_publish


def test_runtime_facade_serializes_shared_output_projection_per_generation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    output_root = tmp_path / "output"
    paths = SimpleNamespace(
        signal_data=output_root / "signal_data",
        stock_data=output_root / "stock_data",
        trade_data=output_root / "trade_data",
        return_date=output_root / "return_date",
        return_date_with_returns=output_root / "return_date_with_returns",
        net_value_unique_date=output_root / "net_value_unique_date",
    )
    cfg = SimpleNamespace(paths=paths)
    first_writer_started = threading.Event()
    second_writer_started = threading.Event()
    release_first_writer = threading.Event()
    failures: list[Exception] = []

    def _write_outputs(*, cfg, result):
        run_id = result.identity.run_id
        artifact_path = cfg.paths.signal_data / "merged_signals.csv"
        artifact_path.parent.mkdir(parents=True, exist_ok=True)
        artifact_path.write_text(run_id, encoding="utf-8")
        if run_id == "run-a":
            first_writer_started.set()
            assert release_first_writer.wait(5)
        else:
            second_writer_started.set()
        return (
            ArtifactSource(
                path=artifact_path,
                relative_path="signal_data/merged_signals.csv",
                catalog_key="decision_artifacts",
            ),
        )

    monkeypatch.setattr(
        "backtest.reporting.artifact_outputs.write_run_result_outputs",
        _write_outputs,
    )

    def _run(run_id: str) -> None:
        try:
            write_run_result_artifacts(
                cfg=cfg,
                result=SimpleNamespace(identity=SimpleNamespace(run_id=run_id)),
                defer_publish=False,
            )
        except Exception as exc:  # pragma: no cover - reported by assertion below
            failures.append(exc)

    first = threading.Thread(target=_run, args=("run-a",))
    second = threading.Thread(target=_run, args=("run-b",))
    first.start()
    assert first_writer_started.wait(5)
    second.start()
    assert not second_writer_started.wait(0.15)
    release_first_writer.set()
    first.join(timeout=5)
    second.join(timeout=5)

    assert not first.is_alive()
    assert not second.is_alive()
    assert not failures
    assert resolve_generation(output_root, "run-a").artifact_path(
        "signal_data/merged_signals.csv"
    ).read_text(encoding="utf-8") == "run-a"
    assert resolve_generation(output_root, "run-b").artifact_path(
        "signal_data/merged_signals.csv"
    ).read_text(encoding="utf-8") == "run-b"
