from __future__ import annotations

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

import core.frames.pit_identity as pit_identity
from core.frames.pit_identity import (
    PitIdentityError,
    canonical_pit_manifest_payload,
    pit_snapshot_from_root,
    pit_snapshot_identity,
    pit_snapshot_identity_from_config,
    stable_pit_snapshot_identity,
)
from core.frames.pit_quality import check_pit_dataset_frame
from data.pit_contract import (
    CorporateActionProvider,
    IndustryProvider,
    PITContractError,
    PITDataProvider,
    PITDatasetSpec,
    PitSnapshot,
    UniverseProvider,
    configured_pit_snapshot,
    frame_identity,
    join_pit_frame,
    json_safe,
    load_pit_snapshot,
    normalize_pit_keys,
    parse_pit_dates,
    validate_pit_frame,
)

pytestmark = pytest.mark.unit


def _spec(name: str = "universe", *, values: tuple[str, ...] = ("active",)) -> PITDatasetSpec:
    return PITDatasetSpec(name=name, value_columns=values)


def _frame(*, include_names: bool = False) -> pd.DataFrame:
    data: dict[str, object] = {
        "stock_code": ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BJ01.BJ"],
        "effective_from": ["2024-01-02", "2024-01-05", "2024-01-02", "2024-01-02"],
        "effective_to": ["2024-01-04", None, None, None],
        "available_at": ["2024-01-02", "2024-01-05", "2024-01-02", "2024-01-02"],
        "active": [True, False, "delisted", "true"],
    }
    if include_names:
        data["stock_name"] = ["Alpha", "Alpha", "Beta", "BJ Name"]
    return pd.DataFrame(data)


def _write_snapshot(
    root: Path,
    *,
    snapshot_id: str = "snapshot-001",
    version: str = "v1",
    nested: bool = False,
    manifest_name: str = "manifest.json",
) -> tuple[Path, dict[str, object]]:
    root.mkdir(parents=True)
    if nested:
        dataset_root = root / "versions" / snapshot_id
        dataset_root.mkdir(parents=True)
    else:
        dataset_root = root
    dataset = dataset_root / "universe.csv"
    dataset.write_text(
        "stock_code,effective_from,effective_to,available_at,active\nAAA.SZ,2024-01-01,,2024-01-01,1\n",
        encoding="utf-8",
    )
    file_hash = hashlib.sha256(dataset.read_bytes()).hexdigest()
    manifest: dict[str, object] = {
        "schema_version": 1,
        "snapshot_id": snapshot_id,
        "version": version,
        "created_at": "volatile",
        "datasets": {
            "universe": {
                "format": "csv",
                "path": dataset.name,
                "sha256": file_hash,
                "rows": 1,
                "key_columns": ["stock_code"],
                "value_columns": ["active"],
            }
        },
    }
    identity = pit_snapshot_identity(manifest)
    manifest["manifest_sha256"] = identity["manifest_sha256"]
    manifest["identity_hash"] = identity["identity_hash"]
    manifest_path = dataset_root / manifest_name
    manifest_path.write_text(json.dumps(manifest, sort_keys=True), encoding="utf-8")
    return manifest_path, manifest


def test_pit_identity_canonicalizes_aliases_and_volatile_values() -> None:
    payload = {
        "schema_version": 1,
        "id": "snapshot-001",
        "version_id": "v1",
        "path": "ignored",
        "provenance": {"created_at": "ignored"},
        "datasets": {
            "Universe": {"sha256": "a" * 64, "format": "CSV", "path": Path("universe.csv"), "tags": {"b", "a"}}
        },
    }

    canonical = canonical_pit_manifest_payload(payload)
    identity = pit_snapshot_identity(payload)

    assert canonical["snapshot_id"] == "snapshot-001"
    assert canonical["version"] == "v1"
    assert "path" not in canonical
    assert "provenance" not in canonical
    assert identity["universe_dataset"]["name"] == "Universe"
    stable = stable_pit_snapshot_identity({**identity, "manifest_path": "secret/path"})
    assert "manifest_path" not in stable
    assert stable["identity_hash"] == identity["identity_hash"]


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        (None, "object"),
        ({"schema_version": 2}, "unsupported"),
        ({"schema_version": 1, "datasets": {}}, "snapshot_id"),
        ({"schema_version": 1, "snapshot_id": "x"}, "version"),
        ({"schema_version": 1, "snapshot_id": "x", "version": "v1", "datasets": {}}, "non-empty"),
    ],
)
def test_pit_manifest_validation_fails_closed(payload: object, message: str) -> None:
    with pytest.raises(PitIdentityError, match=message):
        canonical_pit_manifest_payload(payload)  # type: ignore[arg-type]


