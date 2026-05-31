from __future__ import annotations

from dataclasses import replace

from engine_v2.rules import RuleProfileSpec, TemplateMetadata, build_cn_a_share_cash_v1_template


def build_rule_profile() -> RuleProfileSpec:
    base = build_cn_a_share_cash_v1_template()
    return replace(
        base,
        metadata=TemplateMetadata(
            template_id="user_v2_rule_topn_equal_weight",
            template_version=1,
            name="User V2 Rule TopN Equal Weight",
            description="TopN entries with fixed-slot equal-weight sizing",
            market_scope=base.metadata.market_scope,
            asset_scope=base.metadata.asset_scope,
            runtime_scope=base.metadata.runtime_scope,
            risk_level="low",
            owner="user",
            approval_status="approved",
            approved_by="user",
            approval_note="local topn equal weight acceptance template",
            base_template=base.metadata.template_id,
            tags=("cn", "equity", "v2_rule_template", "topn_equal_weight"),
        ),
        portfolio={
            **dict(base.portfolio),
            "policy": "topn_equal_weight",
            "entry_mode": "batch_topn",
            "top_n": 4,
            "max_positions": 4,
            "add_position_mode": "disabled",
            "max_add_count": 0,
            "add_sizing_mode": "same_as_entry",
            "reduce_mode": "signal_exit",
            "rebalance_mode": "disabled",
        },
    )


__all__ = ["build_rule_profile"]
