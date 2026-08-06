from __future__ import annotations

import configparser
import json
from pathlib import Path

import pytest

from tools import publish_web_strategy_snapshots as publisher


ROOT = Path(__file__).resolve().parents[1]
MANAGED_SOURCES = {
    "codex_2024_2026_qualified_reclaim_chase": (
        "strategy_library/generated/codex_2024_2026_qualified_reclaim_chase.py"
    ),
    "codex_2024_now_ret400_win55_2x2": (
        "strategy_library/generated/codex_2024_now_ret400_win55_2x2.py"
    ),
    "codex_chase_dd_control_breakout": (
        "strategy_library/generated/codex_chase_dd_control_breakout.py"
    ),
    "codex_chase_momentum_breakout": (
        "strategy_library/generated/codex_chase_momentum_breakout.py"
    ),
    "codex_focus_medium_frontier_ge2": (
        "strategy_library/builtin/codex_focus_medium_frontier_ge2.py"
    ),
    "codex_fresh_accel_chase_breakout": (
        "strategy_library/generated/codex_fresh_accel_chase_breakout.py"
    ),
    "codex_post_burst_quiet_reclaim": (
        "strategy_library/generated/codex_post_burst_quiet_reclaim.py"
    ),
}
WEB_ONLY_NAMES = {
    "bulk_0215_rsi_reclaim",
    "bulk_0312_rsi_reclaim",
    "bulk_0315_rsi_reclaim",
    "bulk_0316_rsi_reclaim",
    "codex_2021_now_growth_pullback_rebound_3x2",
    "codex_2021_now_breadth_thrust_leaders_3x2",
    "codex_2021_now_deep_gap_reversal_3x2",
    "codex_2021_now_dormant_range_breakout_3x2",
    "codex_2021_now_dual_horizon_restart_3x2",
    "codex_2021_now_failed_floor_reclaim_3x2",
    "codex_2021_now_gap_repair_impulse_3x2",
    "codex_2021_now_opening_gap_rejection_3x2",
    "codex_2021_now_star_chinext_3x2",
    "codex_2024_2025_shock_reclaim_confirm",
}


def _entry(name: str, source: str) -> dict[str, str]:
    base = f"web/strategy_library/{name}"
    return {
        "name": name,
        "source": source,
        "snapshot": f"{base}/strategy.py",
        "config": f"{base}/config.ini",
        "source_sha256": "",
        "snapshot_sha256": "",
        "config_sha256": "",
    }


def _write_fixture_manifest(repo_root: Path, entries: list[dict[str, str]]) -> Path:
    manifest = repo_root / "web" / "strategy_publication_manifest.json"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "authority": "strategy_library",
                "hash_normalization": publisher.HASH_NORMALIZATION,
                "entries": entries,
            },
            indent=2,
            sort_keys=True,
        ),
        encoding="utf-8",
    )
    return manifest


def _write_strategy_fixture(repo_root: Path, *, name: str, source: bytes, snapshot: bytes) -> None:
    source_path = repo_root / "strategy_library" / "generated" / f"{name}.py"
    strategy_dir = repo_root / "web" / "strategy_library" / name
    source_path.parent.mkdir(parents=True, exist_ok=True)
    strategy_dir.mkdir(parents=True, exist_ok=True)
    source_path.write_bytes(source)
    (strategy_dir / "strategy.py").write_bytes(snapshot)
    (strategy_dir / "config.ini").write_bytes(b"[strategy]\r\nmodule = strategy.py\r\n")


def test_repository_manifest_freezes_the_seven_intended_snapshot_owners() -> None:
    _, entries = publisher.load_manifest(ROOT)
    observed = {entry.name: entry.source_relative for entry in entries}

    assert observed == MANAGED_SOURCES
    assert WEB_ONLY_NAMES.isdisjoint(observed)
    assert all("web/data/admin" not in entry.snapshot_relative for entry in entries)
    actual_web_names = {
        path.name
        for path in (ROOT / "web" / "strategy_library").iterdir()
        if path.is_dir() and (path / "strategy.py").is_file()
    }
    assert actual_web_names == set(MANAGED_SOURCES) | WEB_ONLY_NAMES

    report = publisher.check_publication(ROOT)
    assert report["managed_count"] == 7
    assert report["managed_names"] == sorted(MANAGED_SOURCES, key=str.casefold)
    for entry in entries:
        parser = configparser.ConfigParser(
            interpolation=None,
            inline_comment_prefixes=("#", ";"),
        )
        parser.read(entry.config_path, encoding="utf-8")
        assert parser.get("panel", "source") == "parquet"
        assert not parser.has_option("panel", "use_signal_hook")


