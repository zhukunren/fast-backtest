"""Rule productization models for Engine V2."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping


@dataclass(frozen=True, slots=True)
class TemplateMetadata:
    template_id: str
    template_version: int
    name: str
    description: str
    market_scope: str
    asset_scope: str
    runtime_scope: str
    risk_level: str
    owner: str
    approval_status: str
    base_template: str | None = None
    tags: tuple[str, ...] = ()
    approved_by: str | None = None
    approval_note: str | None = None


@dataclass(frozen=True, slots=True)
class BrokerRuleProfile:
    """Concrete broker-rule payload compiled from rule templates or manual payloads."""

    commission_rate: float = 0.0
    min_commission: float = 0.0
    stamp_duty_rate: float = 0.0
    slippage_bps: float = 0.0
    lot_size: int = 1
    volume_limit_enabled: bool = True
    max_volume_fraction: float = 1.0
    max_margin_loan: float | None = None
    margin_interest_daily_rate: float | None = None
    intraday_credit_limit: float | None = None
    margin_buffer_ratio: float | None = None
    long_maintenance_margin_ratio: float | None = None
    short_maintenance_margin_ratio: float | None = None
    house_maintenance_margin_buffer_ratio: float | None = None
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def to_manifest(self) -> dict[str, Any]:
        return {
            "commission_rate": float(self.commission_rate),
            "min_commission": float(self.min_commission),
            "stamp_duty_rate": float(self.stamp_duty_rate),
            "slippage_bps": float(self.slippage_bps),
            "lot_size": int(self.lot_size),
            "volume_limit_enabled": bool(self.volume_limit_enabled),
            "max_volume_fraction": float(self.max_volume_fraction),
            "metadata_keys": sorted((str(key) for key in self.metadata), key=str.casefold),
        }


@dataclass(frozen=True, slots=True)
class RuleProfileSpec:
    metadata: TemplateMetadata
    market: Mapping[str, Any] = field(default_factory=dict)
    portfolio: Mapping[str, Any] = field(default_factory=dict)
    execution: Mapping[str, Any] = field(default_factory=dict)
    tradability: Mapping[str, Any] = field(default_factory=dict)
    fees_taxes: Mapping[str, Any] = field(default_factory=dict)
    settlement: Mapping[str, Any] = field(default_factory=dict)
    margin: Mapping[str, Any] = field(default_factory=dict)
    short_borrow: Mapping[str, Any] = field(default_factory=dict)
    order_controls: Mapping[str, Any] = field(default_factory=dict)
    liquidity: Mapping[str, Any] = field(default_factory=dict)
    observability: Mapping[str, Any] = field(default_factory=dict)
    compatibility: Mapping[str, Any] = field(default_factory=dict)

    def to_manifest(self) -> dict[str, Any]:
        return {
            "metadata": {
                "template_id": self.metadata.template_id,
                "template_version": self.metadata.template_version,
                "name": self.metadata.name,
                "description": self.metadata.description,
                "market_scope": self.metadata.market_scope,
                "asset_scope": self.metadata.asset_scope,
                "runtime_scope": self.metadata.runtime_scope,
                "risk_level": self.metadata.risk_level,
                "owner": self.metadata.owner,
                "approval_status": self.metadata.approval_status,
                "base_template": self.metadata.base_template,
                "approved_by": self.metadata.approved_by,
                "approval_note": self.metadata.approval_note,
                "tags": list(self.metadata.tags),
            },
            "market": dict(self.market),
            "portfolio": dict(self.portfolio),
            "execution": dict(self.execution),
            "tradability": dict(self.tradability),
            "fees_taxes": dict(self.fees_taxes),
            "settlement": dict(self.settlement),
            "margin": dict(self.margin),
            "short_borrow": dict(self.short_borrow),
            "order_controls": dict(self.order_controls),
            "liquidity": dict(self.liquidity),
            "observability": dict(self.observability),
            "compatibility": dict(self.compatibility),
        }


@dataclass(frozen=True, slots=True)
class CompiledRuleRuntimeBundle:
    """Explicit runtime-facing rule bundle consumed by production runtime surfaces."""

    portfolio_policy: Any
    broker_rule_profile: BrokerRuleProfile
    execution_policy: Any
    accounting_policy: Any
    tradability_guard: Any
    run_spec_overrides: Mapping[str, Any]
    observability_config: Mapping[str, Any]
    template_metadata: TemplateMetadata
    validation_summary: Mapping[str, Any]
    audit_manifest: Mapping[str, Any]


__all__ = [
    "BrokerRuleProfile",
    "CompiledRuleRuntimeBundle",
    "RuleProfileSpec",
    "TemplateMetadata",
]
