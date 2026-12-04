---
name: strategy-research
description: Author or improve one deterministic daily rule strategy, using TopN signals or supported target weights, in a complete JSHS checkout with fixed backtest conditions.
---

# Strategy Research

Use `$strategy-research` in the installed V1 workspace or a complete development
checkout. Begin with `$jshs-workspace-setup` if the workspace has not been
verified. The bundled
`references/panel_strategy_skeleton.py` is an interface example, not a strategy.

1. In a development checkout, read `AGENTS.md`. In an installed workspace, use
   its `.venv/Scripts/python.exe` on Windows or `.venv/bin/python` on macOS to run
   the documented authoring commands. Start with `strategies/templates/README.md`
   and forward the user's fixed measurement conditions and existing strategy.
2. Read `strategies/templates/CONTRACT.md` for interfaces and invariants, and
   `strategies/templates/CAPABILITIES.md` for the complete capability map.
   Load only the selected `reference/` topics or query task-specific capability
   details when needed. The catalog is not an algorithm whitelist or search order.
3. Use a user-selected local Panel for real-market work. Run commands on these
   files without inheriting `TUSHARE_TOKEN` or `TS_TOKEN` in plugin-launched
   processes. The setup example produces a synthetic Panel for trying commands.
   Follow the README's same-file, fixed-command iteration loop and
   `strategies/templates/reference/feedback.md` for validity and result interpretation. Current source
   remains readable when a concrete question requires it.
4. Finish with the strategy path, fixed command, final target metrics and output
   directory. An invalid or unmet run is not completion.

Rules, data ownership, formulas, mode selection and formal-validation boundaries
are maintained only in that authoring home. Do not add a second workflow here.