def test_publish_copies_declared_source_and_tracks_lf_normalized_identities(tmp_path: Path) -> None:
    name = "alpha_strategy"
    source = b"VALUE = 1\r\nMESSAGE = 'canonical'\r\n"
    _write_strategy_fixture(tmp_path, name=name, source=source, snapshot=b"VALUE = 0\n")
    manifest = _write_fixture_manifest(
        tmp_path,
        [_entry(name, f"strategy_library/generated/{name}.py")],
    )
    unmanaged = tmp_path / "web" / "strategy_library" / "local_upload" / "strategy.py"
    unmanaged.parent.mkdir(parents=True)
    unmanaged.write_bytes(b"USER_VALUE = 7\n")

    report = publisher.publish(tmp_path)

    snapshot = tmp_path / "web" / "strategy_library" / name / "strategy.py"
    assert snapshot.read_bytes() == source
    assert unmanaged.read_bytes() == b"USER_VALUE = 7\n"
    assert report["updated"] == [
        f"web/strategy_library/{name}/strategy.py",
        "web/strategy_publication_manifest.json",
    ]
    payload = json.loads(manifest.read_text(encoding="utf-8"))
    published = payload["entries"][0]
    assert published["source_sha256"] == published["snapshot_sha256"]
    assert len(published["config_sha256"]) == 64
    assert publisher.check_publication(tmp_path)["ok"] is True


def test_check_is_read_only_and_rejects_snapshot_and_config_drift(tmp_path: Path) -> None:
    name = "alpha_strategy"
    _write_strategy_fixture(
        tmp_path,
        name=name,
        source=b"VALUE = 1\r\n",
        snapshot=b"VALUE = 1\n",
    )
    manifest = _write_fixture_manifest(
        tmp_path,
        [_entry(name, f"strategy_library/generated/{name}.py")],
    )
    publisher.publish(tmp_path)
    manifest_before = manifest.read_bytes()
    snapshot = tmp_path / "web" / "strategy_library" / name / "strategy.py"
    snapshot.write_bytes(b"VALUE = 2\n")
    config = snapshot.with_name("config.ini")
    config.write_bytes(b"[strategy]\nmodule = strategy.py\n[backtest]\nend_time = 20261231\n")

    with pytest.raises(publisher.PublicationError, match="snapshot content differs") as exc_info:
        publisher.check_publication(tmp_path)

    assert "config_sha256 drift" in str(exc_info.value)
    assert manifest.read_bytes() == manifest_before
    assert snapshot.read_bytes() == b"VALUE = 2\n"


def test_publish_preflights_every_entry_before_mutating_any_snapshot(tmp_path: Path) -> None:
    first = "alpha_strategy"
    second = "beta_strategy"
    _write_strategy_fixture(
        tmp_path,
        name=first,
        source=b"VALUE = 'new'\n",
        snapshot=b"VALUE = 'old'\n",
    )
    second_dir = tmp_path / "web" / "strategy_library" / second
    second_dir.mkdir(parents=True)
    (second_dir / "strategy.py").write_bytes(b"VALUE = 'untouched'\n")
    (second_dir / "config.ini").write_bytes(b"[strategy]\nmodule = strategy.py\n")
    entries = [
        _entry(first, f"strategy_library/generated/{first}.py"),
        _entry(second, f"strategy_library/generated/{second}.py"),
    ]
    manifest = _write_fixture_manifest(tmp_path, entries)
    first_snapshot = tmp_path / "web" / "strategy_library" / first / "strategy.py"
    manifest_before = manifest.read_bytes()

    with pytest.raises(publisher.PublicationError, match="canonical source for beta_strategy"):
        publisher.publish(tmp_path)

    assert first_snapshot.read_bytes() == b"VALUE = 'old'\n"
    assert manifest.read_bytes() == manifest_before


