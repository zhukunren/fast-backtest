from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

import backtest.artifacts.generation as generation_module
from backtest.artifacts import (
    ARTIFACT_CATALOG,
    GENERATION_PROTOCOL_VERSION,
    ArtifactGenerationError,
    ArtifactSource,
    activate_generation,
    current_pointer_path,
    has_pending_generation,
    infer_catalog_key,
    list_ready_generations,
    publish_artifact_generation,
    resolve_current_generation,
    sources_from_output_paths,
    stage_artifact_generation,
    write_run_result_artifacts,
)
from tools import manage_artifact_generations
from tools.inspect_run_artifacts import inspect_artifact_generation


pytestmark = pytest.mark.unit


def _source(tmp_path: Path, relative_path: str, content: str) -> ArtifactSource:
    source = tmp_path / "sources" / Path(*Path(relative_path).parts)
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text(content, encoding="utf-8")
    return ArtifactSource(
        path=source,
        relative_path=relative_path,
        catalog_key=infer_catalog_key(relative_path),
    )


def test_artifact_catalog_declares_owner_version_writer_reader_and_generation_rule() -> None:
    assert ARTIFACT_CATALOG
    for key, entry in ARTIFACT_CATALOG.items():
        assert key
        assert entry.owner
        assert entry.schema_version > 0
        assert entry.writer
        assert entry.reader
        assert entry.generation_rule in {"immutable_copy", "external_append_only"}
    assert ARTIFACT_CATALOG["run_events"].generation_rule == "external_append_only"
    assert ARTIFACT_CATALOG["run_log"].generation_rule == "external_append_only"


def test_generation_is_invisible_until_ready_manifest_and_current_pointer_publish(tmp_path: Path) -> None:
    output_root = tmp_path / "output"
    source = _source(tmp_path, "signal_data/merged_signals.csv", "stock_code\n300001.SZ\n")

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
    assert resolve_current_generation(output_root).generation_id == "run-a"


def test_generation_publish_retries_transient_directory_permission_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    output_root = tmp_path / "output"
    source = _source(tmp_path, "signal_data/merged_signals.csv", "stock_code\n300001.SZ\n")
    stage_artifact_generation(output_root, "run-a", [source])
    original_replace = generation_module.os.replace
    publish_attempts = 0

    def _transient_replace(source_path: Path, destination_path: Path) -> None:
        nonlocal publish_attempts
        source_path = Path(source_path)
        destination_path = Path(destination_path)
        if source_path.parent.name == ".staging" and destination_path.parent.name == "generations":
            publish_attempts += 1
            if publish_attempts < 3:
                raise PermissionError(5, "transient directory lock", str(source_path))
        original_replace(source_path, destination_path)

    monkeypatch.setattr(generation_module, "_REPLACE_PERMISSION_RETRY_DELAYS", (0.0, 0.0))
    monkeypatch.setattr(generation_module.os, "replace", _transient_replace)

    snapshot = publish_artifact_generation(output_root, "run-a")

    assert publish_attempts == 3
    assert snapshot.generation_id == "run-a"
    assert resolve_current_generation(output_root).generation_id == "run-a"


