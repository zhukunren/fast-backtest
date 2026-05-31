from __future__ import annotations

from dataclasses import replace

from engine_v2.rules import RuleProfileSpec, TemplateMetadata, build_cn_a_share_cash_v1_template


def build_rule_profile() -> RuleProfileSpec:
    base = build_cn_a_share_cash_v1_template()
    return replace(
        base,
        metadata=TemplateMetadata(
            template_id="user_v2_rule_risk_overlay_reduce",
            template_version=1,
            name="User V2 Rule Risk Overlay Reduce",
            description="TopN entries with drawdown-triggered proportional long-position reduction",
            market_scope=base.metadata.market_scope,
            asset_scope=base.metadata.asset_scope,
            runtime_scope=base.metadata.runtime_scope,
            risk_level="medium",
            owner="user",
            approval_status="approved",
            approved_by="user",
            approval_note="local risk-overlay reduce acceptance template",
            base_template=base.metadata.template_id,
            tags=("cn", "equity", "v2_rule_template", "risk_overlay_reduce"),
        ),
        portfolio={
            **dict(base.portfolio),
            "policy": "risk_overlay_reduce",
            "entry_mode": "batch_topn",
            "top_n": 4,
            "max_positions": 4,
            "add_position_mode": "disabled",
            "max_add_count": 0,
            "add_sizing_mode": "same_as_entry",
            "reduce_mode": "risk_overlay",
            "rebalance_mode": "disabled",
            "risk_drawdown_pct": 0.10,
            "risk_reduce_pct": 0.50,
            "managed_exit_mode": "disabled",
            "hold_n_days": 0,
            "take_profit_pct": 0.0,
            "stop_loss_pct": 0.0,
            "trailing_stop_pct": 0.0,
            "cooldown_after_exit_days": 0,
        },
    )


__all__ = ["build_rule_profile"]
