from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from backtest.artifacts import ArtifactGenerationError
from core.artifact_schema import ARTIFACT_SCHEMA_VERSION, artifact_schema_fields
from web.cache_generation import (
    WEB_CACHE_LAYOUT_VERSION,
    WEB_CACHE_RELEASE_ID,
    activate_web_cache_generation,
    inspect_current_web_cache,
    list_web_cache_generations,
    publish_web_cache_generation,
    resolve_current_web_cache,
    web_cache_current_pointer_path,
)
from web import library_catalog, library_curves, library_insights
from web.tools.manage_cache_generations import (
    activate_cache_generation,
    archive_flat_caches,
    list_cache_generations,
)
from web.tools import rebuild_cache_generations as rebuild_tool


pytestmark = pytest.mark.unit


@pytest.fixture
def isolated_insight_memory_caches(monkeypatch) -> None:
    monkeypatch.setattr(
        library_insights,
        "_strategy_analysis_cache",
        type(library_insights._strategy_analysis_cache)(),
    )
    monkeypatch.setattr(
        library_insights,
        "_enhanced_compare_cache",
        type(library_insights._enhanced_compare_cache)(),
    )


def _write_payloads(
    root: Path,
    *,
    status: str = "completed",
    net_value: float = 1.1,
    include_net_value: bool = True,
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
    source = _write_payloads(
        tmp_path / "source",
        status="failed",
        include_net_value=False,
    )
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
        ("daily_holdings.json", "daily_holdings", {"dates": []}, "holdings_by_date"),
        ("market_state.json", "market_state", {"states": {}}, "observations"),
        ("positions.json", "positions", {"records": {}}, "requires list field"),
        (
            "position_changes.json",
            "position_changes",
            {"records": {}},
            "requires list field",
        ),
    ],
)
def test_web_cache_generation_rejects_invalid_artifact_shapes(
    tmp_path: Path,
    filename: str,
    artifact_type: str,
    body: dict[str, object],
    message: str,
) -> None:
    strategy_dir = tmp_path / "strategy"
    source = _write_payloads(tmp_path / "source")
    payload = {
        **artifact_schema_fields(artifact_type, ARTIFACT_SCHEMA_VERSION),
        **body,
    }
    (source / filename).write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ArtifactGenerationError, match=message):
        publish_web_cache_generation(strategy_dir, "run-a", source)


def test_web_cache_generation_rejects_misaligned_optional_net_value_series(
    tmp_path: Path,
) -> None:
    strategy_dir = tmp_path / "strategy"
    source = _write_payloads(tmp_path / "source")
    net_value_path = source / "net_value.json"
    payload = json.loads(net_value_path.read_text(encoding="utf-8"))
    payload["drawdown"] = [0.0, -0.1]
    net_value_path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ArtifactGenerationError, match="length mismatch"):
        publish_web_cache_generation(strategy_dir, "run-a", source)


def test_failed_web_cache_can_atomically_hide_previous_success(tmp_path: Path) -> None:
    strategy_dir = tmp_path / "strategy"
    publish_web_cache_generation(strategy_dir, "run-a", _write_payloads(tmp_path / "source-a"))
    failed = _write_payloads(
        tmp_path / "source-b",
        status="failed",
        include_net_value=False,
    )

    snapshot = publish_web_cache_generation(strategy_dir, "run-b", failed)

    assert snapshot.generation_id == "run-b"
    assert not (snapshot.cache_dir / "net_value.json").exists()
    assert resolve_current_web_cache(strategy_dir).generation_id == "run-b"


def test_web_cache_reader_rejects_tamper_and_can_activate_rollback(tmp_path: Path) -> None:
    strategy_dir = tmp_path / "strategy"
    publish_web_cache_generation(strategy_dir, "run-a", _write_payloads(tmp_path / "source-a", net_value=1.1))
    current = publish_web_cache_generation(
        strategy_dir,
        "run-b",
        _write_payloads(tmp_path / "source-b", net_value=1.2),
    )
    current.artifact_path("net_value.json").write_text("{}", encoding="utf-8")

    with pytest.raises(ArtifactGenerationError, match=r"(?:size|hash) mismatch"):
        resolve_current_web_cache(strategy_dir)
    inspection = inspect_current_web_cache(strategy_dir)
    assert inspection["ok"] is False
    assert inspection["has_pointer"] is True

    rollback = activate_web_cache_generation(strategy_dir, "run-a")
    assert rollback.generation_id == "run-a"
    assert resolve_current_web_cache(strategy_dir).generation_id == "run-a"


