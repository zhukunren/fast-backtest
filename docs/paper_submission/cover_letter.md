[DATE]

Editor-in-Chief  
SoftwareX

Dear Editor,

Please consider our manuscript, "JSHS: A Codex-Driven System for Auditable Rule-Strategy Search and Backtesting," for publication as a SoftwareX software article.

JSHS addresses a practical bottleneck in rule-based quantitative research. Strategies that appear economically plausible or are implemented correctly often fail to satisfy return, drawdown, win-rate, causal, tradability, and cost constraints simultaneously across a broad universe. When qualified historical candidates are uncommon, development becomes an iterative search problem. JSHS combines Codex's repository-level code authoring and tool-use workflow with a dedicated deterministic backtesting engine so that a user can state a historical objective directly, Codex can revise one pure-rule Python strategy, and the engine can return contract-checked evidence for the next iteration.

The manuscript evaluates this recommended workflow rather than a surrogate model-repair task. A pre-search protocol froze the request "2021-2025, ChiNext and STAR Market, cumulative return >500%, maximum drawdown <30%, win rate >55%," together with the data, universe, execution, costs, portfolio, strict objectives, and first-passage stopping rule. No maximum iteration count or search-time budget was imposed. The complete trace contains 22 valid iterations. The first 21 were `Unmet`; iteration 22 was the first `Passed` result, with 506.0041% historical cumulative return, 7.4478% maximum drawdown, 65.1934% completed-trade win rate, and 181 completed trade segments after declared costs.

The software evidence is broader than the final financial result. Three isolated replays produced one exact normalized financial digest. The declared contract layer detected 108/108 modeled faults and accepted 54/54 clean controls. All 140 paired internal reference/panel-native outputs matched exactly before performance ratios were interpreted. A real-command scaling experiment completed 12/12 isolated runs across 0.46-1.99 million target rows; the five-year workload had median wall time 23.87 s and median process-tree peak RSS 6.58 GiB on the declared Windows host.

The manuscript draws deliberately narrow conclusions. JSHS uses deterministic rules and no fitted decision tree, boosting model, neural network, or return predictor. The study does not claim future profitability, out-of-sample validity, a general Codex success rate, model superiority, or cross-framework speed superiority. It discloses repeated in-sample adaptation, freeze-date rather than point-in-time universe membership, data-snooping and survivorship risks, one-host performance measurement, unavailable exact Codex serving identity, and the dirty development worktree. Protocols, source, trace, reports, and the data panel are individually bound by SHA-256.

The work is original, is not under consideration elsewhere, and [HAS BEEN / WILL BE] approved by all authors before submission. It involved no human participants or personal data. Author names and affiliations, funding, competing interests, CRediT roles, public release URL, and archival DOI will be completed and verified in the submission system. During preparation, OpenAI Codex assisted with repository inspection, strategy and manuscript editing, experiment execution, result extraction, figure generation, and language drafting. The authors reviewed the outputs and take full responsibility for the work.

Sincerely,

[CORRESPONDING AUTHOR NAME]  
[AFFILIATION]  
[POSTAL ADDRESS]  
[EMAIL]  
[ORCID]