def test_generation_publish_permission_error_preserves_current_and_cleans_staging(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    output_root = tmp_path / "output"
    first = _source(tmp_path, "signal_data/merged_signals.csv", "first")
    stage_artifact_generation(output_root, "run-a", [first])
    publish_artifact_generation(output_root, "run-a")
    second = _source(tmp_path, "signal_data/merged_signals.csv", "second")
    staging_dir = stage_artifact_generation(output_root, "run-b", [second])
    original_replace = generation_module.os.replace

    def _locked_replace(source_path: Path, destination_path: Path) -> None:
        source_path = Path(source_path)
        destination_path = Path(destination_path)
        if source_path.parent.name == ".staging" and destination_path.parent.name == "generations":
            raise PermissionError(5, "persistent directory lock", str(source_path))
        original_replace(source_path, destination_path)

    monkeypatch.setattr(generation_module, "_REPLACE_PERMISSION_RETRY_DELAYS", ())
    monkeypatch.setattr(generation_module.os, "replace", _locked_replace)

    with pytest.raises(PermissionError, match="persistent directory lock"):
        publish_artifact_generation(output_root, "run-b")

    assert resolve_current_generation(output_root).generation_id == "run-a"
    assert not staging_dir.exists()
    assert "run-b" not in list_ready_generations(output_root)


def test_generation_hash_failure_does_not_replace_current_and_cleans_staging(tmp_path: Path) -> None:
    output_root = tmp_path / "output"
    first = _source(tmp_path, "signal_data/merged_signals.csv", "first")
    stage_artifact_generation(output_root, "run-a", [first])
    publish_artifact_generation(output_root, "run-a")

    second = _source(tmp_path, "signal_data/merged_signals.csv", "second")
    staging_dir = stage_artifact_generation(output_root, "run-b", [second])
    (staging_dir / "signal_data" / "merged_signals.csv").write_text("tampered", encoding="utf-8")

    with pytest.raises(ArtifactGenerationError, match=r"(?:size|hash) mismatch"):
        publish_artifact_generation(output_root, "run-b")

    assert resolve_current_generation(output_root).generation_id == "run-a"
    assert not staging_dir.exists()
    assert "run-b" not in list_ready_generations(output_root)


def test_generation_reader_rejects_unsupported_current_pointer_version(tmp_path: Path) -> None:
    output_root = tmp_path / "output"
    source = _source(tmp_path, "market_state.json", "{}")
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
        source = _source(tmp_path, "signal_data/merged_signals.csv", content)
        stage_artifact_generation(output_root, generation_id, [source])
        publish_artifact_generation(output_root, generation_id)

    assert resolve_current_generation(output_root).generation_id == "run-b"
    rollback = activate_generation(output_root, "run-a")

    assert rollback.generation_id == "run-a"
    assert resolve_current_generation(output_root).artifact_path(
        "signal_data/merged_signals.csv"
    ).read_text(encoding="utf-8") == "first"
    assert list_ready_generations(output_root) == ("run-a", "run-b")


def test_generation_rejects_path_traversal_and_unknown_catalog_paths(tmp_path: Path) -> None:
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
    with pytest.raises(ValueError, match="no catalog entry"):
        infer_catalog_key("unknown/output.bin")


def test_sources_from_output_paths_uses_stable_logical_directories(tmp_path: Path) -> None:
    output_root = tmp_path / "output"
    paths = SimpleNamespace(
        signal_data=output_root / "custom_signal",
        stock_data=output_root / "custom_stock",
        trade_data=output_root / "custom_trade",
        return_date=output_root / "custom_return",
        return_date_with_returns=output_root / "custom_processed",
        net_value_unique_date=output_root / "custom_net_value",
    )
    cfg = SimpleNamespace(paths=paths)
    source_path = paths.net_value_unique_date / "portfolio_fills.csv"
    source_path.parent.mkdir(parents=True)
    source_path.write_text("order_id\n", encoding="utf-8")

    sources = sources_from_output_paths(cfg, [source_path])

    assert len(sources) == 1
    assert sources[0].relative_path == "net_value_unique_date/portfolio_fills.csv"
    assert sources[0].catalog_key == "execution_ledger"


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
        return (artifact_path,)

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


def test_generation_management_cli_lists_and_atomically_activates(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    output_root = tmp_path / "output"
    for generation_id, content in (("run-a", "first"), ("run-b", "second")):
        source = _source(tmp_path, "signal_data/merged_signals.csv", content)
        stage_artifact_generation(output_root, generation_id, [source])
        publish_artifact_generation(output_root, generation_id)

    list_rc = manage_artifact_generations.main(
        ["--output-root", str(output_root), "list"]
    )
    listed = json.loads(capsys.readouterr().out)
    activate_rc = manage_artifact_generations.main(
        ["--output-root", str(output_root), "activate", "run-a"]
    )
    activated = json.loads(capsys.readouterr().out)

    assert list_rc == 0
    assert listed["current_generation_id"] == "run-b"
    assert [item["generation_id"] for item in listed["generations"]] == ["run-a", "run-b"]
    assert activate_rc == 0
    assert activated["activated_generation_id"] == "run-a"
    assert activated["current_pointer_verified"] is True
    assert resolve_current_generation(output_root).generation_id == "run-a"


def test_generation_inspector_accepts_hash_valid_run_result_only_scope(tmp_path: Path) -> None:
    output_root = tmp_path / "output"
    source = _source(tmp_path, "signal_data/merged_signals.csv", "trade_date,stock_code\n")
    stage_artifact_generation(output_root, "run-a", [source])
    publish_artifact_generation(output_root, "run-a")

    inspection = inspect_artifact_generation(output_root)

    assert inspection["ok"] is True
    assert inspection["summary"] == {"pass": 1, "warn": 1, "fail": 0}
    assert inspection["artifact_generation"]["scope"] == "run_result_only"
