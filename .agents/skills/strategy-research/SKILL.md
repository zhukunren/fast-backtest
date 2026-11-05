---
name: strategy-research
description: Create or repeatedly improve one deterministic V1 daily rule strategy (TopN signals or supported target weights) by editing the same module, running the repository backtest, and iterating until the user's fixed target is met. Use for rule-strategy generation, rule modification, backtest interpretation, and template A/B trials; not machine-learning training or prediction.
---

# Strategy Research

Use `$strategy-research` from the root of a complete JSHS checkout.

1. Read `AGENTS.md`, then `strategies/templates/README.md`, the single authoring
   entry. Forward the user's fixed measurement conditions and existing strategy
   into that workflow; preserve unrelated work.
2. Read `strategies/templates/CONTRACT.md` for interfaces and invariants, and
   `strategies/templates/CAPABILITIES.md` for the complete capability map.
   Load only the selected `reference/` topics or query task-specific capability
   details when needed. The catalog is not an algorithm whitelist or search order.
3. Follow the README's same-file, fixed-command iteration loop and
   `reference/feedback.md` for validity and result interpretation. Current source
   remains readable when a concrete question requires it.
4. Finish with the strategy path, fixed command, final target metrics and output
   directory. An invalid or unmet run is not completion.

Rules, data ownership, formulas, mode selection and formal-validation boundaries
are maintained only in that authoring home. Do not add a second workflow here.
