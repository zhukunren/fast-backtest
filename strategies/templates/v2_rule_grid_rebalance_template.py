from __future__ import annotations

from dataclasses import replace

from engine_v2.rules import RuleProfileSpec, TemplateMetadata, build_cn_a_share_cash_v1_template


def build_rule_profile() -> RuleProfileSpec:
    base = build_cn_a_share_cash_v1_template()
    return replace(
        base,
        metadata=TemplateMetadata(
            template_id="user_v2_rule_grid_rebalance",
            template_version=1,
            name="User V2 Rule Grid Rebalance",
            description="Signal-driven grid entry, add, and reduce behavior",
            market_scope=base.metadata.market_scope,
            asset_scope=base.metadata.asset_scope,
            runtime_scope=base.metadata.runtime_scope,
            risk_level="medium",
            owner="user",
            approval_status="approved",
            approved_by="user",
            approval_note="local grid rebalance acceptance template",
            base_template=base.metadata.template_id,
            tags=("cn", "equity", "v2_rule_template", "grid_rebalance"),
        ),
        portfolio={
            **dict(base.portfolio),
            "policy": "grid_rebalance",
            "entry_mode": "grid_rebalance",
            "top_n": 4,
            "max_positions": 4,
            "add_position_mode": "grid",
            "max_add_count": 2,
            "add_sizing_mode": "fixed_pct",
            "reduce_mode": "grid",
            "rebalance_mode": "grid",
            "grid_step_pct": 0.05,
            "grid_add_pct": 0.25,
            "grid_reduce_pct": 0.25,
            "managed_exit_mode": "disabled",
            "hold_n_days": 0,
            "take_profit_pct": 0.0,
            "stop_loss_pct": 0.0,
        },
    )


__all__ = ["build_rule_profile"]