def test_pit_identity_rejects_invalid_dataset_entries_and_declared_hashes() -> None:
    base = {"schema_version": 1, "snapshot_id": "x", "version": "v1", "datasets": {}}
    invalid_entry = {**base, "datasets": {"universe": []}}
    with pytest.raises(PitIdentityError, match="dataset entry"):
        pit_snapshot_identity(invalid_entry)

    missing_hash = {**base, "datasets": {"universe": {"path": "x.csv"}}}
    with pytest.raises(PitIdentityError, match="sha256"):
        pit_snapshot_identity(missing_hash)

    valid = {**base, "datasets": {"universe": {"sha256": "a" * 64}}}
    declared = {**valid, "identity_hash": "b" * 64}
    with pytest.raises(PitIdentityError, match="identity_hash"):
        pit_snapshot_identity(declared)
    manifest_hash = {**valid, "manifest_sha256": "b" * 64}
    with pytest.raises(PitIdentityError, match="manifest_sha256"):
        pit_snapshot_identity(manifest_hash)


def test_pit_snapshot_root_pointer_and_version_resolution(tmp_path: Path) -> None:
    manifest_path, manifest = _write_snapshot(tmp_path / "root", nested=True)
    identity = pit_snapshot_identity(manifest)
    root = manifest_path.parents[2]
    (root / "current.json").write_text(
        json.dumps(
            {
                "snapshot_id": "snapshot-001",
                "manifest_path": "versions/snapshot-001/manifest.json",
                "manifest_sha256": identity["manifest_sha256"],
            }
        ),
        encoding="utf-8",
    )

    loaded = pit_snapshot_from_root(root, expected_version="v1", verify_content=True)
    assert loaded["snapshot_id"] == "snapshot-001"
    assert loaded["content_verified"] is True

    with pytest.raises(PitIdentityError, match="version mismatch"):
        pit_snapshot_from_root(root, expected_version="v2")
    with pytest.raises(PitIdentityError, match="version is missing"):
        pit_snapshot_from_root(root, snapshot_id="other")
    (root / "current.json").write_text(
        json.dumps({"manifest_path": "versions/snapshot-001/manifest.json", "manifest_sha256": "0" * 64}),
        encoding="utf-8",
    )
    with pytest.raises(PitIdentityError, match="pointer manifest"):
        pit_snapshot_from_root(root)


@pytest.mark.parametrize("pointer_valid", [True, False])
def test_explicit_pit_version_is_independent_of_current_pointer(tmp_path: Path, pointer_valid: bool) -> None:
    old_path, old = _write_snapshot(tmp_path / "root", snapshot_id="old", nested=True)
    new_path, new = _write_snapshot(tmp_path / "new", snapshot_id="new")
    root = old_path.parents[2]
    new_path.parent.rename(root / "versions/new")
    pointer = {
        "snapshot_id": "new",
        "manifest_path": "versions/new/manifest.json",
        "manifest_sha256": pit_snapshot_identity(new)["manifest_sha256"],
    }
    (root / "current.json").write_text(json.dumps(pointer) if pointer_valid else "broken pointer")
    before = (root / "current.json").read_bytes()
    loaded = pit_snapshot_from_root(root, snapshot_id="old", expected_version="v1", verify_content=True)
    assert loaded["identity_hash"] == pit_snapshot_identity(old)["identity_hash"]
    assert loaded["manifest_path"] == str(old_path)
    assert (root / "current.json").read_bytes() == before
    assert pit_snapshot_from_root(old_path.parent, snapshot_id="old")["snapshot_id"] == "old"
    with pytest.raises(PitIdentityError, match="id mismatch"):
        pit_snapshot_from_root(old_path.parent, snapshot_id="wrong")
    (old_path.parent / "universe.csv").write_text("tampered")
    with pytest.raises(PitIdentityError, match="hash mismatch"):
        pit_snapshot_from_root(root, snapshot_id="old", verify_content=True)


