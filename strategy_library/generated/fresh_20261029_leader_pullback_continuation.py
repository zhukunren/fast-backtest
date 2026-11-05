"""Strong-flow-confirmed leader breakouts using causal daily data."""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, compute_signal_batch

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "strong_flow_leader_breakout",
    "hypothesis": "High-relative-strength leaders with lagged flow can continue after a closing-high break, while a constrained circulating share ratio can amplify demand.",
    "required_fields": [
        "trade_date",
        "stock_code",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "float_share",
        "total_share",
        "amount",
        "net_mf_amount",
    ],
    "price_columns": ["amount", "net_mf_amount", "float_share", "total_share"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 4,
    "portfolio_num_i": 2,
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "universe_assumption": {
        "source": "configured V1 universe",
        "prefixes": ["300", "301", "688"],
        "exclude_st": True,
        "exclude_bj": True,
    },
    "expected_market_regimes": ["broad risk-on market with eligible-universe breadth above 50%"],
    "risk_control": {
        "enable_nv": False,
        "enable_dd": True,
        "warn_dd": -0.18,
        "danger_dd": -0.24,
        "lock_dd": -0.29,
        "dd_ratios": [1.0, 1.0, 1.0, 1.0],
    },
}

STRATEGY_SEMANTICS = {
    "strategy_type": "rule",
    "market": "A_share",
    "timeframe": "daily",
    "primary_signals": ["trend", "momentum", "breakout", "money_flow"],
}