def test_reader_does_not_serve_optional_file_outside_manifest(
    tmp_path: Path,
    monkeypatch,
) -> None:
    library_root = tmp_path / "strategy_library"
    strategy_dir = library_root / "demo"
    snapshot = publish_web_cache_generation(
        strategy_dir,
        "run-a",
        _write_payloads(tmp_path / "source"),
    )
    injected = {
        **artifact_schema_fields("trades", ARTIFACT_SCHEMA_VERSION),
        "records": [{"source": "injected"}],
    }
    (snapshot.cache_dir / "trades.json").write_text(
        json.dumps(injected),
        encoding="utf-8",
    )
    monkeypatch.setattr(library_catalog, "LIBRARY_ROOT", library_root)

    assert library_curves.get_library_trades("demo") is None


def test_derived_metrics_pin_one_generation_snapshot(monkeypatch) -> None:
    marker = object()
    observed: list[object] = []

    monkeypatch.setattr(
        library_insights,
        "_resolve_library_cache_snapshot",
        lambda name: marker,
    )

    def _net_value(name, *, snapshot=None):
        observed.append(snapshot)
        return {
            "dates": ["2024-01-02", "2024-01-03"],
            "net_value": [1.0, 1.1],
        }

    def _trades(name, *, snapshot=None):
        observed.append(snapshot)
        return {"records": []}

    monkeypatch.setattr(library_insights, "get_library_net_value", _net_value)
    monkeypatch.setattr(library_insights, "get_library_trades", _trades)

    assert library_insights.compute_derived_metrics("demo") is not None
    assert observed == [marker, marker]


def test_strategy_analysis_memory_cache_is_scoped_to_generation(
    monkeypatch,
    isolated_insight_memory_caches,
) -> None:
    generation_a = SimpleNamespace(generation_id="run-a")
    generation_b = SimpleNamespace(generation_id="run-b")
    net_value_calls: list[tuple[str, str]] = []

    def _net_value(name, *, snapshot=None):
        net_value_calls.append((name, snapshot.generation_id))
        ending_value = 1.1 if snapshot.generation_id == "run-a" else 1.2
        return {
            "dates": ["2024-01-02", "2024-01-03"],
            "net_value": [1.0, ending_value],
        }

    monkeypatch.setattr(library_insights, "get_library_net_value", _net_value)
    monkeypatch.setattr(
        library_insights,
        "compute_derived_metrics",
        lambda name, *, snapshot=None: {
            "ann_return": 0.1,
            "sharpe": 1.0,
            "calmar": 1.0,
        },
    )
    monkeypatch.setattr(
        library_insights,
        "get_library_trades",
        lambda name, *, snapshot=None: {"records": []},
    )
    monkeypatch.setattr(
        library_insights,
        "get_library_daily_holdings",
        lambda name, *, snapshot=None: {
            "dates": ["2024-01-02", "2024-01-03"],
        },
    )
    monkeypatch.setattr(
        library_insights,
        "get_library_market_state",
        lambda name, *, snapshot=None: {"states": {"trend": []}},
    )

    first = library_insights.compute_library_strategy_analysis(
        "demo",
        snapshot=generation_a,
    )
    repeated = library_insights.compute_library_strategy_analysis(
        "demo",
        snapshot=generation_a,
    )
    refreshed = library_insights.compute_library_strategy_analysis(
        "demo",
        snapshot=generation_b,
    )

    assert first is not None
    assert repeated is first
    assert refreshed is not None
    assert refreshed is not first
    assert first["return_profile"]["cum_return"] == pytest.approx(0.1)
    assert refreshed["return_profile"]["cum_return"] == pytest.approx(0.2)
    assert net_value_calls == [("demo", "run-a"), ("demo", "run-b")]


