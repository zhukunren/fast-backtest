"""Adapter entrypoints for Engine V2."""
from __future__ import annotations

from engine_v2.adapters.shadow import (
    ShadowAdapterRequest,
    ShadowAdapterResult,
    list_shadow_adapter_selectors,
    run_shadow_adapter,
)
from engine_v2.adapters.runtime import (
    ProductionBrokerRuleProfileContract,
    ProductionCalendarCorporateActionAdapterContract,
    ProductionIOAdapterContract,
    ProductionRuntimeConsumerOwnershipContract,
    ProductionRuntimeImplementationBoundaryContract,
    ProductionRuntimeSurfaceContract,
    RuntimeSurfaceContract,
    RuntimeAdapterRequest,
    RuntimeAdapterResult,
    describe_production_broker_rule_profile_contract,
    describe_production_calendar_corporate_action_adapter_contract,
    describe_production_io_adapter_contract,
    describe_production_runtime_consumer_ownership_contract,
    describe_production_runtime_implementation_boundary_contract,
    describe_production_runtime_surface_contract,
    describe_runtime_surface_contract,
    run_runtime_adapter,
)

__all__ = [
    "ProductionBrokerRuleProfileContract",
    "ProductionCalendarCorporateActionAdapterContract",
    "ProductionIOAdapterContract",
    "ProductionRuntimeConsumerOwnershipContract",
    "ProductionRuntimeImplementationBoundaryContract",
    "ProductionRuntimeSurfaceContract",
    "RuntimeAdapterRequest",
    "RuntimeAdapterResult",
    "RuntimeSurfaceContract",
    "ShadowAdapterRequest",
    "ShadowAdapterResult",
    "describe_production_broker_rule_profile_contract",
    "describe_production_calendar_corporate_action_adapter_contract",
    "describe_production_io_adapter_contract",
    "describe_production_runtime_consumer_ownership_contract",
    "describe_production_runtime_implementation_boundary_contract",
    "describe_production_runtime_surface_contract",
    "describe_runtime_surface_contract",
    "list_shadow_adapter_selectors",
    "run_runtime_adapter",
    "run_shadow_adapter",
]
