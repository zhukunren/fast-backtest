from __future__ import annotations

from web.cache_compatibility import (
    build_projected_meta,
    is_compatible_previous_meta,
    projection_metadata,
)


def _meta(*, source_sha256: str = "source") -> dict[str, object]:
    return {
        "artifact_type": "run_metadata",
        "schema_version": 2,
        "strategy_module": "strategy.py",
        "cache_config": {
            "schema": 2,
            "static": {"engine": "slot_broker"},
            "source": {"file": "strategy.py", "sha256": source_sha256},
            "configured_window": {"start_time": "20240101", "end_time": "20261231"},
            "effective_window": {"start_time": "20240101", "end_time": "20260818"},
            "date_source": "override",
        },
        "evaluation_identity": {
            "effective_window": {"start_time": "20240101", "end_time": "20260818"},
            "data_cutoff": "20260818",
            "data_manifest_hash": "panel",
            "resolved_config_hash": "config",
            "resolved_config": {"portfolio": {"engine": "slot_broker"}},
        },
        "extra": {"status": "completed"},
    }


def test_cache_identity_requires_same_source_and_data_identity() -> None:
    previous = _meta()
    assert is_compatible_previous_meta(previous, _meta())
    assert not is_compatible_previous_meta(previous, _meta(source_sha256="other"))


def test_projection_metadata_is_explicitly_non_execution() -> None:
    projection = projection_metadata(
        previous_generation_id="generation-1",
        strategy_source_sha256="source",
    )
    assert projection["kind"] == "historical_terminal_result_compatibility"
    assert projection["execution_semantics"] == "mark_to_market"
    assert projection["execution_ledger"] == "projection_only"


def test_projected_meta_keeps_current_identity_and_previous_result_fields() -> None:
    current = _meta()
    previous = {**_meta(), "result": {"final_net_value": 1.25}}
    projected = build_projected_meta(
        current,
        previous,
        previous_generation_id="generation-1",
        strategy_source_sha256="source",
    )
    assert projected["result"] == {"final_net_value": 1.25}
    assert projected["cache_config"] == current["cache_config"]
    assert projected["cache_projection"]["previous_generation_id"] == "generation-1"
