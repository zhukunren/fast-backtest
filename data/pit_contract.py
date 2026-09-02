"""Stable facade for the point-in-time data contract.

Implementation ownership is split between primitive validation, historical
providers, and versioned snapshot IO. Existing imports remain stable here.
"""
from __future__ import annotations

from .pit_primitives import (
    PIT_CONTRACT_SCHEMA_VERSION,
    PIT_DATE_COLUMNS,
    PITContractError,
    PITDatasetSpec,
    assert_panel_preserved,
    frame_identity,
    json_safe,
    normalize_pit_keys,
    parse_pit_dates,
    validate_pit_frame,
)
from .pit_providers import (
    CorporateActionProvider,
    IndustryProvider,
    PITDataProvider,
    PITUniverseResolution,
    UniverseProvider,
)
from .pit_snapshot import (
    PitSnapshot,
    configured_pit_snapshot,
    join_pit_frame,
    load_pit_snapshot,
)


__all__ = [
    "CorporateActionProvider",
    "IndustryProvider",
    "PIT_CONTRACT_SCHEMA_VERSION",
    "PIT_DATE_COLUMNS",
    "PITContractError",
    "PITDataProvider",
    "PITDatasetSpec",
    "PITUniverseResolution",
    "PitSnapshot",
    "UniverseProvider",
    "assert_panel_preserved",
    "configured_pit_snapshot",
    "frame_identity",
    "join_pit_frame",
    "json_safe",
    "load_pit_snapshot",
    "normalize_pit_keys",
    "parse_pit_dates",
    "validate_pit_frame",
]
