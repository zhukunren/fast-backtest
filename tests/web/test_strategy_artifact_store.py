import pytest

from web.domains.codex.requests.identity import CodexPrincipal
from web.strategies import artifact_store as store

ALICE = CodexPrincipal("alice")
BOB = CodexPrincipal("bob")


@pytest.fixture
def artifacts(monkeypatch, tmp_path):
    monkeypatch.setattr(store, "cache_root", lambda: tmp_path / "cache")
    return tmp_path


def _save(principal=ALICE, **kwargs):
    return store.save_user_strategy(
        principal,
        task_id=kwargs.pop("task_id", "task-1"),
        source=kwargs.pop("source", b"x = 1\n"),
        request={"run_mode": "curve"},
        description={"profile": {}},
        feedback={"qualified": True},
        **kwargs,
    )


def test_owned_source_never_becomes_a_trusted_library_and_retries_recover(artifacts):
    saved = _save()
    assert _save() == saved
    loaded = store.load_strategy_revision(ALICE, saved["strategy_id"])
    assert loaded["execution_origin"] == "isolated_user" and loaded["source"] == "x = 1\n"
    assert "owner_id" not in saved and "source" not in saved
    assert len(store.list_user_strategies(ALICE)) == 1
    assert store.list_user_strategies(BOB) == []
    with pytest.raises(FileNotFoundError):
        store.load_strategy_revision(BOB, saved["strategy_id"])


def test_editable_strategy_id_retains_immutable_revisions(artifacts):
    first = _save()
    second = _save(
        task_id="task-2", source=b"x = 2\n", strategy_id=first["strategy_id"], expected_revision=first["revision"]
    )
    assert second["strategy_id"] == first["strategy_id"] and second["revision"] != first["revision"]
    assert store.load_strategy_revision(ALICE, first["strategy_id"], first["revision"])["source"] == "x = 1\n"
    assert store.load_strategy_revision(ALICE, first["strategy_id"])["source"] == "x = 2\n"
    with pytest.raises(store.ArtifactUnavailable, match="revision_changed"):
        _save(task_id="task-3", strategy_id=first["strategy_id"], expected_revision=first["revision"])


@pytest.mark.parametrize("identifier", ["../operator", "strategy-../x", "C:/private", "strategy-" + "a" * 31])
def test_arbitrary_paths_are_not_artifact_references(artifacts, identifier):
    with pytest.raises(store.ArtifactUnavailable):
        store.load_strategy_revision(ALICE, identifier)


def test_source_tamper_and_owner_forgery_fail_closed(artifacts):
    saved = _save()
    location = store._path(ALICE, saved["strategy_id"]) / "revisions" / saved["revision"]
    (location / "strategy.py").write_bytes(b"x = 99\n")
    with pytest.raises(store.ArtifactUnavailable, match="source_changed"):
        store.load_strategy_revision(ALICE, saved["strategy_id"])


def test_linked_source_cannot_escape_artifact_storage(artifacts):
    saved = _save()
    location = store._path(ALICE, saved["strategy_id"]) / "revisions" / saved["revision"]
    source = location / "strategy.py"
    source.unlink()
    target = artifacts / "external.py"
    target.write_bytes(b"x = 1\n")
    try:
        source.symlink_to(target)
    except OSError as error:
        pytest.skip("host does not permit creating test symlinks: " + type(error).__name__)
    with pytest.raises(store.ArtifactUnavailable):
        store.load_strategy_revision(ALICE, saved["strategy_id"])


def test_concurrent_save_retries_publish_only_one_artifact(artifacts):
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max_workers=4) as pool:
        saved = list(pool.map(lambda _: _save(), range(4)))
    assert all(record == saved[0] for record in saved)
    assert len(store.list_user_strategies(ALICE)) == 1


