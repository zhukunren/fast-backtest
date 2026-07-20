# Auditing LLM-Assisted Quantitative Code Search at Scale: Pre-Registration, Placebo Controls, and Multi-Fold Evidence in A-Share Factor Research

## Author Information

Author: Kunren Zhu

Affiliation: Soochow Securities Co., Ltd., China

Corresponding author: Kunren Zhu. Email: [to be completed]

Funding: This research received no external funding.

Conflict of interest: The author is an employee of Soochow Securities Co., Ltd. The author declares that the manuscript is an independent methodological research study and reports no other competing interests.

Acknowledgements: None.

Data availability: The experiments use the project's configured historical A-share market data source. The current submission package is frozen at the local market-data endpoint `2026-06-02`; the core Q2 audit uses the pre-existing chronological evidence through `2026-04-30`, and a short post-freeze monitoring window from `2026-05-01` to `2026-06-02` is reported separately. Reproduction commands, candidate definitions, audit records, summary tables, and generated figures are preserved in the accompanying repository outputs described in the Reproducibility section.

## Abstract

Large language models (LLMs) are now able to write executable code for quantitative factor research, but an attractive backtest obtained through interactive prompting is difficult to interpret. The same historical data may have shaped prompts, repairs, parameter choices, and final candidate selection. This study tests an audit protocol for LLM-assisted code search in A-share equity factor research. The protocol combines candidate pre-registration, chronological train/validation/test splits, multi-fold evaluation, random placebo rankings, larger-universe replication, and post-selection robustness checks. We evaluate initial Codex-generated factors, a pre-registered Codex candidate block, benchmark and hand-designed factors, 100 deterministic placebo rankings, and a local Qwen/Claude extension that separates direct code generation from formula-specification compilation. The initial five Codex factors are weak: only 1 of 15 fold-level runs passes the validation gate and none passes the strict out-of-sample diagnostic. The pre-registered ten-candidate Codex block is stronger, with three factors passing strict diagnostics in all three folds; those selected factors then pass 9 of 9 strict checks in a 1000-stock replication and 54 of 54 checks in a TopN/holding-period robustness matrix. The Qwen/Claude strict-direct audit accepts 0 of 60 direct-code attempts, while the deterministic formula compiler accepts 20 compiled candidates, several with mean test RankIC above 0.04. Placebo results limit the interpretation: 22 of 100 random rankings pass strict diagnostics despite near-zero mean test RankIC, and a short post-freeze monitoring window through `2026-06-02` is negative on mean future-window return for all main groups. The evidence supports a methodological claim: LLM-assisted factor search can produce robust historical candidates, but credible use requires pre-registration, placebo comparison, implementation-boundary labels, and explicit treatment of multiple testing and post-selection risk.

Keywords: large language models; quantitative finance; backtest overfitting; factor investing; pre-registration; placebo control; Codex; formula compiler; A-share market

## 1. Introduction

LLM-based coding agents have made quantitative research faster to prototype. A researcher can ask a system such as Codex to implement a factor, run the factor through an existing backtest stack, read the results, and request another version. That loop is useful for engineering, but it also changes the evidentiary status of the backtest. Once prompts, code repairs, factor definitions, and portfolio settings are influenced by observed historical performance, the historical sample is part of the search process rather than a clean test.

Quantitative finance already has language for this risk. Data snooping, multiple testing, and backtest overfitting have long affected empirical asset pricing and trading-system research (White, 2000; Bailey et al., 2017; Arnott et al., 2019). LLM-assisted code generation adds scale and opacity. One interactive session can create many candidate factors, correct failed implementations, alter lookback windows, and retain the historically best variant. The number of effective trials can therefore exceed the number of candidates reported in the final manuscript.

The motivating observation is practical rather than speculative: Codex can generate executable factor code, and some generated candidates can look strong historically. The research question is how to evaluate that output without confusing executability, historical return, predictive ranking evidence, and post-selection stability. A useful coding assistant is not automatically a source of valid alpha evidence; the validation protocol has to make that distinction explicit.

The empirical setting is A-share cross-sectional factor research. Each candidate module produces a `factor_score` from OHLCV-derived historical data. The score is evaluated by RankIC and ICIR over chronological train, validation, and test segments, then converted into TopN portfolio backtests under a fixed transaction-cost setting. The main audit uses three chronological folds, 500-stock screening, a 1000-stock replication for selected factors, 100 deterministic random placebo rankings, and a TopN/holding-period robustness matrix.

Four evidence classes are kept separate. Initial Codex candidates represent ordinary generated factors before a larger candidate budget is fixed. A pre-registered Codex block adds ten candidate definitions before their first full evaluation. Selected candidates from that block are then checked in a larger replication and a 54-run robustness matrix. Deterministic placebo factors estimate how often random rankings can appear attractive under the same pipeline.

The evidence is deliberately mixed. The initial five Codex candidates are weak: 1 of 15 fold-level runs passes the validation gate and none passes the strict out-of-sample diagnostic. The pre-registered Codex block is stronger: 11 of 30 runs pass the validation gate, 10 pass strict diagnostics, and three factors pass in all three folds. Those selected factors pass 9 of 9 strict checks in the 1000-stock replication and 54 of 54 checks in the robustness matrix. Placebo behavior prevents a stronger claim. Random rankings produce positive cumulative return in 51 of 100 runs and strict out-of-sample passes in 22 of 100 runs despite near-zero mean test RankIC.

A candidate-level search-budget diagnostic gives a more precise interpretation. The selected Codex Top3 have mean test RankIC of 0.0468, compared with 0.0064 for the best three placebo candidates. In 5000 without-replacement placebo budget simulations, no placebo budget from 5 to 100 candidates reaches the selected Codex Top3 threshold. This supports a historical search-efficiency claim, not a production-alpha claim.

After the candidate set and selection rule were frozen, the local market database was extended to `2026-06-02`. A short monitoring run from `2026-05-01` to `2026-06-02` is included without tuning. Mean future-window return is negative for selected Codex, baseline, benchmark, and placebo groups, while one selected Codex factor retains positive RankIC/ICIR diagnostics. This monitoring result limits the trading interpretation and illustrates the role of the audit: historically robust candidates may remain research objects, but unfavorable fresh monitoring blocks promotion to production-alpha evidence.

The contribution is an auditable evaluation layer for LLM-assisted quantitative code search. It combines candidate registries, fold definitions, fixed reproduction commands, placebo distributions, search-budget diagnostics, and implementation-boundary labels. The local Qwen/Claude extension sharpens the last point: strict direct-code generation produces no accepted executable snippets in the tested setting, while formula specifications compiled by a deterministic project-side compiler produce accepted candidates. Direct model code and compiled formula specifications therefore carry different evidentiary meanings.

This framing also clarifies the relation to QuantEvolver-style systems. Reinforcement fine-tuning may improve factor-generation efficiency, but generated factors still need evidence classes, placebo comparisons, and future-unseen confirmation. The present study supplies that audit layer rather than a new factor generator.

## 2. Related Literature

This study sits at the intersection of backtest overfitting, empirical asset-pricing validation, and LLM-assisted financial code generation. The data-snooping literature provides the statistical foundation. Lo and MacKinlay (1990) show that empirical asset-pricing tests can be biased when test statistics and portfolios are shaped by properties discovered in the same data. Sullivan et al. (1999) apply bootstrap-based data-snooping adjustment to technical trading rules, and White's Reality Check formalizes the problem that the best-performing rule among many searched rules may not be genuinely superior once the search process is considered (White, 2000). Hansen's superior predictive ability test further addresses weaknesses of the original reality-check framework when many poor alternatives are included (Hansen, 2005). Bailey et al. (2017) discuss the probability of backtest overfitting and show how repeated testing can produce misleading performance estimates. Arnott et al. (2019) emphasize that machine-learning-era backtesting requires strong protocols, careful out-of-sample design, and skeptical interpretation of historical success. Harvey et al. (2016) make the same point in the factor-zoo setting by showing that multiple testing materially raises the hurdle for credible factor discovery.

The recent financial-LLM literature documents rapid growth in language-model applications to financial tasks. Domain-specialized systems such as BloombergGPT and FinGPT demonstrate that finance-specific corpora, data pipelines, and adaptation strategies can materially affect model behavior in financial applications (Wu et al., 2023; Yang et al., 2023; Liu et al., 2023). Surveys of financial LLMs discuss applications in financial text analysis, decision support, data extraction, and agentic workflows (Lee et al., 2024; Nie et al., 2024). Empirical studies also examine whether general LLMs can extract return-relevant information from news and financial text (Lopez-Lira and Tang, 2023). Benchmark papers such as FinBen, QuantEval, and QuantCode-Bench evaluate financial reasoning, quantitative problem solving, and code-generation capabilities (Xie et al., 2024; Kang et al., 2026; Khoroshilov et al., 2026). Trading-agent and program-search frameworks show how LLMs can be embedded in multi-agent investment or trading systems and automated strategy discovery loops (Xiao et al., 2024; Siper et al., 2025). Code-generation studies for trading strategies provide additional evidence that executable financial code is an important evaluation target for LLMs (Noguer i Alonso and Dupouy, 2024).

