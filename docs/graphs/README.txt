Graphs generated from current static analysis and curated runtime flow.
Updated: 2026-03-28 23:50:44

module_deps.dot / module_deps.png:
- AST-based top-level package import dependencies.
- Edge labels are import-statement counts aggregated by source package -> target package.

call_graph.dot / call_graph.png:
- Curated primary execution chain for the current app/backtest runtime.
- Focuses on public orchestration steps rather than every internal helper call.

Notes:
- These are generated snapshots, not the architecture source of truth.
- Use docs/architecture/CURRENT_ARCHITECTURE.md for authoritative current structure.
- PNG files were rendered locally with Graphviz `dot.exe`.
- Local tool path: `.local_tools/graphviz-14.1.4/Graphviz-14.1.4-win64/bin/dot.exe`
- Regenerate PNG files with `python tools/render_graphs.py`.