STRATEGY_DESCRIPTION = {
    "hypothesis": "High-relative-strength leaders with lagged flow can continue while their MA20/MA60 trend and market breadth remain supportive, with breakout distance and constrained circulating supply used to rank candidates.",
    "entry": "Require close > MA20 > MA60 and same-date 60-day return percentile at least 70%, plus a close above the prior 20-session high. Require five-session smoothed MA60 breadth above 50% and ten-session breadth change above -2.6%. When eligible-universe median 20-day volatility is below the prior 60-session 90th percentile, require 20-day/60-day return above 7%/12% during a 3%-27% ten-day breadth expansion and 8%/15% otherwise; both normal states require lagged flow above 4.5%. Under volatility stress require 20-day return above 10%, 60-day return above 20% and lagged flow above 5.0%. Also cap MA20 extension at 9.5% and signal-day return at 7.5%, and require volume at least 70% of its prior 20-session average.",
    "exit": "Take profit at 8% above MA20 for ordinary trends; use 30% for 60-session returns above 46%, and 35% for exceptional returns above 70% in all states. Leaders with 60-session returns above 40% may pull back below MA20 while remaining above MA60. During moderate breadth expansion, defer the two-close MA20 exit; all states still exit below MA60; the 40-session peak-drawdown exit is 22% during moderate breadth expansion and 18% otherwise. Drawdown states are monitored while all states use full exposure.",
    "ranking": "After the 70% relative-strength floor, rank eligible names by volatility-adjusted 20/60/120-day momentum, raw lagged flow clipped at 20%, low lagged float/total share ratio, and volume release; apply soft penalties for MA20 extension above 6% and 20-day volatility above 3.5%.",
    "capability_choice": "Use stock OHLCV, configured amount, net_mf_amount, float_share and total_share; lag the share counts and price denominator one contiguous session, rank the lagged float/total share ratio within the eligible daily cross-section, and retain the breakout, volume and market-breadth features.",
    "alternative": "A five-day close-location gate was tested but rejected; prior flow, volume and trend signals already provide the selected demand confirmation.",
    "iteration_diagnosis": "The absolute-momentum baseline returned +293.0% with 14.9% drawdown, 66.2% wins, and 66.6% top-one slot share. Relative 60-day percentile weights of 2.5 and 4.0 returned +288.1% and +288.1%, respectively; a 5.0 weight returned +292.6% and lowered top-one share to 61.0%. The 6.0 percentile bonus returned +293.4%, close to the +293.0% absolute-momentum baseline, and lowered top-one slot share to 60.9%. Raising the absolute 60-day return floor from 15% to 20% produced +136.8%, with 17.0% drawdown, 61.3% wins and 111 segments, below the 15% reference (+326.8%). Restore 15%. Requiring a 1% close clearance above the prior 20-session high returned +94.7%, with 17.1% drawdown, 58.1% wins and 129 segments, below the positive-break reference (+326.8%). Restore any positive clearance. The 0.015 volatility-score stabilizer returned +218.6%, with 15.2% drawdown, 64.8% wins and 128 segments, below the 0.029 reference (+326.8%). Restore 0.029. Adding a 0.25-weight current volume-ratio priority returned +294.6%, with 17.0% drawdown, 61.7% wins and 133 segments, below the no-volume-score reference (+326.8%). Restore the original score. Removing the MA60 slope condition returned +334.3%, while 3- and 5-session slope checks produced the same result; the 10-session reference was +326.8%. Keep the MA60 slope condition removed. Adding the 20-day log-path efficiency ranking bonus under the MA60-only breadth state returned +333.5%, nearly matching the 334.3% reference. Keep the feature. The 20-day path-efficiency score at weight 0.5 under the MA60-only state returned +333.5%, near the 334.3% reference. A hard 25% efficiency floor reduced return to +169.7%; keep efficiency as a soft ranking feature. Absolute MA20 breadth and relative MA20/MA60 breadth filters also underperformed. The 9%/17%/4.75% moderate-breadth thresholds returned +139.2%, with 17.2% drawdown, 60.0% wins and 130 segments, below the static baseline (+334.3%). Restore the 8%/15%/4.5% base requirements. The adaptive market-volatility state returned +333.9%, with 16.8% drawdown, 63.0% wins and 135 segments, nearly matching the static +334.3% reference. Keep the state. A hard prior-20/prior-60 volatility ratio ceiling of 0.90 returned +145.5%, with 16.7% drawdown, 62.4% wins and 101 segments. A 1.0-weight prior-range-contraction bonus returned +333.1%, with 16.9% drawdown, 63.0% wins and 135 segments, nearly matching the adaptive market-state reference (+333.9%). Remove that score. The hard non-declining-rank filter returned +137.1%, with 15.5% drawdown, 61.8% wins and 131 segments; remove it. A soft 20-session rank-change priority returned +326.8%, effectively matching the baseline. Keep that score. A hard prior-five-session flow ratio floor above 2.0% returned +90.0%, with 14.4% drawdown, 60.2% wins and 103 segments. The 80th-percentile stress threshold returned +269.2%; raising the stress-state rank floor to 80% returned +215.7%, with 23.0% drawdown and 61.4% wins. Restore the 90th-percentile stress state and 70% rank floor. The five-session close-location filter returned +179.1%, with 12.5% drawdown, 63.6% wins and 107 segments, below the adaptive market-state reference (+333.9%); remove it. The 0.1 volume-release score returned +333.98%, with 16.86% drawdown, 62.96% wins and 135 segments, essentially matching the adaptive-market reference (+333.9%). The 15-session closing-high breakout returned +189.8%, with 15.2% drawdown, 62.0% wins and 137 segments; restore the 20-session window. Lowering the normal-state 60-day return floor from 15% to 12% returned +241.0%, with 16.9% drawdown, 62.3% wins and 146 segments; restore 15%. Lowering the normal-state relative-strength floor to 65% returned +243.0%, with 15.1% drawdown, 66.2% wins and 136 segments; restore the 70% floor. Doubling the lagged-flow ranking weight from 2.0 to 4.0 returned +318.1%, with 16.9% drawdown, 61.9% wins and 134 segments; restore 2.0. The MA10 pullback-reclaim path returned +249.8%, with 11.5% drawdown, 61.2% wins and 129 segments; remove it and restore the closing-high-only entry. Expanding from six to eight slots returned +156.0%, with 15.6% drawdown, 60.1% wins and 168 segments; higher capacity raised trade count but diluted returns. Five slots returned +243.2%, with 16.4% drawdown, 64.6% wins and 113 segments; restore six slots. Raising the signal-day return cap from 7.5% to 10.0% returned +217.6%, with 16.2% drawdown, 64.2% wins and 134 segments; restore 7.5%. Raising the exceptional-runner take profit from 35% to 45% returned +135.2%, with 16.9% drawdown, 60.6% wins and 132 segments; restore 35%. Tightening the rolling 40-session peak-loss exit from 16% to 12% returned +208.6%, with 15.8% drawdown, 65.4% wins and 133 segments; restore 16%. Raising the runtime candidate buffer from 1.0x to 2.0x left the result unchanged at +333.98%, with 16.86% drawdown, 62.96% wins and 135 segments; no extra fills appeared. Raising the 120-day momentum weight from 0.10 to 0.50 returned +179.4%, with 16.7% drawdown, 61.2% wins and 134 segments; restore 0.10. Raising the 20-day return weight from 0.50 to 0.75 modestly improved return to +336.3%, with 16.9% drawdown, 63.0% wins and 135 segments. Raising the 20-day momentum weight from 0.75 to 1.00 returned the same +336.3%, with 16.9% drawdown, 63.0% wins and 135 segments; restore 0.75. Lowering the normal-state 20-day return gate from 8% to 6% returned +241.8%, with 16.5% drawdown, 67.4% wins and 132 segments; restore 8%. Raising the normal-state 20-day return gate from 8% to 10% returned +123.1%, with 17.1% drawdown, 60.0% wins and 125 segments; restore 8%. Lowering the lagged-flow ranking weight from 2.0 to 1.0 improved return to +337.4%, with 16.9% drawdown, 63.0% wins and 135 segments. The 20-day weight 1.00 and flow weight 1.0 combination returned +178.5%, with 16.9% drawdown, 63.0% wins and 135 segments; restore the 20-day weight to 0.75. Lowering the flow-ranking weight from 1.0 to 0.5 returned +178.9%, with 16.9% drawdown, 63.0% wins and 135 segments; restore 1.0. Changing the volatility-stress threshold from the prior 60-session 90th percentile to the 95th left results unchanged at +337.4%, with 16.9% drawdown, 63.0% wins and 135 segments; restore 90th percentile. Raising the flow-ranking weight from 1.0 to 1.25 left results unchanged at +337.4%, with 16.9% drawdown, 63.0% wins and 135 segments. Lowering the flow-ranking weight from 1.0 to 0.75 returned +178.9%, with 16.9% drawdown, 63.0% wins and 135 segments; restore 1.0. Reducing the 60-day momentum weight from 1.0 to 0.75 returned +228.9%, with 16.9% drawdown, 62.3% wins and 138 segments; restore 1.0. Raising the 60-day momentum weight from 1.0 to 1.25 returned +177.4%, with 16.9% drawdown, 63.0% wins and 135 segments; restore 1.0. Widening the rolling 40-session peak-loss threshold from 16% to 20% returned +239.2%, with 14.9% drawdown, 65.6% wins and 122 segments; restore 16%. Changing the six-slot shape from J=3/I=2 to J=2/I=3 left results unchanged at +337.4%, with 16.9% drawdown, 63.0% wins and 135 segments; restore J=3/I=2. Adding a 0.8-weight 60-day relative-strength bonus left results unchanged at +337.4%, with 16.9% drawdown, 63.0% wins and 135 segments. Increasing the 60-day relative-strength ranking bonus from 0.8 to 2.5 left results unchanged at +337.4%, with 16.9% drawdown, 63.0% wins and 135 segments. The MA20 pullback-reclaim entry returned +260.4%, with 18.2% drawdown, 62.1% wins and 132 segments; remove it and restore the closing-high-only entry. Raising the volatility stabilizer from 0.029 to 0.04 returned +336.6%, with 16.9% drawdown, 62.7% wins and 134 segments; restore 0.029. Changing the soft breakout-distance term from +0.1 to -1.0 left results unchanged at +337.4%, with 16.9% drawdown, 63.0% wins and 135 segments. Strengthening the fresh-break penalty from -1.0 to -10.0 returned +230.4%, with 16.8% drawdown, 63.0% wins and 135 segments; restore the 0.1 baseline. A +2.0 soft breakout-distance bonus returned +178.9%, with 16.9% drawdown, 63.0% wins and 135 segments; restore the +0.1 baseline. The runtime trade-segment report was not materialized by the Codex wrapper, though the run reproduced +337.4% and 135 segments. Combining the best scorer with eight slots returned +166.5%, with 15.6% drawdown, 61.3% wins and 168 segments; restore six slots. The best valid six-slot version remains +337.39%, with 16.85% drawdown, 62.96% wins and 135 segments. The +400% return and 150-trade targets remain unmet. The 10-session continuation branch with top-decile strength, 12%/25% momentum and 6% lagged flow returned +153.0%, with 15.8% drawdown, 60.3% wins and 131 segments; tightening it to top-5% strength, 15%/30% momentum and 8% flow returned +138.9%, with 16.9% drawdown, 61.7% wins and 128 segments. Remove the fast-breakout branch. The shallow MA20 support-bounce entry returned +174.7%, with 17.0% drawdown, 56.9% wins and 130 segments; remove it. Relaxing the market-breadth filter from 50%/-2.6% to 45%/-5.0% returned +140.9%, with 17.9% drawdown, 57.6% wins and 172 segments; this added trades but failed return and win-rate targets. The midpoint market-breadth filter at 47.5%/-3.5% returned +197.5%, with 19.5% drawdown, 59.2% wins and 152 segments; restore the 50%/-2.6% base gate. The moderate-breadth exception returned +191.4%, with 27.8% drawdown, 59.7% wins and 149 segments; restore the base market filter. A six-slot score-weighted run and an eight-slot score-weighted run matched their equal-weight results (+337.4%/135 and +166.5%/168 respectively); restore equal sizing and six slots. A 0.1-weight price-range contraction score reproduced +337.4%, with 16.9% drawdown, 63.0% wins and 135 segments; remove the ineffective feature. Using exp(score/5) with score-weighted sizing and eight slots returned +166.5%, with 15.6% drawdown, 61.3% wins and 168 segments; restore the six-slot raw-score baseline. Lowering ordinary-trend take profit from 8% to 6% returned +45.6%, with 17.4% drawdown, 58.0% wins and 119 segments; restore 8%. Raising the medium-strong-runner take-profit from 25% to 30% above MA20 modestly improved return to +337.49%, with 16.85% drawdown, 62.96% wins and 135 segments. Raising the medium-strong-runner take-profit from 25% to 35% returned +316.7%, with 16.9% drawdown, 63.4% wins and 134 segments; restore 30%. Lowering the flow-entry floors from 4.5%/5.0% to 4.0%/4.5% returned +147.7%, with 16.9% drawdown, 63.0% wins and 135 segments; restore 4.5%/5.0%. A global MA60-breadth exit below 40% or below a -6% ten-session breadth change returned +187.6%, with 16.8% drawdown, 60.7% wins and 135 segments; remove it. Eight slots with exp(score/2) and score-weighted allocation returned +184.3%, with 15.6% drawdown, 61.0% wins and 169 segments. An eight-slot score-weighted run with exp(score) returned +184.3%, with 15.6% drawdown, 61.0% wins and 169 segments; restore six slots and raw candidate scores. The best valid six-slot version remains +337.49%, with 16.85% drawdown, 62.96% wins and 135 segments. A 0.5 first-breakout priority bonus returned +221.6%, with 16.9% drawdown, 61.7% wins and 133 segments; remove the bonus and restore raw breakout ranking. The +400% return and 150-trade targets remain unmet. A 0.5-weight prior five-session flow mean left the result unchanged at +337.49%, with 16.85% drawdown, 62.96% wins and 135 segments. A 2.0-weight prior-five-session flow mean left results unchanged at +337.49%, with 16.85% drawdown, 62.96% wins and 135 segments; remove it. An eight-slot score-weighted run with a 40% single-position cap returned +184.3%, with 15.6% drawdown, 61.0% wins and 169 segments; restore six slots and the default 25% cap. The best valid six-slot version remains +337.49%, with 16.85% drawdown, 62.96% wins and 135 segments, below the 400% return and 150-trade targets. Raising ordinary-trend take profit from 8% to 10% returned +123.1%, with 22.8% drawdown, 53.2% wins and 124 segments; restore 8%. The best valid six-slot version remains +337.49%, with 16.85% drawdown, 62.96% wins and 135 segments. The 400% return and 150-trade targets remain unmet. A 0.5-weight lagged float/total share-ratio rank bonus raised return to +338.92%, with 16.83% drawdown, 62.69% wins and 134 segments. Raising the lagged low-float ratio bonus from 0.5 to 1.0 reduced return to +214.0%, with 16.7% drawdown, 63.0% wins and 135 segments. A 0.4-weight lagged float/total share-ratio bonus returned +338.92%, with 16.83% drawdown, 62.69% wins and 134 segments. The next test restores weight 0.5 and combines it with seven total slots (J=7/I=1), the lowest slot count previously observed above 150 trades. A 0.5-weight float-turnover rank bonus returned +181.0%; reducing it to 0.1 left the baseline result unchanged at +337.49% and 135 segments. Remove float_share from this strategy. A 0.1-weight close-location bonus returned +177.5%, with 16.9% drawdown, 63.0% wins and 135 segments; remove it. Seven slots returned +188.2%, with 17.1% drawdown, 61.3% wins and 155 segments; restore six slots. Seven slots with a 0.5 low-float-ratio bonus returned +182.7%, with 17.1% drawdown, 61.0% wins and 154 segments; restore six slots. A six-slot 0.5 low-float-ratio bonus returned +338.92%, with 16.83% drawdown, 62.69% wins and 134 segments. The 0.6 lagged float/total share-ratio bonus returned +338.92%, with 16.83% drawdown, 62.69% wins and 134 segments. A 0.5-weight lower-float-market-cap bonus returned +198.7%, with 16.7% drawdown, 63.0% wins and 135 segments; a 0.1 weight left results unchanged, so remove it. Raising the lagged float/total share-ratio bonus from 0.6 to 0.75 returned +209.2%, with 16.7% drawdown, 63.0% wins and 135 segments. Raising the lagged float/total share-ratio bonus from 0.6 to 0.65 returned the same +338.92%, with 16.83% drawdown, 62.69% wins and 134 segments. A 0.7 low-float-ratio bonus returned +338.92%, with 16.83% drawdown, 62.69% wins and 134 segments. Favoring a higher lagged float/total share ratio returned +183.4%, with 16.9% drawdown, 62.2% wins and 135 segments; restore the low-ratio bonus. The best valid six-slot version with a 0.6 additive low-float-ratio bonus returned +338.92%, with 16.83% drawdown, 62.69% wins and 134 segments. A multiplicative float-supply adjustment returned +175.4%, with 16.7% drawdown, 61.2% wins and 129 segments; restore the additive ratio bonus. The best valid six-slot low-float-ratio version remains +338.92%, with 16.83% drawdown, 62.69% wins and 134 segments, below the 400% return and 150-trade targets. Lowering the minimum volume confirmation from 70% to 50% returned +205.3%, with 18.2% drawdown, 60.9% wins and 133 segments; restore 70%. The best valid six-slot low-float-ratio version remains +338.92%, with 16.83% drawdown, 62.69% wins and 134 segments; return and trade-count targets remain unmet. Combining the 0.6 low-float-ratio bonus with a 47.5%/-3.5% market-breadth gate returned +193.2%, with 19.5% drawdown, 58.9% wins and 151 segments; restore the 50%/-2.6% base gate because the win-rate target failed. The 400% return and 150-trade targets remain unmet. Raising the MA20-extension cap from 9.5% to 12.0% returned +245.0%, with 14.5% drawdown, 59.8% wins and 127 segments. Raising the MA20-extension cap from 9.5% to 10.5% returned +159.0%, with 21.0% drawdown, 60.2% wins and 133 segments; restore 9.5%. The best valid low-float-ratio six-slot version remains +338.92%, with 16.83% drawdown, 62.69% wins and 134 segments. The pullback-recovery entry returned +100.6%, with 23.3% drawdown, 55.4% wins and 130 segments; remove it. The best valid six-slot low-float-ratio version remains +338.92%, with 16.83% drawdown, 62.69% wins and 134 segments, below the 400% return and 150-trade targets. Removing the hard 20-session breakout gate while retaining breakout distance only for ranking returned +56.62%, with 30.63% drawdown, 46.81% wins and 141 segments. The gate is necessary; restore it. Exiting ordinary trends on the first MA20 break returned +142.79%, with 16.99% drawdown, 57.55% wins and 139 segments; restore two-close confirmation. A conditional one-day exit after an MA20 break with 20-day return below 8% returned +141.87%, with 16.99% drawdown, 57.55% wins and 139 segments; restore two-close confirmation. A 0.5-weight rising 10-session MA20-slope rank bonus returned +208.50%, with 16.69% drawdown, 62.96% wins and 135 segments; remove it. Adding a 0.5-weight prior 20-session limit-up-frequency rank bonus reproduced the +338.92% baseline, with 16.83% drawdown, 62.69% wins and 134 segments; remove it. Lowering the runner take-profit cutoff from 46% to 40% reduced return to +128.99%, with 18.33% drawdown, 58.73% wins and 126 segments; restore 46%. Tightening the MA20-extension cap from 9.5% to 9.0% returned +221.26%, with 14.73% drawdown, 62.32% wins and 138 segments; restore 9.5%. Same-date 20-day return-rank weights of 0.5 and 2.0 both reproduced the +338.92% baseline, with 16.83% drawdown, 62.69% wins and 134 segments; remove the redundant rank feature. Replacing raw prior-session flow contribution with a 0.2-weight cross-sectional percentile rank also reproduced baseline performance; restore the raw flow term. A 0.72 low-float-ratio rank weight returned +338.85%, with 16.73% drawdown, 62.69% wins and 134 segments; it is effectively the baseline. Raising the same-date 60-day relative-strength floor to 75% returned +164.23%, with 19.21% drawdown, 60.00% wins and 130 segments; restore 70%. Requiring breakout-day close location in the upper 40% of its daily range returned +127.42%, with 17.43% drawdown, 64.81% wins and 108 segments; remove the close-location gate. The best valid six-slot version remains +338.92%, with 16.83% drawdown, 62.69% wins and 134 segments, below the 400% return and 150-trade targets. Adding a 4.0-weight 20-day momentum-acceleration term relative to the 60-day compound pace returned +209.54%, with 16.88% drawdown, 62.96% wins and 135 segments; remove it. Retain the best six-slot baseline, which remains below the requested return and trade-count targets. The diagnostic audit found that 23 of 134 actual trades had 60-day return above 50% and MA20 extension above 8%; their mean return was -0.3% and win rate 39%. A -1.5 ranking penalty for that joint condition returned +181.34%, with 15.31% drawdown, 61.03% wins and 136 segments; remove the strong penalty. A -0.5 penalty returned +337.42%, with 16.69% drawdown, 62.69% wins and 134 segments; remove it. The actual-trade audit found weaker outcomes in the highest lagged-flow quartile. Capping the flow-ranking contribution at 10% returned +210.55%, with 16.83% drawdown, 62.96% wins and 135 segments; restore 20%. A 15% flow-score cap reproduced the +338.92% baseline with 16.83% drawdown, 62.69% wins and 134 segments; restore 20%. An actual-trade audit found 10 trades with 60-day return from 60% to 70% averaged -3.95% with a 30% win rate, while 11 trades above 70% averaged +8.00% with a 54.55% win rate. Raising the MA20 pullback-runner exemption to 70% returned +127.14%, with 20.71% drawdown, 57.14% wins and 140 segments; restore the previous cutoff. A 60% runner exemption returned +120.44%, with 19.19% drawdown, 58.27% wins and 139 segments; restore 40%. A first-close MA20 exit for non-runner holdings with 20-day volatility above 3.5% returned +258.53%, with 16.98% drawdown, 60.90% wins and 133 segments; restore two-close confirmation. A 10x score penalty above 6% MA20 extension returned +337.42%, with 16.69% drawdown, 62.69% wins and 134 segments; it barely changed the baseline. A 20x MA20-extension penalty returned +342.31%, with 16.57% drawdown, 62.69% wins and 134 segments, slightly ahead of the baseline. A repeated 30x penalty run reproduced +342.31%, with 16.57% drawdown, 62.69% wins and 134 segments; selection remained unchanged. A 50x extension penalty returned +237.84%, with 16.57% drawdown, 61.94% wins and 134 segments; restore 20x. The 7x1 shape does not satisfy the 3x2 minimum dimensions. Combining the 20x penalty with a valid 4x2 portfolio returned +185.18%, with 15.49% drawdown, 61.54% wins and 169 segments; return remains unmet. Tightening the entry extension cap to 9.0% returned +155.50%, with 14.10% drawdown, 60.36% wins and 169 segments; restore 9.5%. The six-slot trade audit found 16 actual trades in market-breadth values >=95%, averaging -0.72% with 37.5% wins. A 95% breadth cap with the 4x2 portfolio returned +181.05%, with 13.43% drawdown, 64.47% wins and 152 segments; the trade-count, risk, win-rate and slot requirements pass. A 1.0 20-day momentum weight returned +178.32%, with 12.97% drawdown, 64.90% wins and 151 segments; restore 0.75. A 40-session closing-high breakout under the 4x2 setup returned +165.55%, with 13.36% drawdown, 64.38% wins and 146 segments; restore 20 sessions. A 30x extension penalty on the 4x2, 20-session-breakout setup reproduced +181.05%, with 13.43% drawdown, 64.47% wins and 152 segments. A 10% flow-score cap also reproduced +181.05%, with 13.43% drawdown, 64.47% wins and 152 segments; it did not change selection. Tapering the flow score above 10% still reproduced +181.05%, with 13.43% drawdown, 64.47% wins and 152 segments; remove the taper. The actual-trade audit found that the middle quartile of 10-day market-breadth change (+2.9% to +26.9%) had the strongest outcomes (33 trades, 78.8% wins, 14.59% mean return). The adaptive 1.5 20-day weight in the 3%-27% breadth-change band returned +181.02%, with 12.42% drawdown, 64.71% wins and 153 segments. A conditional 2.0 20-day weight returned +182.88%, with 12.43% drawdown, 64.05% wins and 153 segments. A conditional 3.0 20-day weight returned +174.34%, with 13.17% drawdown, 63.82% wins and 152 segments; restore 2.0. Reducing the 60-day momentum weight to 0.75 in the 3%-27% breadth-expansion band returned +179.10%, with 12.13% drawdown, 64.05% wins and 153 segments. A 20x score penalty for 20-day volatility above 3% reduced return to +162.06%, with 12.77% drawdown, 64.05% wins and 153 segments; remove it. A stronger prior-session flow score taper above 10% returned +166.18%, with 13.64% drawdown, 64.05% wins and 153 segments; remove it. The best legacy 4x2 settings remain the 20x MA20-extension penalty, 20-session breakout and original raw flow score. The slot_broker equal-sizing run returned +166.68%, with 14.70% drawdown, 61.54% wins and 169 segments; return remains unmet. A 10x penalty for 20-day volatility above 3% returned +190.10%, with 15.49% drawdown, 61.54% wins and 169 segments. A 20x penalty returned +191.21%, with 15.50% drawdown, 61.54% wins and 169 segments. A 30x stock-volatility penalty returned +191.97%, with 15.50% drawdown, 61.54% wins and 169 segments. A 50x volatility penalty returned +182.47%, with 15.56% drawdown, 61.54% wins and 169 segments; restore 30x. The 30x volatility penalty thresholded at 3.5% returned +191.03%, with 15.50% drawdown, 61.54% wins and 169 segments. Relaxing normal-market gates to 6%/12% only during 3%-27% ten-day breadth expansion returned +228.36%, with 15.67% drawdown, 64.20% wins and 176 segments; all constraints except return pass. Expansion-state floors of 5%/10% returned +174.38%, with 15.67% drawdown, 63.04% wins and 184 segments. Midpoint expansion floors of 5.5%/11% returned +219.16%, with 15.67% drawdown, 64.04% wins and 178 segments. Expansion-state floors of 6.5%/13% returned +187.84%, with 15.60% drawdown, 63.43% wins and 175 segments. Adding a soft RSI14 penalty reproduced +187.84%, with 15.60% drawdown, 63.43% wins and 175 segments; remove it. Restore the best expansion-state thresholds of 6%/12%. Deferring the two-close MA20 exit during 3%-27% breadth expansion returned +192.68%, with 15.65% drawdown, 66.08% wins and 171 segments. Widening the 40-day peak-loss exit to 20% during breadth expansion returned +257.38%, with 15.65% drawdown, 67.90% wins and 162 segments; other periods retained 16%. A 22% expansion-state peak-loss threshold returned +264.09%, with 15.65% drawdown, 67.70% wins and 161 segments. A 24% expansion-state peak-loss threshold reproduced +264.09%, with 15.65% drawdown, 67.70% wins and 161 segments; it did not trigger additional exits. A 30% expansion-state peak-loss threshold returned +249.21%, with 15.65% drawdown, 67.28% wins and 162 segments; restore 22%. Raising ordinary-trend take-profit to 12% during moderate breadth expansion returned +172.93%, with 15.68% drawdown, 65.13% wins and 152 segments. A 10% ordinary-trend take-profit during the 3%-27% breadth band returned +213.72%, with 15.68% drawdown, 65.41% wins and 159 segments; restore 8% across states. The 22% peak-loss setting had produced +264.09%. A 35% breadth-expansion upper bound returned +219.16%, with 15.62% drawdown, 65.45% wins and 165 segments. A 30% breadth-expansion upper bound returned +215.57%, with 15.62% drawdown, 66.87% wins and 163 segments; restore 27%. The 27% upper bound reproduced +264.09%, with 15.65% drawdown, 67.70% wins and 161 segments. Widening the non-expansion 40-session peak-loss exit to 18% returned +265.59%, with 14.25% drawdown, 67.50% wins and 160 segments. Widening it to 20% returned +237.73%, with 14.25% drawdown, 67.72% wins and 158 segments; restore 18%. Capping five-session market breadth below 95% returned +220.11%, with 13.13% drawdown, 70.83% wins and 144 segments; restore the uncapped 50% floor. Using a 60-session instead of 40-session rolling peak-loss window reproduced +265.59%, with 14.25% drawdown, 67.50% wins and 160 segments; restore 40 sessions. The subsequent 3x2, 55% breadth-floor and 7% expansion-return trials ran while lp_ma_60 had been accidentally calculated with a 40-session mean; their results (+255.64%, +113.76% and +78.50%) cannot isolate the tested parameter. Restore the 60-session MA and rerun the 7% expansion-return trial.",
}

