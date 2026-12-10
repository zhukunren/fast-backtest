from __future__ import annotations

import json
import subprocess
import sys
from dataclasses import FrozenInstanceError, replace
from pathlib import Path

import pytest

from backtest.engines import ENGINE_IDS, ENGINE_REGISTRY, compose_engine
from backtest.engines.contracts import ENGINE_DEFINITIONS
from backtest.engines.registry import EngineCatalog, EngineRegistration, build_engine_registry, default_engine_catalog
from core.enums import EngineId
from core.exceptions import DataValidationError

pytestmark = pytest.mark.unit
ROOT = Path(__file__).resolve().parents[2]


def test_builtin_engine_registry_is_frozen_complete_and_deterministic() -> None:
    catalog = default_engine_catalog()
    assert catalog is default_engine_catalog()
    assert catalog.registrations is ENGINE_REGISTRY
    assert set(ENGINE_IDS) == {engine_id.value for engine_id in EngineId}
    assert tuple(ENGINE_REGISTRY) == ENGINE_IDS
    assert tuple(ENGINE_DEFINITIONS) == ENGINE_IDS
    assert [registration.definition.engine_id for registration in ENGINE_REGISTRY.values()] == list(ENGINE_IDS)
    assert all(registration.definition is ENGINE_DEFINITIONS[name] for name, registration in ENGINE_REGISTRY.items())
    with pytest.raises(TypeError):
        ENGINE_REGISTRY["dynamic"] = ENGINE_REGISTRY["legacy"]  # type: ignore[index]
    with pytest.raises(FrozenInstanceError):
        ENGINE_REGISTRY["legacy"].definition.api_version = 2  # type: ignore[misc]


def test_builtin_engine_capabilities_and_factory_identities_are_explicit() -> None:
    expected = {
        "legacy": (1, {"curve", "assess"}, "signal", "strategy", {"vectorized"}, True, "compose_legacy_preset"),
        "slot": (1, {"curve", "assess"}, "signal", "strategy", {"vectorized"}, True, "compose_slot_preset"),
        "slot_broker": (
            1,
            {"curve", "assess"},
            "signal",
            "strategy",
            {"ledger", "vectorized"},
            True,
            "compose_slot_broker_preset",
        ),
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
            registration.definition.api_version,
            set(registration.definition.supported_modes),
            registration.definition.decision_kind,
            registration.definition.decision_source,
            set(registration.definition.execution_kinds),
            registration.definition.requires_strategy,
            registration.factory.__name__,
        )
        for engine_id, registration in ENGINE_REGISTRY.items()
        if engine_id in expected
    }
    assert actual == expected
    assert tuple(actual) == tuple(expected)


def test_factory_bindings_follow_definition_order_even_if_supplied_in_reverse() -> None:
    slot, legacy = ENGINE_REGISTRY["slot"], ENGINE_REGISTRY["legacy"]
    catalog = EngineCatalog.from_factories(
        (slot.definition, legacy.definition), (("legacy", legacy.factory), ("slot", slot.factory))
    )
    assert tuple(catalog.registrations) == ("slot", "legacy")
    assert catalog.resolve("slot", "curve").profile == slot.definition.profiles["curve"]
    assert [catalog.compose(key).engine_id for key in catalog.registrations] == ["slot", "legacy"]


@pytest.mark.parametrize(
    ("factory_ids", "message"),
    [
        ((), "missing.*legacy"),
        (("legacy", "broker"), "unexpected.*broker"),
        (("legacy", "legacy"), "duplicate.*legacy"),
    ],
)
def test_factory_bindings_reject_missing_extra_and_duplicate_ids(factory_ids, message) -> None:
    with pytest.raises(ValueError, match=message):
        EngineCatalog.from_factories(
            (ENGINE_DEFINITIONS["legacy"],), ((key, ENGINE_REGISTRY[key].factory) for key in factory_ids)
        )