@pytest.mark.parametrize("inside_deployment", [False, True])
def test_windows_directory_identity_survives_resolve_prefix_changes(artifacts, monkeypatch, inside_deployment):
    import os
    from pathlib import Path

    if os.name != "nt":
        pytest.skip("Windows extended path aliases")
    base = artifacts / "cache/user-strategies"
    base.mkdir(parents=True)
    original = Path.resolve

    def resolve_alias(path, *args, **kwargs):
        resolved = original(path, *args, **kwargs)
        if path == base and not str(resolved).startswith("\\\\?\\"):
            return Path("\\\\?\\" + str(resolved))
        return resolved

    monkeypatch.setattr(Path, "resolve", resolve_alias)
    if inside_deployment:
        monkeypatch.setattr(store, "ROOT", artifacts)
        with pytest.raises(store.ArtifactUnavailable, match="storage_invalid"):
            _save()
    else:
        saved = _save()
        assert store.load_strategy_revision(ALICE, saved["strategy_id"])["source"] == "x = 1\n"


def test_concurrent_revisions_cannot_both_replace_the_same_expected_revision(artifacts):
    from concurrent.futures import ThreadPoolExecutor

    first = _save()

    def update(number):
        try:
            return _save(
                task_id=f"task-{number}",
                source=f"x = {number}\n".encode(),
                strategy_id=first["strategy_id"],
                expected_revision=first["revision"],
            )
        except store.ArtifactUnavailable as exc:
            assert str(exc) == "strategy_revision_changed"
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(update, [2, 3]))
    assert sum(result is not None for result in results) == 1
    assert store.load_strategy_revision(ALICE, first["strategy_id"], first["revision"])["source"] == "x = 1\n"


def test_completed_continuation_updates_the_same_owned_strategy_id(artifacts, monkeypatch):
    import hashlib
    import json

    from web.domains.codex import service
    from web.domains.codex.sessions.saved_strategies import save_run_artifact

    monkeypatch.setenv("WEB_TASK_STATE_DB", str(artifacts / "tasks.sqlite3"))
    monkeypatch.setattr(service.runs, "paths", lambda _: (artifacts / "candidate.py", artifacts))
    first = _save()
    source = b"x = 2\n"
    digest = hashlib.sha256(source).hexdigest()
    (artifacts / "candidate.py").write_bytes(source)
    (artifacts / "strategy_description.json").write_text(json.dumps({"source": {"sha256": digest}}), encoding="utf-8")
    task_id = "codex-" + "e" * 32
    lease = service.runs.run_state(task_id).start_task(total=0, task_id=task_id)
    assert lease is not None
    lease.update_metadata(
        owner_id=ALICE.user_id,
        execution_backend="isolated_preview",
        request={"run_mode": "curve"},
        source_hash=digest,
        strategy_id=first["strategy_id"],
        strategy_revision=first["revision"],
    )
    service.runs.finish(lease, "qualified")
    second = save_run_artifact(task_id, principal=ALICE)
    assert second["strategy_id"] == first["strategy_id"] and second["revision"] != first["revision"]
    assert save_run_artifact(task_id, principal=ALICE) == second
    assert store.load_strategy_revision(ALICE, first["strategy_id"])["source"] == "x = 2\n"
    assert store.load_strategy_revision(ALICE, first["strategy_id"], first["revision"])["source"] == "x = 1\n"


@pytest.mark.parametrize("level", ["owner", "strategy", "revision"])
def test_real_directory_links_cannot_redirect_owned_storage(artifacts, level):
    import os
    import subprocess

    target = artifacts / "foreign"
    target.mkdir()
    marker = target / "private.txt"
    marker.write_text("private fixture", encoding="utf-8")
    strategy_id, revision = "strategy-" + "f" * 32, "revision-" + "f" * 32
    if level == "owner":
        link = store._root(ALICE)
    elif level == "strategy":
        link = store._root(ALICE) / strategy_id
    else:
        saved = _save()
        strategy_id = saved["strategy_id"]
        link = store._path(ALICE, strategy_id) / "revisions" / revision
    link.parent.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":

        def quote(path):
            return "'" + str(path).replace("'", "''") + "'"

        subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                f"New-Item -ItemType Junction -Path {quote(link)} -Target {quote(target)} -ErrorAction Stop | Out-Null",
            ],
            check=True,
            capture_output=True,
            timeout=15,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    else:
        link.symlink_to(target, target_is_directory=True)
    try:
        with pytest.raises(store.ArtifactUnavailable):
            store.load_strategy_revision(ALICE, strategy_id, revision)
    finally:
        # Remove only this link, never recurse into its resolved target.
        link.rmdir() if os.name == "nt" else link.unlink()
    assert marker.read_text(encoding="utf-8") == "private fixture"