The closest recent work is QuantEvolver, a reinforcement fine-tuning framework for LLM-based alpha factor discovery (Zhang et al., 2026). QuantEvolver argues that long prompt-level generation-evaluation-feedback loops suffer from context explosion, inference cost, feedback drift, candidate redundancy, and search stagnation. Its solution is to convert executable quantitative evaluation into policy updates: a Miner LLM generates Factor DSL expressions, Regime Backtest evaluates them, a Diversity-Complementarity Reward shapes training, and high-quality factors accumulate in a Mined Factor Database. This paper does not fine-tune an LLM and does not claim to reproduce QuantEvolver. Instead, it studies the evidence-governance layer that remains necessary even when factor generation is automated: candidate registration, placebo search-budget comparison, post-selection labeling, and future unseen confirmation.

However, LLM code generation creates a specific validation challenge. A coding agent can generate a complete strategy, run it, inspect errors, repair code, and revise the candidate. From an engineering perspective, this is a strength. From an empirical-finance perspective, every feedback loop may consume degrees of freedom. If the same historical period is repeatedly inspected, it cannot later be treated as clean unseen evidence. This is especially important when the LLM is used not only to implement a human-specified formula, but also to propose new formulas or optimize strategy structure.

This paper differs from benchmark-oriented LLM studies in three ways. First, it evaluates LLM-generated code inside a functioning backtest and factor-research pipeline rather than through standalone code-generation tasks. Second, it treats random-placebo behavior as a central empirical baseline, not as an optional robustness check. Third, it explicitly distinguishes pre-registered screening evidence from post-selection robustness evidence. This distinction matters because selected candidates can be stable across parameter settings yet still require future unseen confirmation before being claimed as production alpha. The paper therefore connects the financial-LLM literature with the data-snooping and factor-zoo literatures: the problem is not only whether an LLM can write code, but whether the resulting empirical evidence remains credible after many implicit trials.

## 3. Audit Framework and Research Design

### 3.1 Proposed Audit Framework

The proposed audit framework has five stages. First, candidate generation must be separated from candidate evaluation. The code agent may generate factor modules, but the candidate set, evaluation window, portfolio settings, and exclusion rules must be recorded before the first full evaluation whenever the evidence is intended to support a research claim. Second, every candidate must pass implementation checks that are independent of economic performance: date sorting before rolling operations, required-column validation, no duplicate trade dates, and no use of future returns in the score. Third, candidates are evaluated through chronological train, validation, and test splits using both ranking diagnostics and portfolio diagnostics. Fourth, candidate groups are compared with benchmark, baseline, and deterministic random placebo controls. Fifth, the evidentiary status of each result is labeled as initial screening, pre-registered screening, selected-candidate replication, post-selection robustness, or future unseen confirmation.

This framework intentionally avoids treating all successful historical runs as equivalent. A factor that passes a single inspected holdout is weaker than a factor that passes a pre-registered three-fold screen. A factor selected from a pre-registered screen and then tested across TopN and holding-period settings provides useful stability evidence, but that evidence remains post-selection. A final alpha-discovery claim requires either a future unseen window or a historical test that was frozen before the relevant outcomes were inspected. The framework therefore converts an interactive LLM workflow into an auditable sequence of evidence classes.

### 3.2 System and Factor Interface

The experiments are implemented in the project's factor and TopN backtesting framework. Each factor module exposes a `build_factor(df)` function that receives a stock-level historical data frame and returns a `factor_score`. The factor code normalizes columns, parses trade dates, sorts data by `trade_date`, validates required columns, and computes scores using only historical or same-day OHLCV-derived quantities available at score calculation time. This interface is intentionally simple: it allows generated and hand-designed factors to be evaluated under the same pipeline.

The factor score is evaluated as a cross-sectional ranking signal. The primary information coefficient metric is RankIC at horizon 5. For each chronological split, the system reports mean RankIC and ICIR. A validation gate is passed when validation evidence satisfies the configured quality rule. A stricter out-of-sample diagnostic requires the validation gate plus positive test RankIC and positive test ICIR. The strict diagnostic is not a full hypothesis test, but it provides a transparent pass/fail audit criterion that can be compared across baselines, Codex candidates, and placebo factors.

The portfolio layer translates factor scores into TopN trading strategies. On each rebalance date, the highest-ranked candidates are selected subject to the configured TopN and holding-period rules. The primary portfolio setting uses TopN=10, holding period=5, and transaction costs enabled. Robustness diagnostics later vary TopN and holding period.

### 3.3 Chronological Folds

The main multi-fold design uses three chronological folds:

1. Fold 1: 2021-01-04 to 2023-12-29, with training ending 2021-12-31 and validation ending 2022-12-30.
2. Fold 2: 2022-01-04 to 2024-12-31, with training ending 2022-12-30 and validation ending 2023-12-29.
3. Fold 3: 2023-01-03 to 2026-04-30, with training ending 2024-12-31 and validation ending 2025-12-31.

The 2026-01-01 to 2026-04-30 segment had already been inspected earlier in the project. It is therefore treated as diagnostic evidence, not as a fresh unseen test for newly optimized candidates. This boundary is important. The paper's strongest claim is not that the selected Codex factors are production-ready alpha signals. The stronger and safer claim is that an LLM-assisted research process can be audited, and that selected candidates can be subjected to transparent pre-registration, placebo comparison, and post-selection robustness evaluation.

### 3.4 Candidate Groups

The study evaluates several candidate groups:

Benchmark factors include deterministic random rankings and constant-score controls where applicable. Hand-designed baseline factors include short-term reversal and low-volatility factors. Initial Codex factors are the first five generated candidates used in the earlier manuscript stage. The pre-registered Codex set contains ten additional candidates fixed before their first 500-stock three-fold evaluation. The selected Codex group contains the three pre-registered candidates that passed strict out-of-sample diagnostics in all three initial folds. These selected candidates are then evaluated in 1000-stock replication and robustness settings.

The ten pre-registered candidates are:

1. `codex_q2_intraday_reversal_liquidity_v1`
2. `codex_q2_vol_adjusted_momentum_v1`
3. `codex_q2_volume_price_divergence_v1`
4. `codex_q2_gap_reversal_stability_v1`
5. `codex_q2_low_vol_quality_trend_v1`
6. `codex_q2_turnover_shock_reversal_v1`
7. `codex_q2_drawdown_recovery_v1`
8. `codex_q2_range_contraction_momentum_v1`
9. `codex_q2_liquidity_adjusted_reversal_v1`
10. `codex_q2_price_efficiency_stability_v1`

The registry is stored at `research/paper_experiments/Q2_CODEX_CANDIDATE_REGISTRY.md`. It records the candidate list, contamination boundary, first evaluation batch, and follow-up evidence. Candidate code was not modified after inspecting the first evaluation result.

### 3.5 Placebo Controls

The deterministic random placebo factors use pseudo-random scores generated from stock code, trade date, and seed. They do not use price information and are not candidates for optimization. Their purpose is to estimate how often random cross-sectional rankings can produce apparently attractive TopN results under the same evaluation and portfolio pipeline.

The placebo distribution uses 100 seeds under the 500-stock Fold 1 setting. This does not exhaust the full search space of possible random rankings, but it provides a practical false-discovery reference. If random placebo factors frequently pass validation gates or produce positive returns, then attractive LLM-generated backtests must be interpreted with greater caution.

### 3.6 Scale-Up and Robustness

After the 500-stock pre-registered evaluation, three Codex candidates pass strict out-of-sample diagnostics in all three folds. These selected candidates are evaluated in two follow-up experiments.

First, a 1000-stock core replication evaluates the three selected Codex factors, deterministic random benchmark, and two baseline factors across the same three folds, using TopN=10 and holding period=5. This tests whether the selected Codex factors remain viable when the stock universe is expanded.

Second, a 500-stock robustness matrix evaluates the selected Codex factors across three folds, TopN values of 10 and 20, and holding periods of 3, 5, and 10 days. This produces 54 runs. Because these factors were selected after the pre-registered 500-stock screen, the robustness matrix is post-selection stability evidence. It should not be interpreted as an independent discovery test.

### 3.7 Multiple-Testing and False-Discovery Interpretation

The study treats multiple testing as an evidentiary design problem rather than as an after-the-fact nuisance. The candidate-generation process contains at least three layers of multiplicity: multiple Codex-generated factor definitions, multiple chronological folds, and multiple portfolio settings. The final selected Codex factors are not interpreted as independent discoveries simply because they pass many related diagnostics. Instead, the paper classifies evidence into pre-registered screening evidence, selected-candidate replication evidence, and post-selection robustness evidence.

