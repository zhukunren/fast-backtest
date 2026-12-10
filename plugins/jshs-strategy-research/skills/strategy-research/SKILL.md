---
name: strategy-research
description: Author or improve one deterministic daily rule strategy, using TopN signals or supported target weights, in a local JSHS V1 workspace with fixed backtest conditions.
---

# Strategy Research

Use `$strategy-research` from the root of a local JSHS V1 workspace. Use
`$jshs-workspace-setup` if the task needs to build or refresh its TuShare panel.
Use `$jshs-market-research` for a stock shortlist or a question about an existing run's win rate.
Keep the verified panel fixed across the task's backtest iterations. The bundled
`references/panel_strategy_skeleton.py` is an interface example, not a strategy.

1. Follow root `AGENTS.md` when present and start the authoring workflow at
   `strategies/templates/README.md`. Forward the user's fixed measurement
   conditions and existing strategy into that workflow. Preserve unrelated work.
2. Read `strategies/templates/CONTRACT.md` for interfaces and invariants, and
   `strategies/templates/CAPABILITIES.md` for the complete capability map.
   Load only the selected `reference/` topics or query task-specific capability
   details when needed. The catalog is not an algorithm whitelist or search order.
3. Follow the README's same-file, fixed-command iteration loop and
   `strategies/templates/reference/feedback.md` for validity and result interpretation. Current source
   remains readable when a concrete question requires it.
4. Finish with the strategy path, fixed command, final target metrics and output
   directory. Use the run validity and target statuses to decide whether to
   continue iterating.

Rules, data ownership, formulas, mode selection and formal-validation boundaries
are maintained only in that authoring home. Do not add a second workflow here.
