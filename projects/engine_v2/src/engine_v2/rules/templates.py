"""Built-in rule profile templates for Engine V2."""
from __future__ import annotations

from dataclasses import replace

from engine_v2.rules.models import RuleProfileSpec, TemplateMetadata


# ==========================================================
# V2 交易规则模板说明（允许按约束修改）
# 作用：
# - RuleProfileSpec 是 V2 production runtime 的交易规则输入模板。
# - compile_rule_profile() 会把模板编译为 portfolio_policy、execution_policy、
#   accounting_policy、tradability_guard、broker_rule_profile 与 run_spec_overrides。
# - 当前根项目默认从 build_cn_a_share_cash_v1_template() 开始，再用根配置覆盖：
#   lot_size / slippage_bps / volume_limit_enabled / max_volume_fraction /
#   commission_rate / min_commission / stamp_duty_rate。
#
# 通用约束：
# - 只能使用 rules/schema.py 中声明过的字段名；未知字段会被 schema 校验拒绝。
# - runtime_scope 当前支持 long_only / long_short。
# - execution.timing 是全局兼容字段；buy_timing/sell_timing 是买卖侧真实成交时点。
# - 当前 production 已实现 buy_timing=next_open；sell_timing 支持 next_open / signal_close。
# - portfolio.policy 当前支持 topn_equal_weight / score_weighted_topn /
#   sequential_entry / grid_rebalance / pyramid_add / rebalance_to_target /
#   risk_overlay_reduce。
# - portfolio.entry_mode 当前 production 支持 batch_topn / sequential_entry /
#   grid_rebalance / pyramid_add / rebalance_to_target。
# - portfolio.sizing_method 当前只支持 equal_weight。
# - portfolio.cash_allocation 当前只支持 buying_power_equal_weight。
#   topn_equal_weight 会按固定槽位 max_positions 从组合权益切分目标预算，
#   再受当前 buying power 上限约束，不按当天实际入选数量放大单票仓位。
# - portfolio.add_position_mode 当前 production 支持 disabled / grid / pyramid。
# - portfolio.reduce_mode 当前 production 支持 signal_exit / grid / partial_reduce / risk_overlay。
# - portfolio.rebalance_mode 当前 production 支持 disabled / grid / signal_triggered。
# - portfolio.managed_exit_mode 当前 production 支持 disabled / hold_n_days /
#   take_profit_stop_loss / hold_n_days_or_take_profit_stop_loss。
# - portfolio.trailing_stop_pct 和 cooldown_after_exit_days 是独立 overlay 参数；
#   默认 0，设置为正值后分别启用移动止损和卖出后冷却期。
# - margin.enabled=false 时，所有 margin 金额/比例字段必须为 0。
# - short_borrow.enabled=false 时，short borrow 利率和字段名必须为空或 0。
# - long_only runtime 不能开启 short_borrow。
# - fixed_slots 模式要求 replacement_policy=exit_releases_slot。
# - allow_position_expansion=false 时 max_positions 必须 >= top_n。
# ==========================================================