The 100-seed placebo distribution provides an empirical false-discovery benchmark for the strict diagnostic. Under the same pipeline, 22 of 100 deterministic random placebo runs pass the strict out-of-sample rule. This implies that a single strict pass has a substantial empirical false-positive risk in this environment. A simple uncorrected pass/fail threshold is therefore inadequate for discovery claims. In the pre-registered ten-candidate screen, the relevant evidence is not an isolated pass, but repeated fold-level behavior: three Codex candidates pass strict diagnostics in all three folds. If the placebo strict-pass rate of 0.22 were treated as an independent per-run false-pass probability, the chance of three strict passes for one candidate would be approximately 0.22^3 = 0.0106. This calculation is only a rough diagnostic because fold outcomes, factor families, and market regimes are not independent. It is not reported as a formal p-value.

For this reason, the paper uses a conservative interpretation hierarchy. First, single-run TopN returns are treated as descriptive only. Second, validation-gate and strict-OOS pass counts are compared with the placebo distribution. Third, the 1000-stock replication is used to test whether selected candidates retain signal under a larger universe. Fourth, the robustness matrix is reported as post-selection stability, not as fresh discovery evidence. A final alpha-discovery paper would require a frozen future-window test and formal family-wise or false-discovery-rate adjustment, such as Bonferroni-style or Benjamini-Hochberg false-discovery-rate procedures (Benjamini and Hochberg, 1995), once candidate-level p-values or bootstrap-based inference statistics are finalized.

### 3.8 Evidence Ledger and Mined-Factor Database

To make the audit trail machine-readable, the project builds a mined-factor database from the frozen Q2 summary. Each factor or placebo candidate receives a stable `factor_id`, generator label, source block, evidence class, formula-family tag, completed-run count, strict-OOS pass rate, positive-return rate, mean test RankIC, mean cumulative return, code hash where applicable, contamination boundary, and a reward-style score for search triage.

The database is inspired by QuantEvolver's Mined Factor Database, but its purpose is different. In QuantEvolver, mined factors support reinforcement fine-tuning. In this paper, the mined-factor database supports auditability. It records what was generated, when it was first evaluated, which evidence class it belongs to, and whether it is a placebo, baseline, pre-registered candidate, selected replication, or post-selection robustness result.

The reward score is deliberately not a discovery p-value. It combines RankIC magnitude, strict-OOS stability, positive-return frequency, and a small return bonus/penalty. Its function is governance: to prioritize candidates for future frozen evaluation and to make the search process inspectable. Any reward computed from the inspected historical window inherits the same contamination boundary and cannot be used as fresh alpha evidence.

### 3.9 Search-Budget Diagnostic

The QuantEvolver paper motivates an additional diagnostic: LLM alpha discovery should be analyzed as a search process, not as a single code-generation event. The project therefore adds a search-budget analysis that compares candidate-level Codex outcomes with placebo Top-K outcomes under increasing random search budgets.

The diagnostic reads the frozen Q2 summary and does not rerun backtests or modify factors. It aggregates factor-level results by source, counts candidates that pass strict diagnostics in all completed folds, and computes candidate-level mean test RankIC. It then repeatedly samples without replacement from the 100 placebo candidates under budgets of 5, 10, 30, 50, and 100. For each budget, the diagnostic records the expected best RankIC, Top3 mean RankIC, strict-pass counts, and the probability that placebo Top3 performance reaches the selected Codex Top3 threshold. This design directly addresses the concern that a successful LLM factor may be only a probability-of-search artifact.

### 3.10 Local Multi-LLM Spec-V3 Extension

To test whether the audit protocol is limited to Codex, the project adds a local Qwen/Claude extension. The extension is not a direct comparison between a full coding agent and bare LLMs. Instead, it separates three implementation statuses.

First, `ok` denotes direct executable pandas snippets produced by the model. These snippets must include `raw_features`, `factor_logic`, and `factor_cleanup`, and `factor_logic` must assign `df["factor_score"]`. Second, `compiled_from_formula_spec` denotes a formula or factor specification produced by the model and converted into executable code by a deterministic project-side formula compiler. Third, `auto_wrapped_from_metadata` denotes the earlier broad fallback wrapper used in the formal10 smoke experiment; this status is not used for Spec-V3 evidence.

The strict-direct audit asks Qwen and Claude for direct executable JSON snippets under a fixed schema. Both models are run for 30 attempts, with formula-signature de-duplication enabled. A candidate is accepted only if it satisfies the direct snippet schema, passes static checks, and compiles. The purpose is to measure direct-code compliance, not trading performance.

Because the strict-direct audit produces no accepted direct snippets, Spec-V3 adds a transparent formula-specification compiler. The compiler maps model-provided formula specifications into a scheduled set of auditable formula families, such as liquidity-adjusted reversal, gap exhaustion, range contraction with volume, volatility-regime momentum, price-efficiency stability, drawdown recovery quality, turnover shock reversal, volume-price divergence, overnight-intraday disagreement, and breakout-failure diagnostics. Each compiled candidate receives a formula signature based on direction and executable formula text. De-duplication is enforced within provider before evaluation. This design avoids counting multiple files with identical formula content as independent candidates.

Spec-V3 should therefore be interpreted as formula-specification generation plus deterministic compilation, not direct LLM code generation. It is included to stress-test the audit framework's ability to label implementation boundaries and to detect candidate-count inflation.

### 3.11 Post-Freeze Monitoring Window

The local market database was later updated through `2026-06-02`. To use the new data without changing the paper's evidentiary boundary, the project adds one short monitoring experiment. The candidate code, selected-candidate list, TopN setting, holding period, and transaction-cost setting are held fixed. The monitoring fold runs from `2025-01-01` to `2026-06-02`, with training ending `2025-12-31` and validation ending `2026-04-30`. The future-window summary then reads only the TopN curve segment from `2026-05-01` to `2026-06-02`.

The monitored groups are the deterministic-random benchmark, two human baselines, the three selected Codex factors, and a 30-seed deterministic placebo set. The purpose is not to re-rank or re-select factors. It is to report what happened after the previously inspected `2026-04-30` boundary while preserving the rule that new data must not be used for prompt repair, code changes, or parameter tuning.

Because the window is short, contains only the newly available trading days up to the local endpoint, and is now inspected in the manuscript, it is labeled `post-freeze monitoring` rather than final future-unseen alpha confirmation.

### 3.12 Pre-Registered Future Confirmation Protocol

The absence of a longer future-unseen window is not solved by re-labeling existing evidence. It is therefore stated as an explicit protocol requirement for any future alpha-discovery claim. After the `2026-06-02` package endpoint, the selected candidates, factor code, portfolio settings, transaction-cost flag, universe construction rule, and evaluation scripts should remain frozen. No prompt repair, parameter tuning, factor re-selection, or universe change should be made after observing later outcomes.

The proposed confirmation window begins after `2026-06-02`, with the exact start date determined by the next available trading day in the local calendar. A minimum monitoring horizon of three to six months is recommended for an interim check, and six to twelve months is preferred for a stronger alpha-discovery submission. The pre-specified pass conditions should include positive future-window RankIC, positive ICIR, positive strategy return or excess return under transaction costs, and performance that remains materially above the contemporaneous placebo or benchmark distribution. These criteria should be evaluated as a package; a single positive statistic should not upgrade the evidence class.

The current manuscript does not claim to satisfy this protocol. Instead, it freezes the present evidence package and defines the rule by which later data could upgrade, weaken, or reject the selected candidates. This turns the missing longer future window into an explicit boundary rather than an implicit weakness.

### 3.13 Reproducibility

The Q2 summary is stored at:

`output/paper_experiments/q2_summary/20260529_002416/`

The Q2 publication assets are stored at:

`output/paper_experiments/q2_publication_assets/20260529_003505/`

The post-freeze monitoring summary is stored at:

`output/paper_experiments/q2_future_holdout_summary_20260602/20260604_115623/`

The main reproduction commands are recorded in:

`research/paper_experiments/REPRO_COMMANDS.md`

The principal entry points are:

```powershell
python -m research.paper_experiments.run_robustness_matrix
python -m research.paper_experiments.run_placebo_random_seeds
python -m research.paper_experiments.q2_summary
python -m research.paper_experiments.build_q2_publication_assets
python -m research.paper_experiments.run_q2_search_budget
python -m research.paper_experiments.build_factor_mining_database
python -m research.paper_experiments.generate_llm_factor_candidates
python -m research.paper_experiments.summarize_future_holdout
```

## 4. Results

### 4.1 Evidence Block Summary

Table 1 summarizes the evidence blocks. The initial Codex group performs poorly: 15 completed runs, only 1 validation-gate pass, and no strict out-of-sample pass. The pre-registered Codex group is materially stronger: 30 runs, 11 validation-gate passes, 10 strict out-of-sample passes, and 14 positive-return runs. The selected Codex factors pass all 9 strict checks in the 1000-stock replication and all 54 strict checks in the robustness matrix. The placebo group remains a major caution: 22 of 100 random placebo runs pass strict out-of-sample diagnostics despite near-zero mean test RankIC.

**Table 1. Evidence block summary**

