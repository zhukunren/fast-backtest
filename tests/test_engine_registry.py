from __future__ import annotations

import json
import subprocess
import sys
from dataclasses import FrozenInstanceError, replace
from pathlib import Path

import pytest

from backtest.engines import ENGINE_IDS, ENGINE_REGISTRY, compose_engine
from backtest.engines.registry import EngineRegistration, build_engine_registry
from core.exceptions import DataValidationError

pytestmark = pytest.mark.unit
ROOT = Path(__file__).resolve().parents[1]


def test_builtin_engine_registry_is_frozen_complete_and_deterministic() -> None:
    assert ENGINE_IDS == ("legacy", "slot", "slot_broker", "broker", "fixed_rebalance", "target_weight")
    assert tuple(ENGINE_REGISTRY) == ENGINE_IDS
    assert [registration.engine_id for registration in ENGINE_REGISTRY.values()] == list(ENGINE_IDS)
    with pytest.raises(TypeError):
        ENGINE_REGISTRY["dynamic"] = ENGINE_REGISTRY["legacy"]  # type: ignore[index]
    with pytest.raises(FrozenInstanceError):
        ENGINE_REGISTRY["legacy"].api_version = 2  # type: ignore[misc]


def test_builtin_engine_capabilities_and_factory_identities_are_explicit() -> None:
    expected = {
        "legacy": (1, {"curve", "assess"}, "signal", "strategy", {"vectorized"}, True, "compose_legacy_preset"),
        "slot": (1, {"curve", "assess"}, "signal", "strategy", {"vectorized"}, True, "compose_slot_preset"),
        "slot_broker": (1, {"curve", "assess"}, "signal", "strategy", {"ledger"}, True, "compose_slot_broker_preset"),
        "broker": (1, {"curve", "assess"}, "signal", "strategy", {"ledger"}, True, "compose_broker_preset"),
        "fixed_rebalance": (
            1,
            {"curve"},
            "target_weight",
            "config",
            {"rebalance"},
            False,
            "compose_fixed_rebalance_preset",
        ),
        "target_weight": (
            1,
            {"curve", "assess"},
            "target_weight",
            "strategy",
            {"ledger"},
            True,
            "compose_target_weight_preset",
        ),
    }
    actual = {
        engine_id: (
            registration.api_version,
            set(registration.supported_modes),
            registration.decision_kind,
            registration.decision_source,
            set(registration.execution_kinds),
            registration.requires_strategy,
            registration.factory.__name__,
        )
        for engine_id, registration in ENGINE_REGISTRY.items()
    }
    assert actual == expected


def test_builtin_engine_factories_match_registration() -> None:
    assert [compose_engine(engine_id).engine_id for engine_id in ENGINE_IDS] == list(ENGINE_IDS)
    with pytest.raises(DataValidationError, match="unsupported portfolio engine"):
        compose_engine("dynamic_plugin")


def test_engine_registry_rejects_duplicates_normalization_and_capability_drift() -> None:
    legacy = ENGINE_REGISTRY["legacy"]
    fixed = ENGINE_REGISTRY["fixed_rebalance"]
    with pytest.raises(ValueError, match="duplicate engine id"):
        build_engine_registry((legacy, legacy))
    with pytest.raises(ValueError, match="must be normalized"):
        replace(legacy, engine_id=" Legacy ")
    with pytest.raises(ValueError, match="must be normalized"):
        replace(legacy, engine_id="external-package")
    with pytest.raises(ValueError, match="inconsistent capabilities"):
        replace(fixed, requires_strategy=True)
    with pytest.raises(ValueError, match="invalid supported modes"):
        replace(legacy, supported_modes=frozenset({"single"}))


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"api_version": True}, "invalid API version"),
        ({"api_version": 0}, "non-positive API version"),
        ({"factory": None}, "no callable factory"),
        ({"decision_kind": "orders"}, "invalid decision kind"),
        ({"decision_source": "callback"}, "invalid decision source"),
        ({"execution_kinds": frozenset()}, "invalid execution kinds"),
        ({"requires_strategy": 1}, "invalid requires_strategy flag"),
    ],
)
def test_engine_registration_rejects_invalid_field_contracts(changes: dict[str, object], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        replace(ENGINE_REGISTRY["legacy"], **changes)


def test_engine_registration_rejects_inconsistent_execution_capabilities() -> None:
    with pytest.raises(ValueError, match="inconsistent execution kinds"):
        replace(ENGINE_REGISTRY["fixed_rebalance"], execution_kinds=frozenset({"vectorized"}))
    with pytest.raises(ValueError, match="inconsistent capabilities"):
        replace(ENGINE_REGISTRY["legacy"], requires_strategy=False)
    with pytest.raises(ValueError, match="inconsistent capabilities"):
        replace(ENGINE_REGISTRY["legacy"], decision_source="config", requires_strategy=False)
    with pytest.raises(ValueError, match="inconsistent capabilities"):
        replace(ENGINE_REGISTRY["target_weight"], supported_modes=frozenset({"curve"}))
    with pytest.raises(ValueError, match="inconsistent execution kinds"):
        replace(ENGINE_REGISTRY["target_weight"], execution_kinds=frozenset({"rebalance"}))


def test_engine_registry_rejects_invalid_items_and_empty_input() -> None:
    with pytest.raises(ValueError, match="invalid registration"):
        build_engine_registry(("legacy",))  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="cannot be empty"):
        build_engine_registry(())


def test_compose_engine_rejects_factory_identity_mismatch(monkeypatch: pytest.MonkeyPatch) -> None:
    bad = EngineRegistration(
        engine_id="bad",
        api_version=1,
        factory=ENGINE_REGISTRY["legacy"].factory,
        supported_modes=frozenset({"curve"}),
        decision_kind="signal",
        execution_kinds=frozenset({"vectorized"}),
        requires_strategy=True,
        decision_source="strategy",
    )
    import backtest.engines.registry as registry_module

    monkeypatch.setattr(registry_module, "ENGINE_REGISTRY", {"bad": bad})
    monkeypatch.setattr(registry_module, "ENGINE_IDS", ("bad",))
    with pytest.raises(DataValidationError, match="factory identity mismatch"):
        registry_module.compose_engine("bad")


def test_engine_registry_import_is_quiet_and_keeps_optional_engines_lazy() -> None:
    script = """
import json
import sys
import backtest.engines.registry
print(json.dumps({
    'broker': 'backtest.engines.broker' in sys.modules,
    'rebalance': 'backtest.engines.rebalance' in sys.modules,
    'vectorized': 'backtest.engines.vectorized' in sys.modules,
    'target_weight': 'backtest.engines.target_weight' in sys.modules,
}))
"""
    completed = subprocess.run(
        [sys.executable, "-c", script], cwd=str(ROOT), capture_output=True, text=True, check=True
    )
    assert completed.stderr == ""
    assert json.loads(completed.stdout) == {
        "broker": False,
        "rebalance": False,
        "vectorized": False,
        "target_weight": False,
    }