def build_cn_a_share_cash_v1_template() -> RuleProfileSpec:
    return RuleProfileSpec(
        # ==========================================================
        # 元信息（模板治理信息）
        # 字段说明：
        # - template_id/template_version: 模板唯一身份和版本。
        # - market_scope/asset_scope/runtime_scope: 适用市场、资产、运行模式。
        # - approval_status: production runtime 需要 approved 才能使用。
        # - base_template: 派生模板的父模板；基础模板为 None。
        # ==========================================================
        metadata=TemplateMetadata(
            template_id="cn_a_share_cash_v1",
            template_version=1,
            name="CN A Share Cash",
            description="A-share cash account default trading rule template",
            market_scope="cn_a_share",
            asset_scope="equity",
            runtime_scope="long_only",
            risk_level="low",
            owner="engine_v2",
            approval_status="approved",
            approved_by="engine_v2",
            approval_note="builtin default template",
            tags=("cn", "equity", "cash"),
        ),
        # ==========================================================
        # 市场规则（market）
        # 字段说明：
        # - region/exchange/asset_type/currency/timezone: 市场身份信息。
        # - calendar_source_kind: 交易日历来源类型。
        # - corporate_action_mode: 复权/公司行为处理口径。
        # 约束：
        # - 当前主要用于审计、兼容性和报告；真实行情字段由 IO bundle 提供。
        # ==========================================================
        market={
            "region": "CN",
            "exchange": "SSE_SZSE",
            "asset_type": "equity",
            "currency": "CNY",
            "timezone": "Asia/Shanghai",
            "calendar_source_kind": "trading_calendar",
            "corporate_action_mode": "normalized_events",
        },
        # ==========================================================
        # 组合规则（portfolio）
        # 字段说明：
        # - policy: 组合构建策略；cash 模板使用 topn_equal_weight。
        # - entry_mode: 建仓模式；batch_topn=按排名批量取 TopN。
        # - top_n: 每个调仓日最多接收的入场候选数量。
        # - max_positions: 最大同时持仓数量。
        # - sizing_method: 仓位分配方法；当前只支持 equal_weight。
        # - cash_allocation: 现金分配口径；当前只支持 buying_power_equal_weight。
        #   topn_equal_weight 下每个入场候选使用 1/max_positions 目标权重，
        #   例如 max_positions=4 时单票目标预算约为组合权益的 25%，
        #   同时仍受当前 buying power 上限约束。
        # - allow_position_expansion: 是否允许持仓数超过 max_positions/top_n 约束。
        # - entry_capacity_mode: fixed_slots=固定槽位容量；unbounded=不限制槽位。
        # - replacement_policy: exit_releases_slot=卖出释放槽位。
        # - add_position_mode: 加仓模式；disabled=不做同标的追加买入。
        # - max_add_count: 单标的最大加仓次数；disabled 模式必须为 0。
        # - add_sizing_mode: 加仓 sizing 口径；disabled 模式保留 same_as_entry。
        # - reduce_mode: 减仓/退出模式；signal_exit=按策略退出信号卖出。
        # - rebalance_mode: 再平衡模式；disabled=不做组合再平衡。
        # - managed_exit_mode: 规则管理退出；可按持仓交易日数、止盈/止损触发。
        # - hold_n_days/take_profit_pct/stop_loss_pct: managed_exit 参数。
        # - trailing_stop_pct: 移动止损阈值；0.1 表示从持仓以来最高 close 回撤 10% 退出。
        # - cooldown_after_exit_days: 卖出后多少个交易日内拒绝同标的再次买入。
        # 约束：
        # - allow_position_expansion=false 时 max_positions 必须 >= top_n。
        # - fixed_slots 必须搭配 exit_releases_slot。
        # - production compiler 当前接受 topn_equal_weight、score_weighted_topn、
        #   sequential_entry、grid_rebalance、pyramid_add、rebalance_to_target
        #   与 risk_overlay_reduce。
        # - managed_exit_mode=disabled 时，hold_n_days/take_profit_pct/stop_loss_pct 必须为 0。
        # ==========================================================
        portfolio={
            "policy": "topn_equal_weight",
            "entry_mode": "batch_topn",
            "top_n": 4,
            "max_positions": 4,
            "sizing_method": "equal_weight",
            "cash_allocation": "buying_power_equal_weight",
            "allow_position_expansion": False,
            "entry_capacity_mode": "fixed_slots",
            "replacement_policy": "exit_releases_slot",
            "add_position_mode": "disabled",
            "max_add_count": 0,
            "add_sizing_mode": "same_as_entry",
            "reduce_mode": "signal_exit",
            "rebalance_mode": "disabled",
            "managed_exit_mode": "disabled",
            "hold_n_days": 0,
            "take_profit_pct": 0.0,
            "stop_loss_pct": 0.0,
            "trailing_stop_pct": 0.0,
            "cooldown_after_exit_days": 0,
        },
        # ==========================================================
        # 执行规则（execution）
        # 字段说明：
        # - timing: 全局兼容字段；当前主链仍保持 next_open。
        # - buy_timing: 买入信号到成交的时点；A 股现金默认 next_open。
        # - sell_timing: 卖出信号到成交的时点；A 股现金默认 signal_close。
        # - supported_order_types/supported_tif: 允许的订单类型和有效期。
        # - lot_size: 最小交易单位。
        # - slippage_bps: 滑点，单位 bps。
        # - volume_limit_enabled/max_volume_fraction: 是否限制成交量参与率及上限。
        # - open_col: next_open 成交参考列。
        # - buy_price_col/sell_price_col: 买卖侧价格列；缺失时会回退到 open_col。
        # - buy_volume_col/sell_volume_col: 买卖侧可成交量列；用于流动性约束。
        # 约束：
        # - lot_size 必须为正整数。
        # - max_volume_fraction 必须为正数。
        # - slippage_bps 必须非负。
        # - buy_timing 当前 production 只允许 next_open。
        # - sell_timing 当前 production 允许 next_open / signal_close。
        # ==========================================================
        execution={
            "timing": "next_open",
            "buy_timing": "next_open",
            "sell_timing": "signal_close",
            "supported_order_types": ("market", "limit"),
            "supported_tif": ("day", "ioc", "fok", "gtc"),
            "lot_size": 100,
            "slippage_bps": 5.0,
            "volume_limit_enabled": True,
            "max_volume_fraction": 0.1,
            "open_col": "open",
            "buy_price_col": "ask_price",
            "sell_price_col": "bid_price",
            "buy_volume_col": "ask_volume",
            "sell_volume_col": "bid_volume",
        },
        # ==========================================================
        # 可交易性规则（tradability）
        # 字段说明：
        # - volume_required/volume_col: 是否要求成交量字段有效。
        # - halted_col: 停牌标记列。
        # - buy_limit_col/sell_limit_col: 买入涨停/卖出跌停限制列。
        # - missing_tradability_policy: 缺少可交易性字段时 reject/allow/ignore。
        # 约束：
        # - 当前支持的 missing policy 为 reject / allow / ignore。
        # ==========================================================
        tradability={
            "volume_required": True,
            "volume_col": "volume",
            "halted_col": "is_suspended",
            "buy_limit_col": "is_limit_up",
            "sell_limit_col": "is_limit_down",
            "missing_tradability_policy": "reject",
        },
        # ==========================================================
        # 费用税费规则（fees_taxes）
        # 字段说明：
        # - commission_rate: 佣金率。
        # - min_commission: 单笔最低佣金；0 表示不启用最低佣金。
        # - stamp_duty_rate: 印花税率。
        # - fee_rounding_policy/tax_rounding_policy: 费用/税费舍入口径。
        # 约束：
        # - 当前编译到 runtime 的核心字段是 commission_rate / min_commission / stamp_duty_rate。
        # ==========================================================
        fees_taxes={
            "commission_rate": 0.0003,
            "min_commission": 0.0,
            "stamp_duty_rate": 0.001,
            "fee_rounding_policy": "exact_float",
            "tax_rounding_policy": "exact_float",
        },
        # ==========================================================
        # 结算规则（settlement）
        # 字段说明：
        # - sell_cash_settlement_lag: 卖出资金释放延迟，单位为交易日。
        # - cash_release_policy: 资金释放口径。
        # 约束：
        # - sell_cash_settlement_lag 必须非负。
        # ==========================================================
        settlement={
            "sell_cash_settlement_lag": 1,
            "cash_release_policy": "next_trade_day",
        },
        # ==========================================================
        # 融资/保证金规则（margin）
        # 字段说明：
        # - enabled: 是否开启融资/保证金。
        # - max_margin_loan: 最大融资额度。
        # - margin_interest_daily_rate: 日融资利率。
        # - intraday_credit_limit: 日内信用额度。
        # - margin_buffer_ratio: 可用融资额度缓冲比例。
        # - long_maintenance_margin_ratio: 多头维持保证金比例。
        # - short_maintenance_margin_ratio: 空头维持保证金比例。
        # - house_maintenance_margin_buffer_ratio: 内部风控缓冲比例。
        # 约束：
        # - enabled=false 时，上述数值必须全部为 0。
        # - 比例字段必须非负；margin_buffer_ratio 必须在 [0, 1]。
        # ==========================================================
        margin={
            "enabled": False,
            "max_margin_loan": 0.0,
            "margin_interest_daily_rate": 0.0,
            "intraday_credit_limit": 0.0,
            "margin_buffer_ratio": 0.0,
            "long_maintenance_margin_ratio": 0.0,
            "short_maintenance_margin_ratio": 0.0,
            "house_maintenance_margin_buffer_ratio": 0.0,
        },
        # ==========================================================
        # 融券/借券规则（short_borrow）
        # 字段说明：
        # - enabled: 是否开启融券/借券。
        # - short_borrow_daily_rate: 默认日借券费率。
        # - short_borrow_available_col: 可借券数量字段。
        # - short_locate_available_col: locate 可用字段。
        # - borrow_rate_tiers: 分层借券费率。
        # - missing_borrow_policy: 借券字段缺失时 reject/allow/ignore。
        # 约束：
        # - long_only runtime 不能开启 short_borrow。
        # - enabled=false 时，利率必须为 0，字段名必须为空。
        # ==========================================================
        short_borrow={
            "enabled": False,
            "short_borrow_daily_rate": 0.0,
            "short_borrow_available_col": None,
            "short_locate_available_col": None,
            "borrow_rate_tiers": (),
            "missing_borrow_policy": "reject",
        },
        # ==========================================================
        # 订单控制规则（order_controls）
        # 字段说明：
        # - gtc_enabled: 是否允许 GTC 订单。
        # - replace_enabled/cancel_enabled/modify_enabled: 是否允许改单、撤单和修改。
        # - priority_preservation_policy: 订单优先级保留口径。
        # 约束：
        # - gtc_enabled=true 需要 supported_order_types 包含 limit。
        # - modify_enabled=true 需要 supported_tif 包含 gtc 且支持 limit。
        # ==========================================================
        order_controls={
            "gtc_enabled": True,
            "replace_enabled": True,
            "cancel_enabled": True,
            "modify_enabled": True,
            "priority_preservation_policy": "exchange_like",
        },
        # ==========================================================
        # 流动性规则（liquidity）
        # 字段说明：
        # - depth_mode: single_level / multi_level。
        # - depth_levels: 使用几档盘口深度。
        # - liquidity_pool_policy: 流动性池共享口径。
        # - partial_fill_policy: 部分成交口径。
        # - zero_fill_policy: 零成交口径。
        # 约束：
        # - 当前 depth_mode 支持 single_level / multi_level。
        # ==========================================================
        liquidity={
            "depth_mode": "single_level",
            "depth_levels": 1,
            "liquidity_pool_policy": "bar_local",
            "partial_fill_policy": "allow",
            "zero_fill_policy": "reject",
        },
        # ==========================================================
        # 观测与告警规则（observability）
        # 字段说明：
        # - emit_broker_report: 输出 broker report。
        # - emit_trade_log: 输出交易日志。
        # - emit_execution_replay: 输出执行回放。
        # - alert_on_cash_gap/alert_on_rejection/alert_on_parity_drift: 告警开关。
        # - record_rollback_evidence: 是否记录回滚证据。
        # 约束：
        # - 当前这些字段进入 compiled observability_config；默认 diagnostics 仍可能构建完整报告。
        # ==========================================================
        observability={
            "emit_broker_report": True,
            "emit_trade_log": True,
            "emit_execution_replay": True,
            "alert_on_cash_gap": True,
            "alert_on_rejection": True,
            "alert_on_parity_drift": True,
            "record_rollback_evidence": True,
        },
        # ==========================================================
        # 兼容性规则（compatibility）
        # 字段说明：
        # - required_price_columns: 行情输入必须具备的字段。
        # - required_calendar_fields: 交易日历必须具备的字段。
        # - required_corporate_action_fields: 公司行为输入必须具备的字段。
        # - required_borrow_fields: 借券输入必须具备的字段。
        # 约束：
        # - short_borrow.enabled=true 时 required_borrow_fields 不能为空。
        # ==========================================================
        compatibility={
            "required_price_columns": ("trade_date", "open", "close", "volume"),
            "required_calendar_fields": ("trade_date",),
            "required_corporate_action_fields": ("symbol", "action_type", "effective_date"),
            "required_borrow_fields": (),
        },
    )


