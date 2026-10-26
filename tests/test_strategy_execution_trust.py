import hashlib
import json
from types import SimpleNamespace

import pytest

from strategies.isolation.client import IsolationExecutionError
from web import strategy_execution_trust as trust


def test_deployment_trust_is_bound_to_actual_path_and_content():
    path = trust.ROOT / "strategy_library/builtin/offline_smoke.py"
    cfg = SimpleNamespace(strategy=SimpleNamespace(module=str(path)))
    with trust.strategy_execution_port(cfg) as arguments:
        assert arguments is None
    assert trust._trusted(path, "0" * 64) is False


@pytest.mark.parametrize("value", ["web.codex_service", "../private.py", "C:/private/strategy.py", "os"])
def test_private_or_arbitrary_server_paths_are_not_admitted_strategy_sources(value):
    with pytest.raises(IsolationExecutionError, match="not_admitted"):
        trust._source_path(value)


def test_renaming_a_source_does_not_register_deployment_trust(tmp_path):
    import hashlib

    source = (trust.ROOT / "strategy_library/builtin/offline_smoke.py").read_bytes()
    copied = tmp_path / "official-looking.py"
    copied.write_bytes(source)
    assert trust._trusted(copied, hashlib.sha256(source).hexdigest()) is False


def test_operator_registered_relocated_source_requires_unchanged_bytes(tmp_path, monkeypatch):
    source = tmp_path / "deployed.py"
    source.write_bytes(b"raise AssertionError('path validation must not execute source')\n")
    manifest = tmp_path / "deployment.json"
    entry = {"path": str(source), "sha256": hashlib.sha256(source.read_bytes()).hexdigest()}
    manifest.write_text(json.dumps({"version": 1, "trusted_sources": [entry]}), encoding="utf-8")
    monkeypatch.setenv("WEB_STRATEGY_DEPLOYMENT_MANIFEST", str(manifest))
    cfg = SimpleNamespace(strategy=SimpleNamespace(module=str(source)))
    with trust.strategy_execution_port(cfg) as arguments:
        assert arguments is None
    source.write_bytes(b"changed\n")
    with pytest.raises(IsolationExecutionError, match="not_admitted"):
        trust._source_path(str(source))
    with pytest.raises(IsolationExecutionError, match="not_admitted"):
        trust._source_path(str(tmp_path / "unregistered.py"))


