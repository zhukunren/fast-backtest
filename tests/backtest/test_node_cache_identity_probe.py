"""Cache eligibility probes must preserve identity checks without hashing plain panels twice."""

from __future__ import annotations

import hashlib
import json
from types import SimpleNamespace

import pandas as pd
import pytest

from backtest.runners.batch_cache import build_node_cache_identity
from core.caching.plan_cache import ExecutionCache
from core.caching.source_node_cache import BoundSourceNodeCache, SourceNodeCache
from core.panel.identity import DataIdentityError, immutable_panel_data_identity, panel_data_identity
from core.panel.storage import PricePanel


def _config(root, path, source="parquet"):
    return SimpleNamespace(panel=SimpleNamespace(source=source, path=str(path)), paths=SimpleNamespace(repo_root=root))


def test_bound_source_cache_preserves_actual_input_identity_for_a_plain_panel(tmp_path, monkeypatch):
    calls = []

    def full_identity(cfg, *, verify_content):
        calls.append(verify_content)
        return {
            "manifest_consistent": True,
            "immutable_snapshot": False,
            "dataset_id": "d",
            "content_sha256": "c",
            "manifest_sha256": "m",
            "semantic_fingerprint": "s",
            "source_config_hash": "f",
        }

    monkeypatch.setattr("core.panel.identity.panel_data_identity", full_identity)
    path = tmp_path / "plain.parquet"
    path.touch()
    cfg = _config(tmp_path, path)
    args = {"panel": _panel(), "start_date": "20240102", "end_date": "20240103"}
    ordinary = SimpleNamespace(cfg=cfg, execution_cache=ExecutionCache())
    assert build_node_cache_identity(ordinary, **args) is None
    assert calls == []
    owner = SourceNodeCache(4096, owner="study", source_sha256="frozen-source")
    bound = SimpleNamespace(cfg=cfg, execution_cache=BoundSourceNodeCache(owner, {"owner": "study"}))
    result = build_node_cache_identity(bound, **args)
    assert result["snapshot_identity"]["cache_input_mode"] == "actual_input_fingerprints_v1"
    assert calls == [False]


def _panel():
    return PricePanel.from_frame(
        pd.DataFrame({"stock_code": ["A", "A"], "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"])})
    )


def _snapshot(root, dataset_id="a" * 64):
    root.mkdir()
    version = root / "versions" / dataset_id
    version.mkdir(parents=True)
    (version / "stock_daily.parquet").touch()
    (root / "current.json").write_text(
        json.dumps({"artifact_type": "panel_snapshot_current", "protocol_version": 1, "dataset_id": dataset_id}),
        encoding="utf-8",
    )
    return version


@pytest.mark.parametrize("kind", ["file", "missing", "directory", "mysql", "empty"])
def test_ineligible_probe_never_hashes_a_manifest(tmp_path, monkeypatch, kind):
    path = tmp_path / "panel.parquet"
    if kind == "file":
        path.touch()
    elif kind == "directory":
        path.mkdir()
    cfg = _config(tmp_path, "" if kind == "empty" else path.name, "mysql" if kind == "mysql" else "parquet")

    def forbidden(*_args, **_kwargs):
        raise AssertionError("Ineligible node-cache probe must not perform full identity construction")

    monkeypatch.setattr("core.panel.identity.panel_data_identity", forbidden)
    assert immutable_panel_data_identity(cfg) is None
    ctx = SimpleNamespace(cfg=cfg, execution_cache=ExecutionCache())
    assert build_node_cache_identity(ctx, panel=_panel(), start_date="20240102", end_date="20240103") is None


def test_eligible_snapshot_performs_full_identity_validation(tmp_path, monkeypatch):
    root = tmp_path / "snapshot"
    _snapshot(root)
    cfg = _config(tmp_path, root.name)
    identity = {
        "manifest_consistent": True,
        "immutable_snapshot": True,
        "dataset_id": "dataset",
        "content_sha256": "content",
        "manifest_sha256": "manifest",
        "semantic_fingerprint": "semantic",
        "source_config_hash": "source",
    }
    calls = []

    def full_identity(actual, *, verify_content):
        calls.append((actual, verify_content))
        return dict(identity)

    monkeypatch.setattr("core.panel.identity.panel_data_identity", full_identity)
    result = build_node_cache_identity(
        SimpleNamespace(cfg=cfg, execution_cache=ExecutionCache()),
        panel=_panel(),
        start_date="20240102",
        end_date="20240103",
    )
    assert result["snapshot_identity"]["dataset_id"] == "dataset"
    assert calls == [(cfg, False)]
    identity["manifest_consistent"] = False
    assert (
        build_node_cache_identity(
            SimpleNamespace(cfg=cfg, execution_cache=ExecutionCache()),
            panel=_panel(),
            start_date="20240102",
            end_date="20240103",
        )
        is None
    )
    assert len(calls) == 2


def test_bad_snapshot_pointer_disables_cache_without_bypassing_strict_identity(tmp_path):
    root = tmp_path / "snapshot"
    root.mkdir()
    (root / "current.json").write_text("{}", encoding="utf-8")
    cfg = _config(tmp_path, root)
    with pytest.raises(DataIdentityError, match="current pointer"):
        immutable_panel_data_identity(cfg)
    assert (
        build_node_cache_identity(
            SimpleNamespace(cfg=cfg, execution_cache=ExecutionCache()),
            panel=_panel(),
            start_date="20240102",
            end_date="20240103",
        )
        is None
    )
    with pytest.raises(DataIdentityError, match="current pointer"):
        panel_data_identity(cfg, verify_content=True)


def test_plain_panel_strict_validation_still_rejects_an_invalid_manifest(tmp_path):
    panel = tmp_path / "panel.parquet"
    panel.touch()
    panel.with_suffix(".manifest.json").write_text("{}", encoding="utf-8")
    cfg = _config(tmp_path, panel)
    assert immutable_panel_data_identity(cfg) is None
    with pytest.warns(RuntimeWarning, match="no object payload"):
        with pytest.raises(DataIdentityError, match="manifest"):
            panel_data_identity(cfg, verify_content=True)


def test_real_snapshot_manifest_is_revalidated_after_an_edit(tmp_path):
    from core.panel.identity import (
        canonical_manifest_hash,
        dataset_id_for_manifest,
        semantic_fingerprint,
        source_config_hash,
    )

    root = tmp_path / "snapshot"
    payload = {
        "schema_version": 3,
        "source_config": {"source": "test", "fields": ["close"]},
        "file_sha256": hashlib.sha256(b"").hexdigest(),
        "rows": 2,
    }
    payload["source_config_hash"] = source_config_hash(payload)
    payload["semantic_fingerprint"] = semantic_fingerprint(payload)
    payload["dataset_id"] = dataset_id_for_manifest(payload)
    payload["canonical_manifest_sha256"] = canonical_manifest_hash(payload)
    version = _snapshot(root, payload["dataset_id"])
    manifest = version / "stock_daily.manifest.json"
    manifest.write_text(json.dumps(payload), encoding="utf-8")
    ctx = SimpleNamespace(cfg=_config(tmp_path, root), execution_cache=ExecutionCache())
    first = build_node_cache_identity(ctx, panel=_panel(), start_date="20240102", end_date="20240103")
    assert first["snapshot_identity"]["manifest_sha256"] == payload["canonical_manifest_sha256"]
    payload["rows"] = 3
    manifest.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.warns(RuntimeWarning, match="manifest cannot provide stable identity"):
        assert build_node_cache_identity(ctx, panel=_panel(), start_date="20240102", end_date="20240103") is None
