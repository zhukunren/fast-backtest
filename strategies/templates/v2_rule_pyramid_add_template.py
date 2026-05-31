from __future__ import annotations

from dataclasses import replace

from engine_v2.rules import RuleProfileSpec, TemplateMetadata, build_cn_a_share_cash_v1_template


def build_rule_profile() -> RuleProfileSpec:
    base = build_cn_a_share_cash_v1_template()
    return replace(
        base,
        metadata=TemplateMetadata(
            template_id="user_v2_rule_pyramid_add",
            template_version=1,
            name="User V2 Rule Pyramid Add",
            description="TopN entries with same-symbol pyramid adds after profitable continuation signals",
            market_scope=base.metadata.market_scope,
            asset_scope=base.metadata.asset_scope,
            runtime_scope=base.metadata.runtime_scope,
            risk_level="medium",
            owner="user",
            approval_status="approved",
            approved_by="user",
            approval_note="local pyramid add acceptance template",
            base_template=base.metadata.template_id,
            tags=("cn", "equity", "v2_rule_template", "pyramid_add"),
        ),
        portfolio={
            **dict(base.portfolio),
            "policy": "pyramid_add",
            "entry_mode": "pyramid_add",
            "top_n": 4,
            "max_positions": 4,
            "add_position_mode": "pyramid",
            "max_add_count": 2,
            "add_sizing_mode": "fixed_pct",
            "reduce_mode": "signal_exit",
            "rebalance_mode": "disabled",
            "pyramid_step_pct": 0.05,
            "pyramid_add_pct": 0.25,
            "managed_exit_mode": "disabled",
            "hold_n_days": 0,
            "take_profit_pct": 0.0,
            "stop_loss_pct": 0.0,
            "trailing_stop_pct": 0.0,
            "cooldown_after_exit_days": 0,
        },
    )


__all__ = ["build_rule_profile"]