@pytest.mark.parametrize(
    ("root_factory", "message"),
    [(lambda path: path / "missing", "does not exist"), (lambda path: path / "empty", "manifest is missing")],
)
def test_pit_snapshot_root_requires_manifest(tmp_path: Path, root_factory, message: str) -> None:
    root = root_factory(tmp_path)
    if root.name == "empty":
        root.mkdir()
    with pytest.raises(PitIdentityError, match=message):
        pit_snapshot_from_root(root)


def test_pit_snapshot_root_covers_invalid_manifest_alias_and_missing_files(tmp_path: Path) -> None:
    root = tmp_path / "invalid"
    root.mkdir()
    manifest = root / "manifest.json"
    manifest.write_text("{", encoding="utf-8")
    with pytest.raises(PitIdentityError, match="manifest is invalid"):
        pit_snapshot_from_root(manifest)
    manifest.write_text("[]", encoding="utf-8")
    with pytest.raises(PitIdentityError, match="must be an object"):
        pit_snapshot_from_root(manifest)

    missing_root = tmp_path / "missing-version"
    _write_snapshot(missing_root, nested=True)
    with pytest.raises(PitIdentityError, match="version is missing"):
        pit_snapshot_from_root(missing_root, snapshot_id="does-not-exist")

    alias_root = tmp_path / "alias"
    alias_path, _ = _write_snapshot(alias_root, manifest_name="pit_manifest.json")
    assert pit_snapshot_from_root(alias_root)["manifest_path"] == str(alias_path)
    alias_path.unlink()
    with pytest.raises(PitIdentityError, match="manifest is missing"):
        pit_snapshot_from_root(alias_root)

    missing_path, _ = _write_snapshot(tmp_path / "missing-file")
    missing_path.with_name("universe.csv").unlink()
    with pytest.raises(PitIdentityError, match="file is missing"):
        pit_snapshot_from_root(missing_path)