def test_publish_rolls_back_snapshot_when_manifest_replace_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    name = "alpha_strategy"
    _write_strategy_fixture(
        tmp_path,
        name=name,
        source=b"VALUE = 'new'\n",
        snapshot=b"VALUE = 'old'\n",
    )
    manifest = _write_fixture_manifest(
        tmp_path,
        [_entry(name, f"strategy_library/generated/{name}.py")],
    )
    snapshot = tmp_path / "web" / "strategy_library" / name / "strategy.py"
    snapshot_before = snapshot.read_bytes()
    manifest_before = manifest.read_bytes()
    real_replace = publisher.os.replace
    replace_calls = 0

    def _fail_manifest_replace_once(source: str | Path, destination: str | Path) -> None:
        nonlocal replace_calls
        replace_calls += 1
        if replace_calls == 2:
            raise OSError("injected manifest replacement failure")
        real_replace(source, destination)

    monkeypatch.setattr(publisher.os, "replace", _fail_manifest_replace_once)

    with pytest.raises(publisher.PublicationError, match="restored 1 applied file"):
        publisher.publish(tmp_path)

    assert snapshot.read_bytes() == snapshot_before
    assert manifest.read_bytes() == manifest_before
    assert list(tmp_path.rglob("*.tmp")) == []


def test_publish_rolls_back_all_updates_when_post_publish_check_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    name = "alpha_strategy"
    _write_strategy_fixture(
        tmp_path,
        name=name,
        source=b"VALUE = 'new'\n",
        snapshot=b"VALUE = 'old'\n",
    )
    manifest = _write_fixture_manifest(
        tmp_path,
        [_entry(name, f"strategy_library/generated/{name}.py")],
    )
    snapshot = tmp_path / "web" / "strategy_library" / name / "strategy.py"
    snapshot_before = snapshot.read_bytes()
    manifest_before = manifest.read_bytes()

    def _fail_check(_repo_root: Path) -> dict:
        raise publisher.PublicationError("injected post-publish verification failure")

    monkeypatch.setattr(publisher, "check_publication", _fail_check)

    with pytest.raises(publisher.PublicationError, match="restored 2 applied file"):
        publisher.publish(tmp_path)

    assert snapshot.read_bytes() == snapshot_before
    assert manifest.read_bytes() == manifest_before
    assert list(tmp_path.rglob("*.tmp")) == []


def test_check_rejects_declared_path_with_indirected_ancestor(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    name = "alpha_strategy"
    _write_strategy_fixture(
        tmp_path,
        name=name,
        source=b"VALUE = 1\n",
        snapshot=b"VALUE = 1\n",
    )
    _write_fixture_manifest(
        tmp_path,
        [_entry(name, f"strategy_library/generated/{name}.py")],
    )
    redirected_parent = tmp_path / "web" / "strategy_library" / name
    real_resolve = Path.resolve

    def _resolve_with_indirection(path: Path, *args, **kwargs) -> Path:
        resolved = real_resolve(path, *args, **kwargs)
        if path == redirected_parent:
            return tmp_path / "web" / "other_library" / name
        return resolved

    monkeypatch.setattr(Path, "resolve", _resolve_with_indirection)

    with pytest.raises(publisher.PublicationError, match="path indirection"):
        publisher.check_publication(tmp_path)


@pytest.mark.parametrize(
    "source",
    (
        "../outside.py",
        "strategy_library/generated/not_the_declared_name.py",
        "web/strategy_library/alpha_strategy/strategy.py",
    ),
)
def test_manifest_rejects_unsafe_or_noncanonical_source_ownership(
    tmp_path: Path,
    source: str,
) -> None:
    _write_fixture_manifest(tmp_path, [_entry("alpha_strategy", source)])

    with pytest.raises(publisher.PublicationError):
        publisher.load_manifest(tmp_path)