def test_trusted_source_is_rechecked_after_the_session_finishes(tmp_path, monkeypatch):
    source = tmp_path / "deployed.py"
    source.write_bytes(b"raise AssertionError('must not execute during trust checks')\n")
    manifest = tmp_path / "deployment.json"
    manifest.write_text(
        json.dumps(
            {
                "version": 1,
                "trusted_sources": [{"path": str(source), "sha256": hashlib.sha256(source.read_bytes()).hexdigest()}],
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("WEB_STRATEGY_DEPLOYMENT_MANIFEST", str(manifest))
    cfg = SimpleNamespace(strategy=SimpleNamespace(module=str(source)))
    with pytest.raises(IsolationExecutionError, match="strategy_source_changed"):
        with trust.strategy_execution_port(cfg) as descriptor:
            assert descriptor is None
            source.write_bytes(b"changed during execution\n")


@pytest.mark.parametrize("engine,count", [("slot_broker", 1), ("target_weight", 2)])
def test_untrusted_descriptor_owns_separate_feature_and_decision_sessions(tmp_path, monkeypatch, engine, count):
    source = tmp_path / "web" / "strategy_library" / "user" / "strategy.py"
    source.parent.mkdir(parents=True)
    source.write_text("raise AssertionError('source is never imported in the host')", encoding="utf-8")
    monkeypatch.setattr(trust, "ROOT", tmp_path)
    manifest = tmp_path / "deployment.json"
    manifest.write_text(json.dumps({"version": 1, "trusted_sources": []}), encoding="utf-8")
    monkeypatch.setattr(trust, "MANIFEST", manifest)
    monkeypatch.delenv("WEB_STRATEGY_DEPLOYMENT_MANIFEST", raising=False)
    sessions, closed, descriptors = [], [], []

    class Session:
        def __init__(self, **kwargs):
            sessions.append(self)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            closed.append(self)

    def descriptor(**kwargs):
        assert kwargs["session"] is sessions[0]
        assert kwargs["decision_session"] is (sessions[1] if count == 2 else None)
        assert kwargs["source_path"] == source
        assert not closed
        result = SimpleNamespace(strategy=object())
        descriptors.append(result)
        return result

    monkeypatch.setattr(trust, "DockerStrategySession", Session)
    monkeypatch.setattr(trust, "isolated_descriptor", descriptor)
    cfg = SimpleNamespace(strategy=SimpleNamespace(module=str(source)), portfolio=SimpleNamespace(engine=engine))
    with trust.strategy_execution_port(cfg) as actual:
        assert actual is descriptors[0]
        assert len(sessions) == count
        assert closed == []
    assert closed == list(reversed(sessions))


@pytest.mark.parametrize(
    "record",
    [
        {"version": True, "trusted_sources": []},
        {"version": 1, "trusted_sources": [], "allow_any": True},
        {"version": 1, "trusted_sources": {}},
        {"version": 1, "trusted_sources": [{"path": "a.py", "sha256": "bad"}]},
        {"version": 1, "trusted_sources": [{"path": "a.py", "sha256": "0" * 64}] * 2},
    ],
)
def test_deployment_registry_rejects_ambiguous_or_unbounded_configuration(tmp_path, monkeypatch, record):
    manifest = tmp_path / "deployment.json"
    manifest.write_text(json.dumps(record), encoding="utf-8")
    monkeypatch.setenv("WEB_STRATEGY_DEPLOYMENT_MANIFEST", str(manifest))
    with pytest.raises(IsolationExecutionError, match="manifest_invalid"):
        trust._deployment_entries()
    manifest.write_bytes(b" " * 65537)
    with pytest.raises(IsolationExecutionError, match="manifest_invalid"):
        trust._deployment_entries()
    monkeypatch.setenv("WEB_STRATEGY_DEPLOYMENT_MANIFEST", "relative.json")
    with pytest.raises(IsolationExecutionError, match="manifest_invalid"):
        trust._deployment_entries()


@pytest.mark.external_evidence
def test_unknown_library_python_is_loaded_only_in_a_real_container(pytestconfig, monkeypatch, tmp_path):
    import hashlib
    import json

    image = pytestconfig.getoption("--strategy-sandbox-image")
    if not image:
        pytest.skip("requires real immutable sandbox image")
    root = tmp_path / "checkout"
    folder = root / "web/strategy_library/user"
    folder.mkdir(parents=True)
    source_path = folder / "strategy.py"
    source = (trust.ROOT / "strategy_library/builtin/offline_smoke.py").read_text(encoding="utf-8")
    source = "import os\nassert os.getuid() == 65534\n" + source.replace("from __future__ import annotations\n", "")
    source_path.write_text(source, encoding="utf-8", newline="\n")
    manifest = root / "deployment.json"
    manifest.write_text(json.dumps({"version": 1, "trusted_sources": []}), encoding="utf-8")
    monkeypatch.setattr(trust, "ROOT", root)
    monkeypatch.setattr(trust, "MANIFEST", manifest)
    monkeypatch.setenv("WEB_CODEX_SANDBOX_IMAGE", image)
    monkeypatch.setenv("WEB_BACKTEST_MEMORY_MB", "512")
    cfg = SimpleNamespace(
        strategy=SimpleNamespace(module=str(source_path)), portfolio=SimpleNamespace(engine="slot_broker")
    )
    with trust.strategy_execution_port(cfg) as arguments:
        descriptor = arguments
        assert descriptor.strategy.__class__.__module__ == "strategies.isolation.adapter"
        assert descriptor.strategy._isolated_source_sha256 == hashlib.sha256(source.encode()).hexdigest()