| Source | Runs | Completed | Val Gate | Strict OOS | Strict Rate | Positive Return | Mean Return | Mean Test RankIC |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| baseline | 7 | 7 | 7 | 7 | 1.0000 | 2 | -0.0277 | 0.0626 |
| baseline_1000_core | 6 | 6 | 6 | 6 | 1.0000 | 1 | -0.1049 | 0.0679 |
| benchmark | 2 | 2 | 2 | 0 | 0.0000 | 1 | -0.0421 | -0.0078 |
| benchmark_1000_core | 3 | 3 | 1 | 0 | 0.0000 | 1 | -0.0783 | -0.0042 |
| codex_1000_core | 9 | 9 | 9 | 9 | 1.0000 | 6 | 0.2114 | 0.0467 |
| codex_initial | 15 | 15 | 1 | 0 | 0.0000 | 4 | -0.1816 | -0.0436 |
| codex_preregistered | 30 | 30 | 11 | 10 | 0.3333 | 14 | -0.1005 | -0.0066 |
| codex_robustness | 54 | 54 | 54 | 54 | 1.0000 | 24 | 0.0087 | 0.0468 |
| placebo | 100 | 100 | 49 | 22 | 0.2200 | 51 | 0.0225 | -0.0003 |

Figure 1 visualizes strict out-of-sample pass rates across evidence blocks. The contrast between the initial Codex group and the selected Codex follow-ups is substantial. However, the placebo strict-pass rate of 22% shows that simple pass/fail diagnostics can be fooled by random rankings, especially after repeated search.

**Figure 1. Strict OOS pass rates by evidence block**

![Figure 1. Strict OOS pass rates by evidence block](../../output/paper_experiments/q2_publication_assets/20260529_003505/figures/fig_q2_strict_oos_rates.png)

High-resolution source files: `output/paper_experiments/q2_publication_assets/20260529_003505/figures/fig_q2_strict_oos_rates.png` and `output/paper_experiments/q2_publication_assets/20260529_003505/figures/fig_q2_strict_oos_rates.pdf`.

### 4.2 Initial Codex Candidates versus Pre-Registered Codex Candidates

The first substantive result is that the Codex conclusion depends strongly on the candidate-generation and registration regime. The initial five Codex candidates are weak. They are executable, but execution is not sufficient evidence. Only one of fifteen fold-level runs passes the validation gate, and no run passes the strict diagnostic.

The pre-registered ten-candidate set produces a different picture. Three factors pass strict diagnostics in all three folds:

- `codex_q2_intraday_reversal_liquidity_v1`
- `codex_q2_gap_reversal_stability_v1`
- `codex_q2_range_contraction_momentum_v1`

This result is important because it reconciles two observations that might otherwise seem contradictory. On one hand, unstructured or weakly registered Codex outputs can fail under audit. On the other hand, Codex can generate historically robust candidates when a larger candidate budget is evaluated under a fixed protocol. The appropriate interpretation is not "Codex fails" or "Codex discovers alpha", but "Codex requires evidence governance."

### 4.3 1000-Stock Core Replication

The 1000-stock replication expands the stock universe and evaluates the selected Codex candidates against benchmark and baseline controls. The selected Codex group passes all 9 strict out-of-sample checks and has positive average cumulative return. The deterministic random benchmark has no strict pass in the 1000-stock replication and near-zero mean test RankIC.

**Table 2. Key factor summary**

| Source | Factor | Runs | Val Gate | Strict OOS | Positive Return | Mean Return | Mean Test RankIC |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| baseline_1000_core | low_volatility | 3 | 3 | 3 | 0 | -0.1708 | 0.0751 |
| baseline_1000_core | short_term_reversal | 3 | 3 | 3 | 1 | -0.0390 | 0.0607 |
| benchmark_1000_core | deterministic_random | 3 | 1 | 0 | 1 | -0.0783 | -0.0042 |
| codex_1000_core | codex_q2_gap_reversal_stability_v1 | 3 | 3 | 3 | 2 | 0.5701 | 0.0363 |
| codex_1000_core | codex_q2_intraday_reversal_liquidity_v1 | 3 | 3 | 3 | 3 | 0.1468 | 0.0781 |
| codex_1000_core | codex_q2_range_contraction_momentum_v1 | 3 | 3 | 3 | 1 | -0.0828 | 0.0257 |
| codex_preregistered | codex_q2_gap_reversal_stability_v1 | 3 | 3 | 3 | 2 | 0.0532 | 0.0424 |
| codex_preregistered | codex_q2_intraday_reversal_liquidity_v1 | 3 | 3 | 3 | 2 | 0.0642 | 0.0744 |
| codex_preregistered | codex_q2_liquidity_adjusted_reversal_v1 | 3 | 1 | 1 | 2 | 0.0847 | -0.0140 |
| codex_preregistered | codex_q2_range_contraction_momentum_v1 | 3 | 3 | 3 | 2 | -0.0550 | 0.0235 |
| codex_robustness | codex_q2_gap_reversal_stability_v1 | 18 | 18 | 18 | 12 | 0.1539 | 0.0424 |
| codex_robustness | codex_q2_intraday_reversal_liquidity_v1 | 18 | 18 | 18 | 9 | 0.0469 | 0.0744 |
| codex_robustness | codex_q2_range_contraction_momentum_v1 | 18 | 18 | 18 | 3 | -0.1748 | 0.0235 |

The most stable selected factor is `codex_q2_intraday_reversal_liquidity_v1`. It passes all three folds, has positive cumulative return in all three 1000-stock folds, and has mean test RankIC of 0.0781. The gap reversal-stability factor has the highest mean return, driven by a large maximum return in one fold. The range contraction-momentum factor has positive RankIC evidence but weaker TopN return.

**Figure 2. Selected Codex factor replication and robustness**

![Figure 2. Selected Codex factor replication and robustness](../../output/paper_experiments/q2_publication_assets/20260529_003505/figures/fig_q2_selected_codex_summary.png)

High-resolution source files: `output/paper_experiments/q2_publication_assets/20260529_003505/figures/fig_q2_selected_codex_summary.png` and `output/paper_experiments/q2_publication_assets/20260529_003505/figures/fig_q2_selected_codex_summary.pdf`.

### 4.4 Robustness Matrix

The selected Codex factors are evaluated across three folds, TopN values of 10 and 20, and holding periods of 3, 5, and 10 days. All 54 runs pass the validation gate and strict out-of-sample diagnostic. This is strong stability evidence for the ranking component of the selected factors.

**Table 3. Robustness settings**

| TopN | Hold Days | Runs | Val Gate | Strict OOS | Positive Return | Mean Return | Mean Test RankIC |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 | 3 | 9 | 9 | 9 | 3 | -0.0680 | 0.0468 |
| 10 | 5 | 9 | 9 | 9 | 6 | 0.0208 | 0.0468 |
| 10 | 10 | 9 | 9 | 9 | 3 | 0.0726 | 0.0468 |
| 20 | 3 | 9 | 9 | 9 | 3 | -0.1180 | 0.0468 |
| 20 | 5 | 9 | 9 | 9 | 6 | 0.0791 | 0.0468 |
| 20 | 10 | 9 | 9 | 9 | 3 | 0.0653 | 0.0468 |

The robustness result should be interpreted carefully. Because the three factors were selected after the pre-registered screen, the robustness matrix is not an independent discovery test. It is a post-selection stability audit. Its value is that it shows the selected factors are not fragile to small changes in TopN or holding period. It does not remove the need for future unseen validation.

### 4.5 Placebo Distribution

The 100-seed placebo distribution is central to the interpretation. The random placebo group has mean test RankIC of -0.0003, as expected for random scores. Nevertheless, 51 of 100 placebo runs have positive cumulative return, 49 pass the validation gate, and 22 pass strict out-of-sample diagnostics. The maximum placebo cumulative return is 0.8039.

**Figure 3. 100-seed random placebo return distribution**

![Figure 3. 100-seed random placebo return distribution](../../output/paper_experiments/q2_publication_assets/20260529_003505/figures/fig_q2_placebo_return_distribution.png)

High-resolution source files: `output/paper_experiments/q2_publication_assets/20260529_003505/figures/fig_q2_placebo_return_distribution.png` and `output/paper_experiments/q2_publication_assets/20260529_003505/figures/fig_q2_placebo_return_distribution.pdf`.

This result has two implications. First, TopN return alone is not a reliable discovery criterion. A random ranking can occasionally align with favorable market paths, rebalance timing, or universe composition. Second, even RankIC-based diagnostics can produce non-trivial pass rates under repeated trials. The placebo strict-pass rate of 22% means that any large-scale candidate search must report candidate counts, selection rules, and post-selection status.

