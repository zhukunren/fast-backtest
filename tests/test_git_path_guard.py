from __future__ import annotations

from tools.git_path_guard import classify_track, validate_paths


def test_classify_track_detects_v2_v3_and_integration_prefixes() -> None:
    assert classify_track("track/v2/main") == "v2"
    assert classify_track("v3/ranking-kernel") == "v3"
    assert classify_track("integration/isolation-policy") == "integration"
    assert classify_track("perf/p2-roadmap") is None


def test_validate_paths_rejects_cross_track_mix_for_v3() -> None:
    result = validate_paths("v3", ["projects/engine_v3/src/engine_v3/cli.py", "projects/engine_v2/README.md"])

    assert result.allowed is False
    assert result.invalid_paths == ("projects/engine_v2/README.md",)


def test_validate_paths_accepts_v2_only_scope() -> None:
    result = validate_paths("v2", ["projects/engine_v2/src/engine_v2/adapters/cli.py"])

    assert result.allowed is True
    assert result.invalid_paths == ()


def test_validate_paths_allows_integration_scope() -> None:
    result = validate_paths("integration", ["docs/README.md", "projects/engine_v3/README.md"])

    assert result.allowed is True
    assert result.invalid_paths == ()


def test_validate_paths_skips_unclassified_branch() -> None:
    result = validate_paths(None, ["docs/README.md", "projects/engine_v2/README.md"])

    assert result.allowed is True
    assert "unclassified" in result.message