def test_enhanced_compare_memory_cache_is_scoped_to_generations(
    monkeypatch,
    isolated_insight_memory_caches,
) -> None:
    generations = {"alpha": "run-a", "beta": "run-b"}
    snapshot_calls: list[str] = []
    net_value_calls: list[tuple[str, str]] = []
    analysis_calls: list[tuple[str, str]] = []

    def _snapshot(name):
        snapshot_calls.append(name)
        return SimpleNamespace(generation_id=generations[name])

    def _net_value(name, *, snapshot=None):
        net_value_calls.append((name, snapshot.generation_id))
        values = [1.0, 1.1, 1.2] if name == "alpha" else [1.0, 0.95, 1.05]
        return {
            "dates": ["2024-01-02", "2024-01-03", "2024-01-04"],
            "net_value": values,
        }

    def _analysis(name, *, snapshot=None):
        analysis_calls.append((name, snapshot.generation_id))
        return {
            "score": {"value": 80.0, "grade": "A"},
            "return_profile": {
                "cum_return": 0.2,
                "ann_return": 0.1,
                "max_drawdown": -0.05,
                "sharpe": 1.0,
                "calmar": 2.0,
                "positive_month_ratio": 0.6,
            },
            "trade_profile": {"win_rate": 0.5, "record_count": 10},
            "market_state": {"states": {"trend": []}},
        }

    monkeypatch.setattr(library_insights, "_resolve_library_cache_snapshot", _snapshot)
    monkeypatch.setattr(library_insights, "get_library_net_value", _net_value)
    monkeypatch.setattr(library_insights, "compute_library_strategy_analysis", _analysis)
    monkeypatch.setattr(
        library_insights,
        "get_library_catalog",
        lambda: {
            "items": [
                {"name": "alpha", "title": "Alpha"},
                {"name": "beta", "title": "Beta"},
            ]
        },
    )

    first = library_insights.compute_enhanced_compare(["alpha", "beta"])
    repeated = library_insights.compute_enhanced_compare(["alpha", "beta"])
    generations["beta"] = "run-b2"
    refreshed = library_insights.compute_enhanced_compare(["alpha", "beta"])

    assert first is not None
    assert repeated is first
    assert refreshed is not None
    assert refreshed is not first
    assert snapshot_calls == ["alpha", "beta"] * 3
    assert net_value_calls == [
        ("alpha", "run-a"),
        ("beta", "run-b"),
        ("alpha", "run-a"),
        ("beta", "run-b2"),
    ]
    assert analysis_calls == net_value_calls


def test_web_cache_management_lists_activates_and_archives_flat_cache(tmp_path: Path) -> None:
    library_root = tmp_path / "strategy_library"
    strategy_dir = library_root / "demo"
    strategy_dir.mkdir(parents=True)
    publish_web_cache_generation(strategy_dir, "run-a", _write_payloads(tmp_path / "source-a"))
    publish_web_cache_generation(strategy_dir, "run-b", _write_payloads(tmp_path / "source-b"))
    flat_cache = strategy_dir / "cache"
    flat_cache.mkdir()
    (flat_cache / "meta.json").write_text("{}", encoding="utf-8")

    listed = list_cache_generations(library_root)
    dry_run = archive_flat_caches(
        library_root,
        apply=False,
        archive_id="before-cutover",
    )
    activated = activate_cache_generation(library_root, "demo", "run-a")
    archived = archive_flat_caches(
        library_root,
        apply=True,
        archive_id="before-cutover",
    )

    assert listed["summary"]["valid_current"] == 1
    assert listed["items"][0]["ready_generations"] == ["run-a", "run-b"]
    assert dry_run[0]["exists"] is True
    assert dry_run[0]["moved"] is False
    assert activated["verified"] is True
    assert archived[0]["moved"] is True
    assert not flat_cache.exists()
    assert (strategy_dir / "cache_archive" / "schema-v1" / "before-cutover" / "meta.json").is_file()


def test_full_web_cache_rebuild_report_is_sorted_and_measured(tmp_path: Path, monkeypatch) -> None:
    library_root = tmp_path / "strategy_library"
    for name in ("beta", "alpha"):
        strategy_dir = library_root / name
        strategy_dir.mkdir(parents=True)
        (strategy_dir / "config.ini").write_text(
            "[strategy]\nmodule = strategy.py\n",
            encoding="utf-8",
        )
        (strategy_dir / "cache").mkdir()

    def _fake_run(name: str):
        strategy_dir = library_root / name
        publish_web_cache_generation(
            strategy_dir,
            f"run-{name}",
            _write_payloads(tmp_path / f"source-{name}"),
        )
        return {"name": name, "status": "completed", "error": ""}

    monkeypatch.setattr(rebuild_tool.library, "_run_single", _fake_run)

    report = rebuild_tool.rebuild_cache_generations(
        library_root,
        archive_flat=True,
        archive_id="pre-cutover",
    )

    assert [item["name"] for item in report["results"]] == ["alpha", "beta"]
    assert report["summary"]["strategy_count"] == 2
    assert report["summary"]["succeeded"] == 2
    assert report["summary"]["failed"] == 0
    assert report["summary"]["peak_rss_bytes"] > 0
    assert report["summary"]["generation_size_bytes"] > 0
    assert all(item["moved"] for item in report["archive"])