The high placebo pass rate is not treated as a nuisance result. It is a property of the tested evaluation environment. The TopN portfolio is concentrated, rebalance outcomes can be affected by short market regimes, and the strict diagnostic uses simple signs of RankIC and ICIR rather than a fully adjusted hypothesis test. In finite samples, random cross-sectional rankings can produce positive realized returns or positive RankIC signs through calendar timing, cross-sectional noise, universe composition, and overlapping holdings. This explains why the placebo group can pass a simple strict diagnostic even when its average test RankIC is approximately zero. The appropriate response is not to discard placebo outcomes, but to use them as the empirical false-pass baseline for selection-adjusted interpretation.

### 4.6 Empirical Multiple-Testing Diagnostics

Table 4 reports an empirical multiple-testing diagnostic using the placebo strict-OOS pass rate as the false-pass baseline. The one-sided binomial p-value asks how likely it would be to observe at least the reported number of strict-OOS passes if each run had the placebo strict-pass probability of 0.22. The table also reports Bonferroni-adjusted p-values and Benjamini-Hochberg false-discovery-rate q-values across the non-placebo evidence blocks. This is not a substitute for a future unseen test, because selected-candidate runs and robustness settings are not fully independent. It does, however, make the false-discovery benchmark explicit.

**Table 4. Empirical inference against placebo strict-pass baseline**

| Source | Runs | Strict OOS | Strict Rate | Binomial p | Bonferroni p | BH-FDR q | Mean Return | Return p |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| benchmark_1000_core | 3 | 0 | 0.0000 | 1.000000 | 1.000000 | 1.000000 | -0.0783 | 0.618231 |
| baseline_1000_core | 6 | 6 | 1.0000 | 0.000113 | 0.000567 | 0.000189 | -0.1049 | 0.820983 |
| codex_preregistered | 30 | 10 | 0.3333 | 0.103926 | 0.519628 | 0.129907 | -0.1005 | 0.972039 |
| codex_1000_core | 9 | 9 | 1.0000 | 0.000001 | 0.000006 | 0.000003 | 0.2114 | 0.211480 |
| codex_robustness | 54 | 54 | 1.0000 | 0.000000 | 0.000000 | 0.000000 | 0.0087 | 0.600847 |
| placebo | 100 | 22 | 0.2200 | 1.000000 | 1.000000 | 1.000000 | 0.0225 | 1.000000 |

The selected Codex evidence blocks remain significant relative to the empirical placebo strict-pass rate after both Bonferroni and BH-FDR adjustment. In contrast, one-sided Welch-style return comparisons against placebo are not significant. This distinction reinforces the paper's main framing: the evidence is stronger for ranking-signal auditability and historical robustness than for an unconditional return-superiority claim.

### 4.7 Selection-Adjusted Placebo Top-K Comparison

A stricter challenge is that the selected Codex factors are chosen after screening. The appropriate comparison is therefore not only the average placebo factor, but also the best placebo factors selected under a comparable search budget. Table 5 reports a selection-adjusted placebo Top-K comparison using test RankIC. From the 100 deterministic random placebo factors, the top 3 by test RankIC have mean RankIC of 0.0064 and the top 9 have mean RankIC of 0.0052. The selected Codex factors in the 1000-stock replication have mean RankIC of 0.0467 across 9 fold-level runs, approximately 9.04 times the placebo Top9 mean. A one-sided Welch comparison against the placebo Top9 gives p = 0.0010.

**Table 5. Selection-adjusted placebo Top-K comparison**

| Group | N | Mean Test RankIC | Min Test RankIC | Max Test RankIC | Multiple vs placebo Top9 |
| --- | ---: | ---: | ---: | ---: | ---: |
| placebo all | 100 | -0.0003 | -0.0072 | 0.0074 |  |
| placebo Top3 by test RankIC | 3 | 0.0064 | 0.0052 | 0.0074 |  |
| placebo Top9 by test RankIC | 9 | 0.0052 | 0.0041 | 0.0074 | 1.00 |
| selected Codex, 1000-stock core | 9 | 0.0467 | 0.0137 | 0.0878 | 9.04 |
| selected Codex, robustness | 54 | 0.0468 | 0.0112 | 0.0865 | 9.06 |

This analysis makes a pure random Top-K selection explanation unlikely under the tested 100-seed placebo budget. The conclusion is still conservative: because the selected Codex factors are post-screening candidates, the result is selection-adjusted historical evidence rather than final alpha-discovery evidence. It strengthens the case that LLM-assisted factor generation improves search efficiency, but it does not remove the need for future unseen confirmation.

### 4.8 Search-Budget Diagnostics

Table 6 reports candidate-level search efficiency. The initial five Codex candidates have negative average RankIC and no all-fold strict candidate. The larger pre-registered Codex set contains three all-fold strict candidates. Its Top3 candidate mean test RankIC is 0.0468, close to the 1000-stock selected-candidate replication mean of 0.0467. The 100-candidate placebo pool has mean test RankIC near zero, and even its best three candidates have mean test RankIC of only 0.0064.

**Table 6. Candidate-level search efficiency**

| Source | Candidates | All-fold strict candidates | Mean RankIC | Best RankIC | Top3 mean RankIC | Min Top3 RankIC |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Initial Codex candidates | 5 | 0 | -0.0436 | -0.0077 | -0.0274 | -0.0451 |
| Pre-registered Codex candidates | 10 | 3 | -0.0066 | 0.0744 | 0.0468 | 0.0235 |
| Selected Codex, 1000-stock replication | 3 | 3 | 0.0467 | 0.0781 | 0.0467 | 0.0257 |
| Selected Codex, robustness matrix | 3 | 3 | 0.0468 | 0.0744 | 0.0468 | 0.0235 |
| Random placebo candidates | 100 | 22 | -0.0003 | 0.0074 | 0.0064 | 0.0052 |

Table 7 reports a without-replacement placebo budget simulation with 5000 replicates. As the placebo budget increases, the probability of obtaining at least one or at least three strict-pass placebo candidates becomes high. This confirms that pass/fail diagnostics alone are vulnerable to search budget. However, the RankIC magnitude remains small. Even with the full 100 placebo candidates, the best observed placebo RankIC is 0.0074 and the Top3 mean is 0.0064. No simulated placebo budget reaches the selected Codex Top3 candidate-level threshold of 0.0467.

**Table 7. Placebo search-budget simulation**

| Placebo budget | Mean best RankIC | P95 best | Mean Top3 RankIC | P95 Top3 | Mean strict passes | P(any strict) | P(>=3 strict) | P(Top3 >= Codex) |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 5 | 0.0033 | 0.0074 | 0.0014 | 0.0039 | 1.1122 | 0.7246 | 0.0726 | 0.0000 |
| 10 | 0.0044 | 0.0074 | 0.0030 | 0.0050 | 2.2072 | 0.9278 | 0.3846 | 0.0000 |
| 30 | 0.0060 | 0.0074 | 0.0049 | 0.0062 | 6.6376 | 1.0000 | 0.9874 | 0.0000 |
| 50 | 0.0066 | 0.0074 | 0.0055 | 0.0064 | 10.9650 | 1.0000 | 1.0000 | 0.0000 |
| 100 | 0.0074 | 0.0074 | 0.0064 | 0.0064 | 22.0000 | 1.0000 | 1.0000 | 0.0000 |

These results answer a practical objection. If high-IC factors are sparse, then a small LLM candidate set can fail, and a larger LLM search budget can succeed. The data are consistent with this search-efficiency interpretation. At the same time, the selected Codex candidates are not explained by naive random Top-K search under the tested 100-candidate placebo distribution, because the placebo distribution does not approach the Codex RankIC threshold even at the full budget. The result aligns with QuantEvolver's motivation that LLM-based factor discovery should be treated as iterative search, but it also shows why the search must be audited.

### 4.9 Mined-Factor Database and Reward Governance

The QuantEvolver-lite mined-factor database contains 118 factor or placebo entries. It materializes the search process as an evidence ledger rather than a narrative description. Table 8 reports the top entries by the governance reward. The highest-ranked entry is the selected Codex intraday reversal-liquidity factor, followed by the two human baseline factors and the other two selected Codex factors. The top placebo entries appear only after these signals and have much lower RankIC magnitude.

**Table 8. Top mined-factor database entries by governance reward**

| Rank | Factor | Generator | Evidence class | Family | Runs | Strict rate | Mean RankIC | Mean return | Reward |
| ---: | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| 1 | `codex_q2_intraday_reversal_liquidity_v1` | Codex | selected/post-selection | intraday reversal-liquidity | 24 | 1.0000 | 0.0749 | 0.0615 | 10.4664 |
| 2 | `low_volatility` | human baseline | human control | low volatility | 6 | 1.0000 | 0.0746 | -0.1104 | 9.9880 |
| 3 | `short_term_reversal` | human baseline | human control | reversal | 7 | 1.0000 | 0.0569 | -0.0231 | 8.3670 |
| 4 | `codex_q2_gap_reversal_stability_v1` | Codex | selected/post-selection | gap reversal-stability | 24 | 1.0000 | 0.0416 | 0.1933 | 6.9971 |
| 5 | `codex_q2_range_contraction_momentum_v1` | Codex | selected/post-selection | range contraction-momentum | 24 | 1.0000 | 0.0238 | -0.1483 | 5.0690 |
| 6 | `random_placebo_seed_91` | placebo | negative control | random | 1 | 1.0000 | 0.0038 | 0.2089 | 3.4839 |

