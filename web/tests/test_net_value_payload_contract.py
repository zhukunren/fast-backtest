from __future__ import annotations

import json

import pytest

from backtest.artifacts import ArtifactGenerationError
from core.artifact_schema import ARTIFACT_SCHEMA_VERSION, artifact_schema_fields
from web import library_curves
from web.cache_generation import WebCacheArtifactSpec
from web.cache_payload_contracts import normalize_net_value_payload, validate_payload


def _valid_payload() -> dict[str, object]:
    return {
        "dates": ["2024-01-02", "2024-01-03"],
        "net_value": ["1.0", "1.1"],
        "drawdown": ["0", "-0.1"],
        "portfolios": {"slot_a": ["1.0", "1.1"]},
    }


def test_reader_uses_shared_net_value_normalization_contract() -> None:
    payload = _valid_payload()

    expected = normalize_net_value_payload(payload)
    actual = library_curves._validate_net_value_payload(payload)

    assert actual == expected
    assert actual == {
        "dates": ["2024-01-02", "2024-01-03"],
        "net_value": [1.0, 1.1],
        "drawdown": [0.0, -0.1],
        "portfolios": {"slot_a": [1.0, 1.1]},
    }


def test_reader_and_publisher_contract_reject_optional_null_series(tmp_path) -> None:
    payload = _valid_payload()
    payload["drawdown"] = None

    assert normalize_net_value_payload(payload) is None
    assert library_curves._validate_net_value_payload(payload) is None

    path = tmp_path / "net_value.json"
    path.write_text(
        json.dumps({
            **artifact_schema_fields("net_value", ARTIFACT_SCHEMA_VERSION),
            **payload,
        }),
        encoding="utf-8",
    )
    spec = WebCacheArtifactSpec("net_value.json", "web_cache_net_value", "net_value")
    with pytest.raises(ArtifactGenerationError, match="requires list field"):
        validate_payload(path, spec)