STRATEGY_LIMITS: dict[str, int] = {}


def _compute_panel_features(
    df: pd.DataFrame,
    universe_eligible: np.ndarray | None,
    date_id_by_row: np.ndarray,
) -> pd.DataFrame:
    """Build causal stock-level trend, flow, breakout, and risk features."""
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    close = df["close"].astype(float)
    volume = df["volume"].astype(float)
    amount = df["amount"].astype(float)
    net_mf_amount = df["net_mf_amount"].astype(float)
    by_stock = df.groupby("stock_code", sort=False)

    close_by_stock = by_stock["close"]
    float_share_lag_1 = by_stock["float_share"].shift(1)
    total_share_lag_1 = by_stock["total_share"].shift(1)
    float_share_ratio_lag_1 = float_share_lag_1 / total_share_lag_1.where(total_share_lag_1 > 0.0)
    volume_by_stock = by_stock["volume"]
    ret_1 = close_by_stock.pct_change()

    out["lp_ret_20"] = close_by_stock.pct_change(20)
    out["lp_ret_60"] = close_by_stock.pct_change(60)
    out["lp_ret_120"] = close_by_stock.pct_change(120)

    out["lp_ma_20"] = close_by_stock.transform(lambda values: values.rolling(20, min_periods=20).mean())
    out["lp_previous_close"] = close_by_stock.shift(1)
    out["lp_ma_60"] = close_by_stock.transform(lambda values: values.rolling(60, min_periods=60).mean())
    out["lp_ma_20_lag_1"] = out["lp_ma_20"].groupby(df["stock_code"], sort=False).shift(1)

    out["lp_prior_close_high_20"] = close_by_stock.transform(
        lambda values: values.shift(1).rolling(20, min_periods=20).max()
    )
    out["lp_prior_volume_mean_20"] = volume_by_stock.transform(
        lambda values: values.shift(1).rolling(20, min_periods=20).mean()
    )
    out["lp_prior_volume_mean_60"] = volume_by_stock.transform(
        lambda values: values.shift(1).rolling(60, min_periods=45).mean()
    )
    out["lp_volatility_20"] = ret_1.groupby(df["stock_code"], sort=False).transform(
        lambda values: values.rolling(20, min_periods=15).std()
    )
    out["lp_peak_close_40"] = close_by_stock.transform(
        lambda values: values.rolling(40, min_periods=40).max()
    )
    out["lp_volume_ratio"] = volume / out["lp_prior_volume_mean_20"].replace(0.0, np.nan)
    prior_volume_contraction = out["lp_prior_volume_mean_20"] / out["lp_prior_volume_mean_60"].replace(0.0, np.nan)
    volume_release_multiple = out["lp_volume_ratio"] / prior_volume_contraction.replace(0.0, np.nan)
    out["lp_volume_release_score"] = np.log(volume_release_multiple.where(volume_release_multiple > 0.0))
    out["lp_peak_drawdown_40"] = close / out["lp_peak_close_40"] - 1.0
    out["lp_close_ma20_ratio"] = close / out["lp_ma_20"]

    eligible = (
        np.ones(len(df), dtype=bool)
        if universe_eligible is None
        else np.asarray(universe_eligible, dtype=bool)
    )
    date_ids = np.asarray(date_id_by_row, dtype=np.int64)
    if len(eligible) != len(df) or len(date_ids) != len(df):
        raise ValueError("panel eligibility and date IDs must align with the input rows")
    eligible_ret_60 = pd.Series(out["lp_ret_60"].to_numpy(copy=False), index=df.index).where(eligible)
    out["lp_ret_60_rank"] = eligible_ret_60.groupby(date_ids, sort=False).rank(method="average", pct=True)
    current_date_ids = pd.Series(date_ids, index=df.index)
    date_count = int(date_ids.max(initial=-1)) + 1
    ma60_values = out["lp_ma_60"].to_numpy(dtype=float, copy=False)
    close_values = close.to_numpy(dtype=float, copy=False)
    market_sample = eligible & np.isfinite(ma60_values)
    above_ma60 = market_sample & (close_values > ma60_values)
    sample_count = np.bincount(date_ids[market_sample], minlength=date_count)
    above_count = np.bincount(date_ids[above_ma60], minlength=date_count)
    breadth = np.divide(
        above_count,
        sample_count,
        out=np.full(date_count, np.nan, dtype=float),
        where=sample_count > 0,
    )
    breadth_smoothed = pd.Series(breadth).rolling(5, min_periods=3).mean().to_numpy()
    out["lp_market_breadth_5"] = breadth_smoothed[date_ids]
    breadth_10_sessions_ago = np.full(date_count, np.nan, dtype=float)
    if date_count > 10:
        breadth_10_sessions_ago[10:] = breadth_smoothed[:-10]
    breadth_change_10 = breadth_smoothed - breadth_10_sessions_ago
    out["lp_market_breadth_change_10"] = breadth_change_10[date_ids]

    volatility_values = out["lp_volatility_20"].to_numpy(dtype=float, copy=False)
    market_volatility_sample = eligible & np.isfinite(volatility_values)
    market_volatility_by_date = (
        pd.Series(volatility_values, index=df.index)
        .where(market_volatility_sample)
        .groupby(date_ids, sort=False)
        .median()
        .reindex(range(date_count))
        .to_numpy(dtype=float)
    )
    prior_market_volatility_p90 = (
        pd.Series(market_volatility_by_date)
        .shift(1)
        .rolling(60, min_periods=30)
        .quantile(0.90)
        .to_numpy()
    )
    market_volatility_stress = (
        np.isfinite(market_volatility_by_date)
        & np.isfinite(prior_market_volatility_p90)
        & (market_volatility_by_date > prior_market_volatility_p90)
    )
    out["lp_market_volatility_stress"] = market_volatility_stress[date_ids]

    previous_date_ids = current_date_ids.groupby(df["stock_code"], sort=False).shift(1)
    flow_ratio = (10.0 * net_mf_amount) / amount.where(amount > 0.0)
    contiguous_previous_session = previous_date_ids == (current_date_ids - 1)
    out["lp_ret_1"] = ret_1.where(contiguous_previous_session)
    flow_by_stock = flow_ratio.groupby(df["stock_code"], sort=False)
    previous_flow_ratio = flow_by_stock.shift(1)
    out["lp_flow_ratio_lag_1"] = previous_flow_ratio.where(contiguous_previous_session)
    out["lp_float_share_ratio_lag_1"] = float_share_ratio_lag_1.where(contiguous_previous_session)
    eligible_float_share_ratio = pd.Series(
        out["lp_float_share_ratio_lag_1"].to_numpy(copy=False), index=df.index
    ).where(eligible)
    out["lp_float_share_ratio_rank"] = eligible_float_share_ratio.groupby(date_ids, sort=False).rank(
        method="average", pct=True
    )

    breakout_distance = close / out["lp_prior_close_high_20"] - 1.0
    raw_priority = (
        0.75 * out["lp_ret_20"] + out["lp_ret_60"] + 0.10 * out["lp_ret_120"]
    ) / (out["lp_volatility_20"] + 0.029) + 0.1 * breakout_distance
    raw_priority += 1.0 * out["lp_flow_ratio_lag_1"].clip(lower=0.0, upper=0.20)
    raw_priority += 0.6 * (1.0 - out["lp_float_share_ratio_rank"]).fillna(0.5)
    raw_priority += 0.1 * out["lp_volume_release_score"].clip(lower=0.0, upper=1.0).fillna(0.0)
    extension_penalty = 20.0 * (out["lp_close_ma20_ratio"] - 1.06).clip(lower=0.0)
    raw_priority -= extension_penalty.fillna(0.0)
    volatility_penalty = 30.0 * (out["lp_volatility_20"] - 0.035).clip(lower=0.0)
    raw_priority -= volatility_penalty.fillna(0.0)
    out["lp_candidate_priority"] = raw_priority.replace([np.inf, -np.inf], np.nan).fillna(-1.0e12)
    out["lp_breakout_distance"] = breakout_distance
    return out


