from __future__ import annotations

from dataclasses import replace

from engine_v2.rules import RuleProfileSpec, TemplateMetadata, build_cn_a_share_cash_v1_template


def build_rule_profile() -> RuleProfileSpec:
    base = build_cn_a_share_cash_v1_template()
    return replace(
        base,
        metadata=TemplateMetadata(
            template_id="user_v2_rule_trailing_cooldown",
            template_version=1,
            name="User V2 Rule Trailing Cooldown",
            description="Score-weighted TopN with trailing stop and same-symbol cooldown overlay",
            market_scope=base.metadata.market_scope,
            asset_scope=base.metadata.asset_scope,
            runtime_scope=base.metadata.runtime_scope,
            risk_level="medium",
            owner="user",
            approval_status="approved",
            approved_by="user",
            approval_note="local trailing stop and cooldown acceptance template",
            base_template=base.metadata.template_id,
            tags=("cn", "equity", "v2_rule_template", "trailing_stop", "cooldown"),
        ),
        portfolio={
            **dict(base.portfolio),
            "policy": "score_weighted_topn",
            "entry_mode": "batch_topn",
            "top_n": 4,
            "max_positions": 4,
            "managed_exit_mode": "disabled",
            "hold_n_days": 0,
            "take_profit_pct": 0.0,
            "stop_loss_pct": 0.0,
            "trailing_stop_pct": 0.10,
            "cooldown_after_exit_days": 3,
        },
    )


__all__ = ["build_rule_profile"]