def build_cn_a_share_margin_v1_template() -> RuleProfileSpec:
    base = build_cn_a_share_cash_v1_template()
    return replace(
        base,
        # ==========================================================
        # 融资模板派生说明
        # - 基于 cn_a_share_cash_v1。
        # - 保持 long_only，不开启做空。
        # - 仅覆盖 metadata 与 margin 字段。
        # ==========================================================
        metadata=replace(
            base.metadata,
            template_id="cn_a_share_margin_v1",
            name="CN A Share Margin",
            description="A-share margin account trading rule template",
            runtime_scope="long_only",
            risk_level="medium",
            approval_status="approved",
            approved_by="engine_v2",
            approval_note="builtin default template",
            base_template="cn_a_share_cash_v1",
            tags=("cn", "equity", "margin"),
        ),
        margin={
            **dict(base.margin),
            "enabled": True,
            "max_margin_loan": 1000000.0,
            "margin_interest_daily_rate": 0.0001,
            "intraday_credit_limit": 500000.0,
            "margin_buffer_ratio": 0.1,
            "long_maintenance_margin_ratio": 0.25,
            "short_maintenance_margin_ratio": 0.0,
            "house_maintenance_margin_buffer_ratio": 0.05,
        },
    )


def build_cn_a_share_margin_short_v1_template() -> RuleProfileSpec:
    base = build_cn_a_share_margin_v1_template()
    return replace(
        base,
        # ==========================================================
        # 融资融券模板派生说明
        # - 基于 cn_a_share_margin_v1。
        # - runtime_scope 切换为 long_short。
        # - 开启 short_borrow，并要求借券/locate 字段进入 compatibility。
        # ==========================================================
        metadata=replace(
            base.metadata,
            template_id="cn_a_share_margin_short_v1",
            name="CN A Share Margin Short",
            description="A-share margin and short trading rule template",
            runtime_scope="long_short",
            risk_level="high",
            approval_status="approved",
            approved_by="engine_v2",
            approval_note="builtin default template",
            base_template="cn_a_share_margin_v1",
            tags=("cn", "equity", "margin", "short"),
        ),
        margin={
            **dict(base.margin),
            "short_maintenance_margin_ratio": 0.3,
        },
        short_borrow={
            **dict(base.short_borrow),
            "enabled": True,
            "short_borrow_daily_rate": 0.0005,
            "short_borrow_available_col": "short_borrow_available",
            "short_locate_available_col": "short_locate_available",
            "borrow_rate_tiers": (
                {"up_to_quantity": 1000.0, "daily_rate": 0.0005},
                {"up_to_quantity": 5000.0, "daily_rate": 0.0008},
            ),
            "missing_borrow_policy": "reject",
        },
        compatibility={
            **dict(base.compatibility),
            "required_borrow_fields": ("short_borrow_available", "short_locate_available"),
        },
    )


def build_cn_a_share_grid_v1_template() -> RuleProfileSpec:
    base = build_cn_a_share_cash_v1_template()
    return replace(
        base,
        metadata=replace(
            base.metadata,
            template_id="cn_a_share_grid_v1",
            name="CN A Share Grid Rebalance",
            description="A-share long-only grid rebalance trading rule template",
            risk_level="medium",
            approval_status="approved",
            approved_by="engine_v2",
            approval_note="builtin grid rebalance template",
            base_template="cn_a_share_cash_v1",
            tags=("cn", "equity", "grid", "rebalance"),
        ),
        portfolio={
            **dict(base.portfolio),
            "policy": "grid_rebalance",
            "entry_mode": "grid_rebalance",
            "add_position_mode": "grid",
            "max_add_count": 1,
            "add_sizing_mode": "fixed_pct",
            "reduce_mode": "grid",
            "rebalance_mode": "grid",
            "grid_step_pct": 0.05,
            "grid_add_pct": 0.25,
            "grid_reduce_pct": 0.25,
        },
    )


__all__ = [
    "build_cn_a_share_cash_v1_template",
    "build_cn_a_share_grid_v1_template",
    "build_cn_a_share_margin_short_v1_template",
    "build_cn_a_share_margin_v1_template",
]