def _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    """Select trend-supported closing highs with unusually strong lagged flow."""
    out = df.copy()
    close = out["close"].astype(float)
    market_volatility_stress = out["lp_market_volatility_stress"].astype(bool)

    trend = (
        (close > out["lp_ma_20"])
        & (out["lp_ma_20"] > out["lp_ma_60"])
        & (out["lp_ret_60_rank"] >= 0.70)
    )
    market_filter = (
        (out["lp_market_breadth_5"] > 0.50)
       & (out["lp_market_breadth_change_10"] > -0.026)
    )
    breadth_expansion = (
        (out["lp_market_breadth_change_10"] >= 0.03)
        & (out["lp_market_breadth_change_10"] < 0.27)
    )
    normal_ret_20_floor = np.where(breadth_expansion, 0.07, 0.08)
    normal_ret_60_floor = np.where(breadth_expansion, 0.12, 0.15)
    normal_market_signal = (
        (out["lp_ret_20"] > normal_ret_20_floor)
        & (out["lp_ret_60"] > normal_ret_60_floor)
        & (out["lp_flow_ratio_lag_1"] > 0.045)
    )
    high_volatility_signal = (
        (out["lp_ret_20"] > 0.10)
        & (out["lp_ret_60"] > 0.20)
        & (out["lp_flow_ratio_lag_1"] > 0.05)
    )
    state_condition = (market_volatility_stress & high_volatility_signal) | (
        ~market_volatility_stress & normal_market_signal
    )
    confirmed_breakout = out["lp_breakout_distance"] > 0.0
    volume_confirmation = out["lp_volume_ratio"] >= 0.70
    daily_move_filter = out["lp_ret_1"] <= 0.075
    entry_extension = out["lp_close_ma20_ratio"] <= 1.095
    buy_cond = (
        trend
        & market_filter
        & (state_condition & confirmed_breakout)
        & volume_confirmation
        & daily_move_filter
        & entry_extension
    )
    buy_cond = buy_cond.fillna(False).astype(bool)

    below_ma20_today = close < out["lp_ma_20"]
    below_ma20_yesterday = out["lp_previous_close"] < out["lp_ma_20_lag_1"]
    strong_trend_runner = out["lp_ret_60"] > 0.46
    ma20_pullback_runner = out["lp_ret_60"] > 0.40
    below_ma20_today & (out["lp_ret_20"] < 0.08)
    exit_below_trend = (
        below_ma20_today & below_ma20_yesterday & ~ma20_pullback_runner & ~breadth_expansion
    )
    exit_broken_long_trend = close < out["lp_ma_60"]
    exceptional_runner = out["lp_ret_60"] > 0.70
    exit_take_profit = (
        exceptional_runner & (out["lp_close_ma20_ratio"] >= 1.35)
    ) | (
        strong_trend_runner
        & ~exceptional_runner
        & (out["lp_close_ma20_ratio"] >= 1.30)
    ) | (
        ~strong_trend_runner & (out["lp_close_ma20_ratio"] >= 1.08)
    )
    peak_loss_limit = np.where(breadth_expansion, -0.22, -0.18)
    exit_peak_loss = out["lp_peak_drawdown_40"] <= peak_loss_limit
    sell_cond = (
        exit_take_profit | exit_below_trend | exit_broken_long_trend | exit_peak_loss
    ).fillna(False).astype(bool)
    buy_cond &= ~sell_cond

    out["candidate_priority"] = out["lp_candidate_priority"].astype(float)
    return buy_cond, sell_cond, out


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION
    STRATEGY_LIMITS = STRATEGY_LIMITS

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        source = pd.DataFrame(
            {
                name: panel.column(name)
                for name in (
                    "trade_date",
                    "stock_code",
                    "open",
                    "high",
                    "low",
                    "close",
                    "volume",
                    "amount",
                    "net_mf_amount",
                    "float_share",
                    "total_share",
                )
            }
        )
        feature_frame = _compute_panel_features(
            source,
            panel.universe_eligible,
            panel.date_id_by_row,
        )
        feature_columns = {
            name: feature_frame[name].to_numpy(copy=True)
            for name in feature_frame.columns
            if name not in {"trade_date", "stock_code"}
        }
        return FeatureBatch(columns=feature_columns)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)