def test_pit_snapshot_root_rejects_invalid_pointer_and_unsafe_dataset_paths(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    (root / "current.json").write_text("[1]", encoding="utf-8")
    with pytest.raises(PitIdentityError, match="pointer must be an object"):
        pit_snapshot_from_root(root)
    (root / "current.json").write_text("{", encoding="utf-8")
    with pytest.raises(PitIdentityError, match="pointer is invalid"):
        pit_snapshot_from_root(root)

    manifest_path, manifest = _write_snapshot(root / "valid")
    broken = dict(manifest)
    broken["datasets"] = {"universe": {**manifest["datasets"]["universe"], "path": ""}}  # type: ignore[index]
    broken.pop("manifest_sha256", None)
    broken.pop("identity_hash", None)
    manifest_path.write_text(json.dumps(broken), encoding="utf-8")
    with pytest.raises(PitIdentityError, match="path is missing"):
        pit_snapshot_from_root(manifest_path)


def test_pit_identity_from_config_supports_mapping_nested_and_environment(tmp_path: Path, monkeypatch) -> None:
    manifest_path, _ = _write_snapshot(tmp_path / "pit", nested=True)
    root = manifest_path.parents[2]

    configured = pit_snapshot_identity_from_config(
        {"pit_snapshot_root": str(root), "pit_snapshot_id": "snapshot-001", "pit_snapshot_version": "v1"}
    )
    assert configured and configured["version"] == "v1"

    nested = SimpleNamespace(
        pit=SimpleNamespace(pit_snapshot_root="pit", pit_snapshot_id="snapshot-001", pit_snapshot_version="v1"),
        paths=SimpleNamespace(repo_root=tmp_path),
    )
    assert pit_snapshot_identity_from_config(nested)["snapshot_id"] == "snapshot-001"

    monkeypatch.setenv("PIT_SNAPSHOT_ROOT", str(root))
    monkeypatch.setenv("PIT_SNAPSHOT_ID", "snapshot-001")
    monkeypatch.setenv("PIT_SNAPSHOT_VERSION", "v1")
    assert pit_snapshot_identity_from_config(None)["snapshot_id"] == "snapshot-001"
    monkeypatch.delenv("PIT_SNAPSHOT_ROOT")
    monkeypatch.delenv("PIT_SNAPSHOT_ID")
    monkeypatch.delenv("PIT_SNAPSHOT_VERSION")
    assert pit_snapshot_identity_from_config(SimpleNamespace()) is None
    with pytest.raises(PitIdentityError, match="requires an explicit"):
        pit_snapshot_identity_from_config({"pit_snapshot_version": "v2"})

    _write_snapshot(tmp_path / "fallback")
    fallback = SimpleNamespace(pit_snapshot_root="pit", repo_root=tmp_path)
    fallback.pit_snapshot_root = "fallback"
    assert pit_snapshot_identity_from_config(fallback)["snapshot_id"] == "snapshot-001"


def test_stable_identity_and_private_safe_helpers_cover_non_json_values() -> None:
    stable = stable_pit_snapshot_identity(
        {"schema": 1, "datasets": {"x": {"path": Path("x.csv"), "values": {"b", "a"}}}}
    )
    assert stable["datasets"]["x"]["path"] == "x.csv"
    assert pit_identity._stable_hash({"a": 1}) == pit_identity._stable_hash({"a": 1})
    assert pit_identity._safe_child(Path("."), "child.txt", label="dataset").name == "child.txt"
    with pytest.raises(PitIdentityError, match="relative"):
        pit_identity._safe_child(Path("."), str(Path.cwd()), label="dataset")
    with pytest.raises(PitIdentityError, match="escapes"):
        pit_identity._safe_child(Path("."), "../outside.csv", label="dataset")
    with pytest.raises(PitIdentityError, match="must be an object"):
        stable_pit_snapshot_identity([])  # type: ignore[arg-type]


def test_pit_dates_use_the_local_trading_calendar() -> None:
    dates = parse_pit_dates(
        pd.Series([20250516, 20250516.0, "2025-05-16T01:00:00+08:00", "2025-05-15T17:00:00Z", "2025-05-16 23:00"]),
        source="fixture",
        column="available_at",
        allow_missing=False,
    )
    assert dates.tolist() == [pd.Timestamp("2025-05-16")] * 5
    with pytest.raises(PITContractError, match="invalid dates"):
        parse_pit_dates(pd.Series([1_747_353_600]), source="fixture", column="available_at", allow_missing=False)


def test_pit_primitives_cover_spec_date_key_and_json_edges() -> None:
    with pytest.raises(PITContractError, match="mapping"):
        PITDatasetSpec.from_value("bad")  # type: ignore[arg-type]
    with pytest.raises(PITContractError, match="name"):
        PITDatasetSpec.from_value({})
    with pytest.raises(PITContractError, match="duplicate"):
        PITDatasetSpec.from_value({"name": "x", "key_columns": ["stock_code", "Stock_Code"]})
    with pytest.raises(PITContractError, match="overlap"):
        PITDatasetSpec.from_value({"name": "x", "value_columns": ["stock_code"]})
    with pytest.raises(PITContractError, match="must be bool"):
        PITDatasetSpec.from_value({"name": "x", "required": "yes"})

    with pytest.raises(PITContractError, match="invalid dates"):
        parse_pit_dates(pd.Series(["not-a-date"]), source="x", column="date", allow_missing=False)
    with pytest.raises(PITContractError, match="missing dates"):
        parse_pit_dates(pd.Series([None]), source="x", column="date", allow_missing=False)
    with pytest.raises(PITContractError, match="null PIT keys"):
        normalize_pit_keys(pd.Series([None]), column="stock_code", source="x")
    with pytest.raises(PITContractError, match="empty PIT keys"):
        normalize_pit_keys(pd.Series(["  "]), column="name", source="x")

    assert json_safe({"when": pd.Timestamp("2024-01-01"), "missing": pd.NA})["missing"] is None
    assert frame_identity(_frame(), _spec())["rows"] == 4


def test_validate_pit_frame_handles_optional_empty_and_unsorted_cases() -> None:
    optional = PITDatasetSpec(name="optional", required=False)
    empty = validate_pit_frame(
        pd.DataFrame(columns=["stock_code", "effective_from", "effective_to", "available_at"]), optional
    )
    assert empty.empty
    with pytest.raises(PITContractError, match="required PIT dataset is empty"):
        validate_pit_frame(
            pd.DataFrame(columns=["stock_code", "active", "effective_from", "effective_to", "available_at"]), _spec()
        )
    with pytest.raises(PITContractError, match="pandas.DataFrame"):
        validate_pit_frame([], _spec())  # type: ignore[arg-type]
    with pytest.raises(PITContractError, match="missing PIT columns"):
        validate_pit_frame(pd.DataFrame({"stock_code": ["A"]}), _spec())
    with pytest.raises(PITContractError, match="available_at must"):
        validate_pit_frame(_frame().assign(trade_date="2024-01-01"), _spec())


def test_pit_data_quality_reports_empty_missing_future_and_unsorted_frames() -> None:
    empty = check_pit_dataset_frame([], source="empty")
    assert {issue.code for issue in empty.issues} == {"empty_frame"}
    missing = check_pit_dataset_frame(pd.DataFrame({"stock_code": ["A"]}), source="missing")
    assert "missing_pit_dataset_columns" in {issue.code for issue in missing.issues}

    bad = _frame().iloc[[2, 0, 1]].copy()
    bad.loc[0, "available_at"] = "2024-01-06"
    bad.loc[1, "effective_to"] = "2024-01-01"
    bad = bad.assign(trade_date="2024-01-02")
    report = check_pit_dataset_frame(bad, source="bad", trade_date_col="trade_date")
    codes = {issue.code for issue in report.issues}
    assert {"invalid_effective_interval", "future_available_at", "pit_rows_not_sorted"} <= codes


def test_pit_data_quality_reports_invalid_dates_duplicate_keys_and_missing_reference() -> None:
    frame = _frame().iloc[[0]].copy()
    frame.loc[0, "effective_from"] = "bad-date"
    frame.loc[0, "effective_to"] = "bad-date"
    frame.loc[0, "available_at"] = "bad-date"
    report = check_pit_dataset_frame(frame, source="invalid")
    codes = {issue.code for issue in report.issues}
    assert {
        "invalid_effective_from",
        "missing_effective_from",
        "invalid_effective_to",
        "invalid_available_at",
        "missing_available_at",
    } <= codes

    duplicate = pd.concat([_frame().iloc[[0]], _frame().iloc[[0]]], ignore_index=True)
    duplicate_report = check_pit_dataset_frame(duplicate, source="duplicate")
    assert "duplicate_pit_key" in {issue.code for issue in duplicate_report.issues}
    missing_reference = check_pit_dataset_frame(_frame().iloc[[0]], source="reference", trade_date_col="trade_date")
    assert "missing_trade_date_reference" in {issue.code for issue in missing_reference.issues}

    null_key = check_pit_dataset_frame(_frame().iloc[[0]].assign(stock_code=""), source="null-key")
    assert "null_pit_key" in {issue.code for issue in null_key.issues}
    named = _frame().iloc[[0]].assign(name="Alpha").drop(columns="stock_code")
    named_report = check_pit_dataset_frame(named, source="named", key_columns=("name",), trade_date_col="trade_date")
    assert named_report.dataset_type == "pit_dataset"
    valid_reference = check_pit_dataset_frame(
        _frame().iloc[[0]].assign(trade_date="2024-01-02"), source="valid-reference", trade_date_col="trade_date"
    )
    assert not valid_reference.issues


def test_pit_providers_cover_filters_optional_records_and_projection_edges() -> None:
    provider = UniverseProvider(_frame(include_names=True), spec=_spec())
    assert provider.candidate_codes(prefixes=("AAA", "BJ")) == ("AAA.SZ", "BJ01.BJ")
    assert provider.resolve("2024-01-04", exclude_st=True).stock_codes == ("AAA.SZ", "BJ01.BJ")
    assert provider.candidate_codes(stock_codes=("aaa.sz",), prefixes=("AAA",)) == ("AAA.SZ",)
    assert provider.resolve("2024-01-04", stock_codes=("BBB.SZ",)).stock_codes == ()
    resolution = provider.resolve("2024-01-04")
    assert resolution.to_dict()["stock_count"] == len(resolution.stock_codes)
    assert provider.frame_as_of("2024-01-04")["stock_code"].tolist() == ["AAA.SZ", "BJ01.BJ"]
    with pytest.raises(PITContractError, match="expected"):
        provider.record_as_of("2024-01-04", key=("AAA.SZ", "extra"))

    no_member = _frame().drop(columns="active")
    plain = UniverseProvider(no_member, spec=PITDatasetSpec(name="plain", value_columns=()))
    assert plain.resolve("2024-01-04").stock_codes == ("AAA.SZ", "BBB.SZ", "BJ01.BJ")

    industry_frame = _frame().drop(columns="active").assign(industry=["tech", "bank", "finance", "other"])
    industry = IndustryProvider(industry_frame, spec=_spec("industry", values=("industry",)))
    assert industry.resolve("2024-01-04", stock_codes=("AAA.SZ",)) == {"AAA.SZ": "tech"}
    with pytest.raises(PITContractError, match="missing stocks"):
        industry.resolve("2024-01-04", stock_codes=("MISSING.SZ",))
    with pytest.raises(PITContractError, match="missing"):
        IndustryProvider(_frame(), spec=_spec("industry")).resolve("2024-01-04")

    actions = _frame().drop(columns="active").assign(action=["split", "dividend", "merge", "other"])
    corporate = CorporateActionProvider(actions, spec=_spec("corporate_actions", values=("action",)))
    assert len(corporate.events_as_of("2024-01-05", stock_code="aaa.sz")) == 2
    assert len(corporate.events_as_of("2024-01-05")) == 4


def test_pit_join_optional_missing_rows_and_validation_edges() -> None:
    optional_spec = PITDatasetSpec(name="optional", value_columns=("active",), required=False)
    provider = PITDataProvider(_frame().iloc[[0]], spec=optional_spec)
    panel = pd.DataFrame(
        {
            "trade_date": ["2024-01-02", "2024-01-02"],
            "stock_code": ["AAA.SZ", "MISSING.SZ"],
            "open": [1.0, 2.0],
            "high": [1.0, 2.0],
            "low": [1.0, 2.0],
            "close": [1.0, 2.0],
            "volume": [1.0, 2.0],
        }
    )
    joined = provider.join_panel(panel, available_at_output_col="available_at")
    assert pd.isna(joined.loc[1, "active"])
    assert pd.isna(joined.loc[1, "available_at"])
    with pytest.raises(PITContractError, match="pandas.DataFrame"):
        provider.join_panel([])  # type: ignore[arg-type]
    with pytest.raises(PITContractError, match="missing columns"):
        provider.join_panel(panel.drop(columns="trade_date"))
    with pytest.raises(PITContractError, match="already exist"):
        provider.join_panel(panel.assign(active=True))


def _manual_snapshot(root: Path, entries: dict[str, dict[str, object]]) -> PitSnapshot:
    return PitSnapshot(
        root,
        identity={"identity_hash": "a" * 64},
        manifest={"datasets": entries},
        dataset_paths={name: str(root / str(entry["path"])) for name, entry in entries.items()},
        verified=False,
    )


def test_pit_snapshot_load_and_provider_wrappers_cover_success_paths(tmp_path: Path) -> None:
    manifest_path, manifest = _write_snapshot(tmp_path / "snapshot")
    snapshot = PitSnapshot.open(manifest_path, verify_content=True)
    assert snapshot.load_dataset("universe")["stock_code"].tolist() == ["AAA.SZ"]
    assert snapshot.load_dataset("universe", spec=_spec()).shape[0] == 1
    assert snapshot.provider("universe").record_as_of("2024-01-01", key="AAA.SZ") is not None
    assert snapshot.universe_provider().candidate_codes() == ("AAA.SZ",)
    with pytest.raises(PITContractError, match="does not declare"):
        snapshot.dataset_entry("missing")

    loaded = load_pit_snapshot(manifest_path, verify_content=True)
    assert loaded.verified is True
    cfg = SimpleNamespace(
        panel=SimpleNamespace(
            pit_snapshot_root=str(manifest_path), pit_snapshot_id="snapshot-001", pit_snapshot_version="v1"
        )
    )
    configured = configured_pit_snapshot(cfg)
    assert configured is not None and configured.identity["snapshot_id"] == "snapshot-001"
    panel = pd.DataFrame(
        {
            "trade_date": ["2024-01-01"],
            "stock_code": ["AAA.SZ"],
            "open": [1.0],
            "high": [1.0],
            "low": [1.0],
            "close": [1.0],
            "volume": [1.0],
        }
    )
    joined = join_pit_frame(panel, pd.read_csv(tmp_path / "snapshot" / "universe.csv"), spec=_spec())
    assert joined["active"].tolist() == [1]
    assert manifest["snapshot_id"] == "snapshot-001"


def test_pit_snapshot_load_dataset_rejects_missing_entry_paths_rows_columns_and_formats(tmp_path: Path) -> None:
    root = tmp_path / "datasets"
    root.mkdir()
    dataset = root / "data.csv"
    dataset.write_text(
        "stock_code,effective_from,effective_to,available_at,active\nAAA.SZ,2024-01-01,,2024-01-01,1\n",
        encoding="utf-8",
    )
    entry = {
        "format": "csv",
        "path": dataset.name,
        "rows": 1,
        "columns": ["stock_code", "effective_from", "effective_to", "available_at", "active"],
    }
    snapshot = _manual_snapshot(root, {"universe": entry})
    assert snapshot.dataset_entry("universe")["format"] == "csv"

    with pytest.raises(PITContractError, match="PIT snapshot has no resolved path"):
        PitSnapshot(
            root, identity={}, manifest={"datasets": {"universe": entry}}, dataset_paths={}, verified=False
        ).load_dataset("universe")
    with pytest.raises(PITContractError, match="row count mismatch"):
        _manual_snapshot(root, {"universe": {**entry, "rows": 2}}).load_dataset("universe")
    with pytest.raises(PITContractError, match="columns missing"):
        _manual_snapshot(root, {"universe": {**entry, "columns": ["missing"]}}).load_dataset("universe")
    unsupported_path = root / "data.bin"
    unsupported_path.write_text(dataset.read_text(encoding="utf-8"), encoding="utf-8")
    with pytest.raises(PITContractError, match="unsupported"):
        _manual_snapshot(root, {"universe": {**entry, "path": unsupported_path.name, "format": "json"}}).load_dataset(
            "universe"
        )
    missing_manifest, _ = _write_snapshot(tmp_path / "missing-manifest-file")
    missing_manifest.with_name("universe.csv").unlink()
    with pytest.raises(PitIdentityError, match="file is missing"):
        pit_snapshot_from_root(missing_manifest)


def test_pit_snapshot_reference_inputs_validate_dates_duplicates_and_selection(tmp_path: Path) -> None:
    root = tmp_path / "reference"
    root.mkdir()
    universe = root / "universe.csv"
    universe.write_text(
        "stock_code,effective_from,effective_to,available_at,active\nAAA.SZ,2024-01-01,,2024-01-01,1\n",
        encoding="utf-8",
    )
    reference = root / "benchmark.csv"
    reference.write_text(
        "trade_date,available_at,value\n2024-01-02,2024-01-01,1.0\n2024-01-01,2024-01-01,0.9\n", encoding="utf-8"
    )
    entries = {
        "universe": {"format": "csv", "path": universe.name},
        "benchmark": {"format": "csv", "path": reference.name},
    }
    snapshot = _manual_snapshot(root, entries)
    loaded = snapshot.load_reference_dataset("benchmark", fields=("value", ""))
    assert loaded["trade_date"].tolist() == list(pd.to_datetime(["2024-01-01", "2024-01-02"]))

    auxiliary = SimpleNamespace(dataset="universe", to_dict=lambda: _spec().to_dict())
    series = SimpleNamespace(symbol="benchmark", name="benchmark", fields=("value",))
    inputs = snapshot.strategy_data_inputs(SimpleNamespace(auxiliary_data=(auxiliary,), reference_series=(series,)))
    assert list(inputs["auxiliary"]) == ["universe"]
    assert list(inputs["references"]) == ["BENCHMARK"]
    with pytest.raises(PITContractError, match="not supplied"):
        snapshot.strategy_data_inputs(
            SimpleNamespace(
                auxiliary_data=(),
                reference_series=(SimpleNamespace(symbol="missing", name="missing", fields=("value",)),),
            )
        )

    bad_missing = _manual_snapshot(root, {"benchmark": {"format": "csv", "path": reference.name}})
    with pytest.raises(PITContractError, match="missing columns"):
        bad_missing.load_reference_dataset("benchmark", fields=("not_value",))
    reference.write_text("trade_date,available_at,value\nnot-date,2024-01-01,1.0\n", encoding="utf-8")
    with pytest.raises(PITContractError, match="invalid dates"):
        bad_missing.load_reference_dataset("benchmark", fields=("value",))
    reference.write_text("trade_date,available_at,value\n2024-01-01,2024-01-02,1.0\n", encoding="utf-8")
    with pytest.raises(PITContractError, match="available_at"):
        bad_missing.load_reference_dataset("benchmark", fields=("value",))
    reference.write_text(
        "trade_date,available_at,value\n2024-01-01,2024-01-01,1.0\n2024-01-01,2024-01-01,1.0\n", encoding="utf-8"
    )
    with pytest.raises(PITContractError, match="duplicate"):
        bad_missing.load_reference_dataset("benchmark", fields=("value",))