def test_factory_bindings_reject_duplicate_definitions() -> None:
    legacy = ENGINE_REGISTRY["legacy"]
    with pytest.raises(ValueError, match="duplicate.*legacy"):
        EngineCatalog.from_factories((legacy.definition, legacy.definition), (("legacy", legacy.factory),))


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
        replace(legacy.definition, engine_id=" Legacy ")
    with pytest.raises(ValueError, match="must be normalized"):
        replace(legacy.definition, engine_id="external-package")
    with pytest.raises(ValueError, match="inconsistent capabilities"):
        replace(fixed.definition, decision_source="strategy")
    with pytest.raises(ValueError, match="invalid supported modes"):
        replace(legacy.definition, profiles={"single": legacy.definition.profiles["curve"]})


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"api_version": True}, "invalid API version"),
        ({"api_version": 0}, "non-positive API version"),
        ({"decision_kind": "orders"}, "invalid decision kind"),
        ({"decision_source": "callback"}, "invalid decision source"),
        ({"profiles": {}}, "invalid supported modes"),
        ({"profiles": {"curve": object()}}, "invalid execution profiles"),
        ({"profiles": {"curve": ENGINE_REGISTRY["legacy"].definition.profiles["assess"]}}, "inconsistent report modes"),
    ],
)
def test_engine_registration_rejects_invalid_field_contracts(changes: dict[str, object], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        replace(ENGINE_REGISTRY["legacy"].definition, **changes)


@pytest.mark.parametrize(
    ("changes", "message"),
    [({"factory": None}, "no callable factory"), ({"definition": None}, "requires an execution definition")],
)
def test_engine_registration_rejects_invalid_composition(changes, message):
    with pytest.raises(ValueError, match=message):
        replace(ENGINE_REGISTRY["legacy"], **changes)


def test_engine_registration_rejects_inconsistent_execution_capabilities() -> None:
    with pytest.raises(ValueError, match="inconsistent execution kinds"):
        replace(
            ENGINE_REGISTRY["fixed_rebalance"].definition,
            profiles={"curve": ENGINE_REGISTRY["legacy"].definition.profiles["curve"]},
        )
    with pytest.raises(ValueError, match="inconsistent capabilities"):
        replace(
            ENGINE_REGISTRY["legacy"].definition,
            profiles={
                "curve": ENGINE_REGISTRY["broker"].definition.profiles["curve"],
                "assess": ENGINE_REGISTRY["legacy"].definition.profiles["assess"],
            },
        )
    with pytest.raises(ValueError, match="inconsistent capabilities"):
        replace(ENGINE_REGISTRY["legacy"].definition, decision_source="config")
    with pytest.raises(ValueError, match="inconsistent capabilities"):
        replace(
            ENGINE_REGISTRY["target_weight"].definition,
            profiles={"curve": ENGINE_REGISTRY["target_weight"].definition.profiles["curve"]},
        )
    with pytest.raises(ValueError, match="inconsistent execution kinds"):
        replace(
            ENGINE_REGISTRY["target_weight"].definition,
            profiles={
                "curve": ENGINE_REGISTRY["fixed_rebalance"].definition.profiles["curve"],
                "assess": ENGINE_REGISTRY["target_weight"].definition.profiles["assess"],
            },
        )


def test_engine_registry_rejects_invalid_items_and_empty_input() -> None:
    with pytest.raises(ValueError, match="invalid registration"):
        build_engine_registry(("legacy",))  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="cannot be empty"):
        build_engine_registry(())


def test_compose_engine_rejects_factory_identity_mismatch() -> None:
    bad = EngineRegistration(
        definition=replace(ENGINE_DEFINITIONS["legacy"], engine_id="bad"), factory=ENGINE_REGISTRY["legacy"].factory
    )
    with pytest.raises(DataValidationError, match="factory identity mismatch"):
        compose_engine("bad", catalog=EngineCatalog((bad,)))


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