This table has two uses. First, it shows that the selected Codex factors are not hidden cherry-picked cases; they are recorded in the same database as baselines and placebo candidates. Second, it shows why reward-based factor mining must be governed. A placebo seed can receive a positive reward because it passes a strict diagnostic and has positive historical return, even though its RankIC magnitude is tiny and its generator is explicitly random. A reward database therefore improves transparency only when each row carries generator, evidence-class, and contamination labels.

The database also provides a direct bridge to future self-evolving factor search. A future system could use the reward score to prioritize candidate generation or reinforcement fine-tuning, but the present paper treats it only as an audit artifact. The correct workflow is: mine candidates, label evidence class, compare with placebo search budgets, freeze a future unseen test, and only then upgrade a candidate from historical robustness to alpha-discovery evidence.

### 4.10 Local Multi-LLM Spec-V3 Extension

The local Qwen/Claude extension provides an additional audit result. Under the strict direct-code schema, neither local bare LLM produces accepted executable factor snippets. Qwen makes 30 attempts and Claude makes 30 attempts; all 60 are rejected because they remain metadata or formula-specification objects rather than the required `raw_features`, `factor_logic`, and `factor_cleanup` snippets. This is not a failure of the backtest engine. It is an implementation-boundary finding: direct-code compliance cannot be assumed simply because a model can describe a factor.

**Table 9. Strict-direct local multi-LLM audit**

| Provider | Attempts | Accepted direct snippets | Status |
| --- | ---: | ---: | --- |
| Qwen | 30 | 0 | all payload rejected |
| Claude | 30 | 0 | all payload rejected |

Spec-V3 then evaluates a narrower and more transparent workflow: the model supplies a formula specification, and a deterministic compiler maps it into an auditable factor family. The generation stage produces 10 accepted unique compiled formulas for Qwen and 10 for Claude. All accepted modules compile and are evaluated under the same 500-stock, three-fold, TopN=10, holding-period=5 protocol used elsewhere in the Q2 experiments.

Provider-level averages are not the main signal because both providers pass through the same deterministic compiler. At the provider-row level, Claude has 14 strict out-of-sample passes in 30 runs and mean test RankIC of 0.0045; Qwen has 11 strict passes in 30 runs and mean test RankIC of -0.0045. The stronger evidence appears at the formula-signature level. Several compiled formula signatures pass all evaluated folds and achieve mean test RankIC above 0.04.

**Table 10. Spec-V3 compiled formula-signature results**

| Formula signature | Providers | Runs | Strict OOS | Mean return | Mean test RankIC |
| --- | --- | ---: | ---: | ---: | ---: |
| `a6810b9d1baece1a` | Claude, Qwen | 6 | 6 | 0.2688 | 0.0639 |
| `f4514b383a8007dc` | Claude | 3 | 3 | 0.0420 | 0.0555 |
| `1a88f0918cd2d18f` | Claude, Qwen | 6 | 6 | 0.2559 | 0.0484 |
| `21b18ea6b84e1787` | Claude, Qwen | 6 | 6 | 0.1794 | 0.0432 |
| `c8a2c1fce8b0c82b` | Claude, Qwen | 6 | 4 | 0.0815 | 0.0213 |
| `41a350c8605fce02` | Claude, Qwen | 6 | 0 | -0.1398 | -0.0099 |
| `d6005b8e29be0f21` | Claude, Qwen | 6 | 0 | -0.2375 | -0.0291 |
| `562da311f299250f` | Qwen | 3 | 0 | -0.2017 | -0.0335 |
| `6454685c0034248b` | Claude, Qwen | 6 | 0 | 0.0906 | -0.0430 |
| `e8485fa9abc469ee` | Claude, Qwen | 6 | 0 | -0.2448 | -0.0489 |
| `a6821453c917e564` | Claude, Qwen | 6 | 0 | -0.4466 | -0.0569 |

This result has two implications for the paper's main argument. First, implementation-boundary labels are necessary. A compiled formula-specification workflow can produce strong historical factor signatures, but it is not direct LLM code generation. Second, the audit unit should be the formula signature, not the file count or provider label. The best Spec-V3 signature reaches mean test RankIC of 0.0639, comparable to strong baseline behavior and above the selected-Codex 1000-stock core mean RankIC of 0.0467. However, because the formula compiler supplies part of the implementation structure, this evidence supports the governance framework rather than a provider leaderboard.

### 4.11 Audit Workflow and Evidence Labels

Figure 4 consolidates the experimental workflow implied by the preceding results. Its purpose is not to add a new backtest result, but to make the claim boundary inspectable. Candidate generation, implementation status, static code checks, candidate registration, multi-fold evaluation, placebo comparison, and evidence classification are treated as separate stages. This is especially important for interpreting the multi-LLM extension: a direct Codex module, a compiled Qwen/Claude formula specification, an auto-wrapped metadata fallback, a human baseline, and a deterministic random placebo row are not the same type of evidence even if they all become executable modules inside the same backtest engine.

**Figure 4. Audit protocol for LLM-assisted factor discovery**

![Figure 4. Audit protocol for LLM-assisted factor discovery](../../output/paper_experiments/q2_framework_assets/20260601_095429/figures/fig_q2_audit_framework.png)

High-resolution source files: `output/paper_experiments/q2_framework_assets/20260601_095429/figures/fig_q2_audit_framework.png` and `output/paper_experiments/q2_framework_assets/20260601_095429/figures/fig_q2_audit_framework.pdf`.

Table 11 turns this figure into a reporting rule. The same historical RankIC or return statistic carries different evidentiary weight depending on how the candidate became executable and whether the candidate set was frozen before evaluation. This prevents two common errors: treating compiled formula specifications as direct LLM code, and treating selected historical robustness as final alpha discovery.

**Table 11. Evidence labels and claim boundaries**

| Evidence label | Used in this study | Evidentiary interpretation | Submission claim boundary |
| --- | --- | --- | --- |
| `ok` direct executable code | Codex factor modules and any model output that satisfies the direct snippet schema | Tests whether the agent can produce executable project-compatible factor code | Strong direct-code evidence only when pre-registered and audited against placebo |
| `compiled_from_formula_spec` | Spec-V3 Qwen/Claude formula-specification compiler workflow | Tests the model-plus-deterministic-compiler workflow; formula signature is the audit unit | Valid governance evidence, not a direct-code provider leaderboard |
| `auto_wrapped_from_metadata` | Early Qwen/Claude smoke and formal10 fallback rows | Shows idea-generation and project-side implementation capacity; can inflate file counts | Engineering smoke evidence unless explicitly separated from main claims |
| Human baseline | Short-term reversal and low-volatility controls | Positive controls for known factor families and pipeline sanity checks | Comparator evidence, not LLM discovery evidence |
| Deterministic placebo | 100 random-seed rankings | Empirical false-pass, selection-bias, and search-budget baseline | Negative control; positive returns do not imply predictive skill |
| Short post-freeze monitoring | Fixed-code monitoring window from 2026-05-01 to 2026-06-02 | Early prospective evidence after the inspected boundary; too short for discovery claims | Reported as monitoring only |
| Future unseen confirmation | Longer data after the 2026-06-02 package endpoint, with no code or selection changes | Required upgrade from historical robustness to clean alpha-discovery evidence | Not claimed in the present manuscript |

### 4.12 Post-Freeze Short Future Holdout

After the local market database was updated to `2026-06-02`, the selected candidates and controls were rerun under a fixed monitoring design. The monitored future window is `2026-05-01` to `2026-06-02`. The experiment uses the same TopN=10, holding-period=5, transaction-cost-enabled setting and does not change factor code or selection rules after observing the new data.

Table 12 reports the group-level monitoring result. The short window is unfavorable for all main groups. Baseline, benchmark, selected Codex, and placebo groups all have negative mean future-window returns. Only one of the three selected Codex factors, `codex_q2_range_contraction_momentum_v1`, retains positive test RankIC and ICIR over the updated monitoring fold. In the 30-seed placebo sample, 11 placebo rows still pass the strict RankIC/ICIR diagnostic, but only one has positive future-window return. This pattern reinforces the central message: historical robustness and short-window monitoring are useful, but they do not justify a final production-alpha claim.

**Table 12. Post-freeze short-window monitoring summary**

| Source | Runs | Future completed | Positive future return | Mean future return | Median future return | Mean test RankIC | Strict OOS pass |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| baseline | 2 | 2 | 0 | -0.0802 | -0.0802 | -0.0803 | 0 |
| benchmark | 1 | 1 | 0 | -0.0827 | -0.0827 | -0.0022 | 0 |
| placebo | 30 | 30 | 1 | -0.0494 | -0.0449 | 0.0049 | 11 |
| selected Codex | 3 | 3 | 0 | -0.0795 | -0.0748 | -0.0325 | 1 |

