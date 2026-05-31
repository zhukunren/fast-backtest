from __future__ import annotations

from engine_v2.rules import RuleProfileSpec, TemplateMetadata


# ==========================================================
# V2 回测规则模板（允许 AI 修改）
# 作用：
# - 本文件只生成 Engine V2 的回测/交易规则 RuleProfileSpec。
# - 规则会被 compile_rule_profile() 编译成 portfolio_policy、execution_policy、
#   accounting_policy、tradability_guard、broker_rule_profile 与 run_spec_overrides。
# - 信号处理、选股逻辑、择时逻辑仍然放在独立策略文件中，例如
#   strategies/templates/template.py 或 strategies/generated/*.py。
#
# 禁止：
# - 不要在本文件中定义 trade_function、STRATEGY_META、Strategy 或 generate_intents。
# - 不要读取行情并生成 buy/sell 信号；这里不做策略，只描述“有信号之后如何交易”。
#
# 使用：
# - 在 config/config.ini 的 [run] 中设置：
#     v2_rule_module = strategies.templates.v2_rule_template
# - 或设置环境变量：
#     V2_RULE_MODULE=strategies.templates.v2_rule_template
# ==========================================================


def build_rule_profile() -> RuleProfileSpec:
    return RuleProfileSpec(
        # ==========================================================
        # 元信息（必须有）
        # 字段说明：
        # - template_id/template_version: 模板唯一身份与版本。
        # - runtime_scope: long_only=只做多；long_short=多空/融券。
        # - approval_status: 当前 runtime 允许 approved 模板进入执行。
        # - tags/base_template: 便于审计、检索、版本追踪。
        # 约束：
        # - template_version 必须为正整数。
        # - approved 模板必须填写 approved_by 与 approval_note。
        # - long_short 的组合策略尚未完全产品化，当前建议先用 long_only。
        # ==========================================================
        metadata=TemplateMetadata(
            template_id="user_v2_rule_template",
            template_version=1,
            name="User V2 Rule Template",
            description="Single-file Engine V2 trading rule template for AI-assisted customization",
            market_scope="cn_a_share",
            asset_scope="equity",
            runtime_scope="long_only",
            risk_level="medium",
            owner="user",
            approval_status="approved",
            approved_by="user",
            approval_note="local rule template",
            base_template="cn_a_share_cash_v1",
            tags=("cn", "equity", "v2_rule_template"),
        ),
        # ==========================================================
        # 市场规则（审计/兼容信息）
        # 字段说明：
        # - region/exchange/asset_type/currency/timezone: 市场身份。
        # - calendar_source_kind: 交易日历来源。
        # - corporate_action_mode: 复权/公司行为口径。
        # 约束：
        # - 当前真实行情输入由 V2 runner 的 MarketDataBundle 提供。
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
        # 组合规则（决定如何建仓、加仓、减仓、再平衡）
        # 字段说明：
        # - policy: topn_equal_weight / score_weighted_topn / sequential_entry /
        #   grid_rebalance / pyramid_add / rebalance_to_target / risk_overlay_reduce。
        # - entry_mode: batch_topn / sequential_entry / grid_rebalance /
        #   pyramid_add / rebalance_to_target。
        # - top_n: 每个交易日最多接收多少个入场候选。
        # - max_positions: 最大同时持仓数，也是等权预算分母。
        # - add_position_mode: disabled / grid / pyramid。
        # - reduce_mode: signal_exit / grid / partial_reduce / risk_overlay。
        # - rebalance_mode: disabled / grid / signal_triggered。
        # - managed_exit_mode: disabled / hold_n_days / take_profit_stop_loss /
        #   hold_n_days_or_take_profit_stop_loss。
        # - hold_n_days/take_profit_pct/stop_loss_pct: 持仓天数、止盈、止损退出参数。
        # - trailing_stop_pct: 移动止损阈值；0.1 表示从持仓以来最高 close 回撤 10% 退出。
        # - cooldown_after_exit_days: 卖出后多少个交易日内拒绝同标的再次买入。
        # - grid_step_pct/grid_add_pct/grid_reduce_pct: 网格加减仓参数。
        # - pyramid_step_pct/pyramid_add_pct: 盈利金字塔加仓参数。
        # - rebalance_tolerance_pct: 目标权重再平衡容忍带。
        # - risk_drawdown_pct/risk_reduce_pct: 回撤触发减仓参数。
        # 约束：
        # - allow_position_expansion=False 时 max_positions >= top_n。
        # - fixed_slots 必须搭配 replacement_policy=exit_releases_slot。
        # - 非加仓策略保持 add_position_mode=disabled、max_add_count=0。
        # - 网格策略需同时设置 policy/entry_mode/reduce_mode/rebalance_mode 为 grid。
        # - 金字塔加仓需 policy/entry_mode=pyramid_add，add_position_mode=pyramid。
        # - 目标权重再平衡需 policy/entry_mode=rebalance_to_target，reduce_mode=partial_reduce。
        # - 回撤风控减仓需 policy=risk_overlay_reduce，reduce_mode=risk_overlay。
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
            "grid_step_pct": 0.05,
            "grid_add_pct": 0.25,
            "grid_reduce_pct": 0.25,
            "pyramid_step_pct": 0.05,
            "pyramid_add_pct": 0.25,
            "rebalance_tolerance_pct": 0.02,
            "risk_drawdown_pct": 0.10,
            "risk_reduce_pct": 0.50,
        },
        # ==========================================================
        # 执行规则（决定信号如何变成成交）
        # 字段说明：
        # - buy_timing: 买入成交时点；当前 production 支持 next_open。
        # - sell_timing: 卖出成交时点；支持 signal_close / next_open。
        # - lot_size: A 股通常为 100。
        # - slippage_bps: 滑点，单位 bps。
        # - volume_limit_enabled/max_volume_fraction: 成交量参与率限制。
        # - buy_price_col/sell_price_col: 买卖参考价格列。
        # 约束：
        # - lot_size > 0。
        # - slippage_bps >= 0。
        # - max_volume_fraction > 0。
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
        # 可交易性规则
        # 字段说明：
        # - volume_col: 成交量字段。
        # - halted_col: 停牌字段。
        # - buy_limit_col/sell_limit_col: 涨停买入、跌停卖出限制字段。
        # 约束：
        # - missing_tradability_policy 支持 reject / allow / ignore。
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
        # 费用税费规则
        # 字段说明：
        # - commission_rate: 佣金率。
        # - stamp_duty_rate: 印花税率。
        # 约束：
        # - 当前 V2 核心使用 commission_rate / stamp_duty_rate。
        # ==========================================================
        fees_taxes={
            "commission_rate": 0.0003,
            "stamp_duty_rate": 0.0005,
            "fee_rounding_policy": "exact_float",
            "tax_rounding_policy": "exact_float",
        },
        # ==========================================================
        # 结算规则
        # 字段说明：
        # - sell_cash_settlement_lag: 卖出资金释放延迟，单位交易日。
        # 约束：
        # - 必须 >= 0。A 股现金账户通常为 1。
        # ==========================================================
        settlement={
            "sell_cash_settlement_lag": 1,
            "cash_release_policy": "next_trade_day",
        },
        # ==========================================================
        # 融资/保证金规则
        # 字段说明：
        # - enabled: 是否开启融资能力。
        # - max_margin_loan: 最大融资额度。
        # - margin_interest_daily_rate: 日融资利率。
        # - intraday_credit_limit: 日内信用额度。
        # - margin_buffer_ratio: 可用融资额度缓冲比例。
        # 约束：
        # - enabled=False 时，所有数值保持 0。
        # - margin_buffer_ratio 必须在 [0, 1]。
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
        # 融券/借券规则
        # 字段说明：
        # - enabled: 是否开启融券/做空。
        # - short_borrow_daily_rate: 默认日借券费率。
        # - short_borrow_available_col / short_locate_available_col: 借券可用字段。
        # 约束：
        # - long_only 不能开启 short_borrow。
        # - enabled=False 时，利率为 0，字段名为空。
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
        # 订单控制规则
        # 约束：
        # - gtc/modify 需要 supported_order_types 包含 limit 且 supported_tif 包含 gtc。
        # ==========================================================
        order_controls={
            "gtc_enabled": True,
            "replace_enabled": True,
            "cancel_enabled": True,
            "modify_enabled": True,
            "priority_preservation_policy": "exchange_like",
        },
        # ==========================================================
        # 流动性规则
        # 字段说明：
        # - partial_fill_policy: allow=允许部分成交，reject=不足量拒绝。
        # - zero_fill_policy: 零成交处理。
        # ==========================================================
        liquidity={
            "depth_mode": "single_level",
            "depth_levels": 1,
            "liquidity_pool_policy": "bar_local",
            "partial_fill_policy": "allow",
            "zero_fill_policy": "reject",
        },
        # ==========================================================
        # 观测与审计规则
        # 字段说明：
        # - emit_broker_report / emit_trade_log / emit_execution_replay: 是否输出诊断。
        # - alert_on_rejection: 出现拒单时标记告警。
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
        # 输入兼容规则
        # 字段说明：
        # - required_price_columns: 策略与执行至少需要的行情字段。
        # - required_borrow_fields: 融券开启时必须声明借券字段。
        # ==========================================================
        compatibility={
            "required_price_columns": ("trade_date", "open", "close", "volume"),
            "required_calendar_fields": ("trade_date",),
            "required_corporate_action_fields": ("symbol", "action_type", "effective_date"),
            "required_borrow_fields": (),
        },
    )


RuleProfile = build_rule_profile()