The corresponding factor-level summary shows that the range contraction-momentum factor is the only selected Codex factor with a positive updated test RankIC (`0.0304`). Its future-window return is still negative (`-0.0748`). The monitoring artifact is stored at `output/paper_experiments/q2_future_holdout_summary_20260602/20260604_115623/`. This section should be read as early monitoring evidence after candidate freeze, not as a substitute for a longer future-unseen confirmation period.

The practical decision implied by this result is conservative. The selected Codex factors remain historically robust research candidates, but the negative post-freeze return window prevents them from being promoted to production-alpha evidence. This is precisely the role of the proposed audit framework: it does not promise that generated candidates will be profitable; it specifies when a claim must be stopped, downgraded, or held for additional future confirmation.

## 5. Discussion

### 5.1 What the Results Say About Codex

The results support the claim that Codex can generate useful quantitative factor code. The selected Codex candidates are not merely executable; they show persistent RankIC diagnostics across folds, survive a 1000-stock replication, and remain stable across a TopN/holding-period robustness matrix. This is consistent with practical experience using Codex as an interactive quant research assistant.

However, the results also show that Codex output quality is heterogeneous. The initial five Codex factors fail the stricter audit. The pre-registered ten-candidate set contains both weak and strong factors. This heterogeneity is exactly why a governance protocol is necessary. Without a candidate registry and placebo comparison, it would be easy to report only the strongest historical factor and ignore the implicit search process.

### 5.2 Evidence Hygiene After Interactive Optimization

Interactive optimization changes the meaning of validation and test data. If a researcher or agent inspects a backtest and then modifies the factor, the inspected period becomes part of the development process. The current project explicitly recognizes that the 2026-01-01 to 2026-04-30 segment had already been inspected. It is therefore diagnostic, not fresh unseen evidence for newly selected candidates.

The added `2026-05-01` to `2026-06-02` monitoring window improves transparency but does not erase this distinction. The window was evaluated after the candidate set and selection rule were frozen, but it is short and is now inspected in this manuscript. Its negative mean future-window returns also argue against upgrading the paper into a production-alpha discovery claim. Historical diagnostics and short prospective monitoring are valuable for engineering, stability analysis, and hypothesis refinement. A clean alpha-discovery claim would require a longer future unseen window or a pre-registered historical design that was fixed before observing the relevant test outcomes. In the current evidence package, the pre-registered ten-candidate screen is stronger than the earlier ad hoc candidates, the 1000-stock replication and robustness matrix are post-selection stability evidence, and the `2026-06-02` monitoring run is early post-freeze evidence.

### 5.3 Negative Post-Freeze Monitoring as a Governance Signal

A natural objection is that the short post-freeze monitoring window is negative for all major groups. Under a trading-performance framing, this would be a weakness. Under the audit framing used here, it is informative. The framework is designed to decide which claims are allowed by the evidence. When fresh monitoring is unfavorable, the correct output is not a revised factor or a more favorable parameter setting; it is a blocked alpha-discovery claim.

The claim-action rule is therefore explicit. Strong historical robustness allows the selected Codex factors to remain research candidates. Negative short post-freeze returns prevent promotion to production-alpha evidence. The missing longer future-unseen window requires a frozen follow-up protocol rather than retrospective reinterpretation. If later data turn positive under the frozen protocol, the evidence class can be upgraded; if later data remain negative, the candidates should be rejected or kept only as examples in a methodological audit. This makes the framework practically useful even when the latest monitoring result is unfavorable.

### 5.4 Why Placebo Controls Matter

The placebo results are a warning against return-only LLM search. In a system where Codex can generate many strategies quickly, a researcher may be tempted to keep asking for higher-return candidates. If the only acceptance criterion is historical return, random or spurious signals can look attractive. The 100-seed placebo experiment shows that positive return and even simple strict diagnostics can occur without meaningful predictive information.

For this reason, placebo distributions should be treated as a required component of LLM-assisted quantitative research. A candidate's performance should be compared not only with benchmarks and baselines, but also with the distribution of random search outcomes under the same pipeline. If a candidate does not clearly exceed the placebo distribution, it should not be presented as robust evidence of predictive skill.

The 22% placebo strict-pass rate also explains why the paper does not treat the strict-OOS rule as a formal discovery test. It is a screening diagnostic. Concentrated TopN portfolios, repeated rebalancing, short regime segments, and finite-sample cross-sectional noise create many opportunities for random rankings to align with realized returns. The diagnostic becomes meaningful only when reported with the placebo distribution, candidate count, search budget, and post-selection status. This is why the paper emphasizes selection-adjusted placebo Top-K comparisons and search-budget simulation rather than single-candidate pass/fail language.

### 5.5 Multiple Testing and Post-Selection Risk

The expanded experiments make the multiple-testing issue visible rather than eliminating it. The pre-registered Codex block contains 30 fold-level runs and the robustness block contains 54 additional selected-candidate runs. These runs are not independent trials in the classical sense, because folds overlap in time, factor formulas are related, and robustness settings reuse the same selected candidates. Treating all passes as independent would overstate significance. Conversely, ignoring the repeated evidence would understate the stability information. The paper therefore reports block-level pass rates and explicitly labels the robustness matrix as post-selection evidence.

The placebo strict-pass rate provides a practical false-discovery anchor. With 22 strict passes among 100 random placebo seeds, a candidate that passes only once cannot be considered compelling. The selected Codex factors are more persuasive because they pass repeated fold-level checks and survive a larger 1000-stock replication. Still, because the selected set was chosen after inspecting the pre-registered results, the correct claim is historical robustness under an audit protocol, not a final discovery p-value. For final journal submission, this section should be paired with a candidate-family correction table once formal test statistics are added. At minimum, the manuscript should report the number of generated candidates, the number of screened candidates, the number of selected candidates, and the placebo-implied false-pass benchmark.

### 5.6 Relation to QuantEvolver and Future Self-Evolving Search

QuantEvolver is important because it formalizes a weakness of ordinary prompt-level LLM factor search. If the agent repeatedly appends backtest feedback into the prompt, the context can grow, the useful signal can be diluted, and generated candidates can become redundant. The present project observes the same issue from an audit perspective. The initial Codex block is weak, while a larger pre-registered candidate budget contains strong candidates. This pattern is more consistent with stochastic search and candidate-budget dependence than with a deterministic claim that an LLM either can or cannot discover factors.

The practical implication is not that the current project must immediately implement reinforcement fine-tuning. That would be a different system requiring a Factor DSL, training tasks, reward engineering, and model-update infrastructure. The more defensible Q2 upgrade is a QuantEvolver-lite layer: store every generated factor in a mined-factor database, record its prompt lineage and first-evaluation boundary, compute rewards based on RankIC, strict-fold stability, return robustness, drawdown, and diversity, and audit search efficiency against placebo budgets. This layer would make future RL fine-tuning possible without weakening the current paper's evidence boundary.

### 5.7 What the Spec-V3 Extension Adds

The Spec-V3 extension changes the multi-LLM interpretation. It does not show that bare local Qwen and Claude directly write high-quality executable factor code under the tested schema. In fact, the strict-direct audit shows the opposite: both models repeatedly output metadata or formula descriptions instead of executable pandas snippets. This is a useful negative result because it prevents overstating a provider-level code-generation claim.

The positive Spec-V3 result is different. When formula specifications are compiled by a deterministic, audited project-side compiler, several compiled formula signatures show strong historical ranking diagnostics. This demonstrates that a formula-specification workflow can be productive if the implementation boundary is explicit. It also shows why candidate-count auditing must operate at the formula-signature level. Counting files, prompts, or provider attempts can materially overstate independent search breadth.

This extension therefore strengthens the paper's governance thesis. LLM-assisted factor research should report not only performance, but also how each candidate became executable: direct model code, deterministic compilation from a formula specification, broad metadata wrapping, or human implementation. These statuses carry different evidentiary weight. A direct-code candidate tests the model's code-generation capability; a compiled-spec candidate tests the combined model-plus-compiler workflow; an auto-wrapped candidate mainly tests the project-side implementation template.

The strict-direct failure of Qwen and Claude should therefore be read narrowly. It does not prove that these models cannot generate trading factors in general. It shows that, in the tested local CLI setting, under a strict pandas-snippet schema and without human repair, accepted direct executable code was not obtained. This boundary protects the paper from an overbroad provider comparison claim and supports the broader reporting rule: direct code, compiled specifications, and human or template implementation must not be merged into one undifferentiated performance table.

### 5.8 Claim Boundary

The evidence supports a methodological contribution about auditability, not a final trading claim. The experiments cover 500-stock screening, 1000-stock replication, 100 random placebo rankings, a fixed candidate registry, and a 54-run robustness matrix. These elements are sufficient to evaluate whether LLM-assisted code search can be placed under a reproducible evidence protocol.

The same evidence is not sufficient to claim production alpha. The selected Codex candidates were chosen after a pre-registered screen, so the replication and robustness matrix are post-selection stability checks. The short monitoring window after the `2026-06-02` package endpoint is useful because it was not used for tuning, but it is short, now inspected, and negative on mean return. A stronger discovery claim would require a longer frozen follow-up window or another pre-registered design fixed before the relevant outcomes are observed.

The manuscript should therefore emphasize the audit problem: LLM-assisted factor search can generate historically robust candidates, while placebo behavior and short fresh monitoring show why those candidates should not be promoted directly into trading evidence. The contribution is the reporting discipline that keeps those claims separate.

### 5.9 Data Quality and Scope Boundaries

The empirical scope is deliberately narrow. The experiments use A-share equity data because the project already contains a working A-share factor and TopN backtesting pipeline. The results should not be generalized mechanically to U.S. equities, Hong Kong equities, futures, cryptocurrency, or market-neutral institutional portfolios. A cross-market extension would strengthen external validity, but it is not required for the present methodological claim, which concerns how LLM-generated quantitative candidates should be audited.

The local Qwen/Claude evidence is similarly bounded. It is not a clean provider leaderboard because the strict-direct workflow tests bare local CLI behavior under a schema, whereas the successful Spec-V3 workflow includes a deterministic formula compiler. The correct scope is implementation-boundary governance: the same performance statistic has different evidentiary meaning depending on whether a candidate is direct model code, compiled formula specification, auto-wrapped metadata, human baseline, or deterministic placebo.

Data-quality warnings were also recorded during expanded runs. Duplicate trading-calendar rows were reported for 2022-09-19, 2022-11-03, 2024-12-02, and during the latest `2026-06-02` monitoring run for 2025-11-24. The engine retained the last row and completed. Because this handling is deterministic and disclosed, it does not invalidate the audit package. However, a final journal version should include a data-quality appendix or supplementary check that lists the affected dates, states the de-duplication rule, and verifies that the principal evidence classification is unchanged after explicit pre-run calendar de-duplication.

### 5.10 Limitations

Several limitations remain. First, the study uses one market context, the A-share equity universe. Results may differ in U.S., Hong Kong, futures, or cryptocurrency markets. Second, the main candidate-generation evidence uses Codex-style code generation; the Qwen/Claude extension is a local formula-specification and compiler workflow, not a clean direct-code provider leaderboard. Third, the placebo distribution has 100 seeds, which is adequate for a practical diagnostic but not exhaustive; a stronger future version would include larger randomized expression libraries, not only deterministic random rankings. Fourth, the strict out-of-sample diagnostic is transparent but simple; formal multiple-testing corrections, bootstrap confidence intervals, and White Reality Check or Superior Predictive Ability-style tests should be added before a stronger alpha-discovery submission. Fifth, the `2026-05-01` to `2026-06-02` post-freeze window is useful monitoring evidence but too short, negative on mean return, and now inspected, so it should not be treated as final future-unseen confirmation. Sixth, the project does not implement QuantEvolver-style reinforcement fine-tuning, so it evaluates audited code-search evidence and formula-specification compilation rather than self-evolving model training.

## 6. Conclusion

LLM-assisted code search can produce executable factor candidates that survive demanding historical checks. In this study, the initial Codex candidates fail the strict audit, while a larger pre-registered Codex block contains factors that pass multi-fold diagnostics, a 1000-stock replication, and a 54-run robustness matrix. The same pipeline also shows why that success must be qualified: random placebo rankings often generate positive returns and sometimes pass strict diagnostics despite near-zero mean test RankIC.

The post-freeze monitoring window further narrows the claim. Mean future-window return is negative for selected Codex, baseline, benchmark, and placebo groups, so the selected factors remain historical research candidates rather than production-alpha evidence. That outcome is not an exception to the protocol; it is the reason for using one. The audit defines when a claim can be advanced, held, or downgraded.

The main conclusion is methodological. LLM outputs should be evaluated with candidate registries, fixed chronological splits, placebo distributions, implementation-boundary labels, search-budget diagnostics, and future-unseen confirmation before any alpha-discovery claim is made. QuantEvolver-style fine-tuning may improve the generator, and formula-specification workflows may improve execution reliability, but both still require the same evidence controls. The next system step is to extend the mined-factor database with diversity-aware rewards, regime-aware evaluation, direct-code status labels, formula-signature de-duplication, and search-budget reporting so that future self-evolving factor discovery remains statistically auditable.

## References

Arnott, R. D., Harvey, C. R., and Markowitz, H. (2019). A backtesting protocol in the era of machine learning. *Journal of Financial Data Science*, 1(1), 64-74.

Bailey, D. H., Borwein, J. M., Lopez de Prado, M., and Zhu, Q. J. (2017). The probability of backtest overfitting. *Journal of Computational Finance*, 20(4), 39-69.

Benjamini, Y. and Hochberg, Y. (1995). Controlling the false discovery rate: A practical and powerful approach to multiple testing. *Journal of the Royal Statistical Society: Series B*, 57(1), 289-300.

Hansen, P. R. (2005). A test for superior predictive ability. *Journal of Business and Economic Statistics*, 23(4), 365-380.

Harvey, C. R., Liu, Y., and Zhu, H. (2016). ... and the cross-section of expected returns. *The Review of Financial Studies*, 29(1), 5-68.

Kang, Z., Gong, J., Hu, W., Yin, S., Jiang, K., Fang, Z., He, Y., Meng, C., Fu, R., Chen, D., Zheng, L., Jiang, E. H., Feng, Y., Leng, Y., Zhu, J., Chen, X., Yang, X., and Xuan, R. (2026). QuantEval: A benchmark for financial quantitative tasks in large language models. *arXiv preprint arXiv:2601.08689*.

Khoroshilov, A., Chernysh, A., Ekhtibarov, O., Kamkia, N., and Zmitrovich, D. (2026). QuantCode-Bench: A benchmark for evaluating the ability of large language models to generate executable algorithmic trading strategies. *arXiv preprint arXiv:2604.15151*.

Lee, J., Stevens, N., Han, S. C., and Song, M. (2024). A survey of large language models in finance. *arXiv preprint arXiv:2402.02315*.

Liu, X.-Y., Wang, G., and Yang, H. (2023). FinGPT: Democratizing internet-scale data for financial large language models. *arXiv preprint arXiv:2307.10485*.

Lo, A. W. and MacKinlay, A. C. (1990). Data-snooping biases in tests of financial asset pricing models. *The Review of Financial Studies*, 3(3), 431-467.

Lopez-Lira, A. and Tang, Y. (2023). Can ChatGPT forecast stock price movements? Return predictability and large language models. *arXiv preprint arXiv:2304.07619*.

Nie, Y., Kong, Y., Dong, X., Mulvey, J. M., Poor, H. V., Wen, Q., and Zohren, S. (2024). A survey of large language models for financial applications: Progress, prospects and challenges. *arXiv preprint arXiv:2406.11903*.

Noguer i Alonso, M. and Dupouy, H. (2024). Evaluating LLMs in financial tasks: Code generation in trading strategies. *SSRN Electronic Journal*.

Siper, M., Khalifa, A., Soros, L., Nasir, M., and Togelius, J. (2025). ProFiT: Program search for financial trading. *SSRN Electronic Journal*.

Sullivan, R., Timmermann, A., and White, H. (1999). Data-snooping, technical trading rule performance, and the bootstrap. *The Journal of Finance*, 54(5), 1647-1691.

White, H. (2000). A reality check for data snooping. *Econometrica*, 68(5), 1097-1126.

Wu, S., Irsoy, O., Lu, S., Dabravolski, V., Dredze, M., Gehrmann, S., Kambadur, P., Rosenberg, D., and Mann, G. (2023). BloombergGPT: A large language model for finance. *arXiv preprint arXiv:2303.17564*.

Xiao, Y., Sun, E., Luo, D., and Wang, W. (2024). TradingAgents: Multi-agents LLM financial trading framework. *arXiv preprint arXiv:2412.20138*.

Xie, Q., Han, W., Chen, Z., Xiang, R., Zhang, X., He, Y., Xiao, M., Li, D., Dai, Y., Feng, D., Xu, Y., Kang, H., Kuang, Z., Yuan, C., Yang, K., Luo, Z., Zhang, T., Liu, Z., Xiong, G., Deng, Z., Jiang, Y., Yao, Z., Li, H., Yu, Y., Hu, G., Huang, J., Liu, X.-Y., Lopez-Lira, A., Wang, B., Lai, Y., Wang, H., Peng, M., Ananiadou, S., and Huang, J. (2024). FinBen: A holistic financial benchmark for large language models. *arXiv preprint arXiv:2402.12659*.

Yang, H., Liu, X.-Y., and Wang, C. D. (2023). FinGPT: Open-source financial large language models. *arXiv preprint arXiv:2306.06031*.

Zhang, L. et al. (2026). From feedback loops to policy updates: Reinforcement fine-tuning for LLM-based alpha factor discovery. *arXiv preprint arXiv:2605.15412*.
