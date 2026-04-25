# Engine V2 Standalone Project

`projects/engine_v2/` is an intentionally independent subproject that hosts the future V2 backtest kernel.

Current source of truth:

- `docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md` - current gate, allowed surfaces, blocked rollout surfaces, and debt-stop judgment.
- `docs/ENGINE_V2_CHANGE_WORKFLOW_RULE_2026-04-07.md` - required workflow for every V2 mainline.
- `docs/README.md` - compact docs index.

## Current Status

As of 2026-04-25:

- `stage = adapter_gate_ready_rollout_gate_closed`
- `replace_gate = ready`
- `adapter_gate = ready`
- `adapter_gate_policy = ready_with_ledger_cash_caveat`
- `rollout_gate = not_ready`
- `global_expected_parity_contract = not_frozen`

V2 can be used as a repo-local diagnostics and V2-internal adapter-facing contract surface. It is still blocked for production runtime, default entrypoint cutover, and main-project consumers.

Recommended next move: pause new V2 feature / gate expansion briefly and handle structure debt first, especially the monolithic `src/engine_v2/adapters/cli.py` surface.

## Allowed Surfaces

- Repo-local shadow CLI: `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir <temp-dir>`
- V2 internal Python shadow adapter: `ShadowAdapterRequest` / `ShadowAdapterResult` / `run_shadow_adapter`
- V2 internal runtime adapter: `RuntimeAdapterRequest` / `RuntimeAdapterResult` / `run_runtime_adapter`
- Repo-local tests and manifests under `projects/engine_v2/`

Blocked until rollout gate opens:

- Main project production runtime chain
- Default engine entrypoint cutover
- Web / AI / production consumer integration
- Suite-wide `ledger.cash` as a global expected-parity contract

## Project Layout

```text
projects/engine_v2/
  pyproject.toml
  README.md
  docs/
  src/engine_v2/
  tests/
```

## Quick Checks

From `projects/engine_v2/`:

```powershell
python -m py_compile src/engine_v2/adapters/cli.py tests/test_cli_shadow.py
python -m pytest tests/test_cli_shadow.py::test_shadow_suite_manifest_summarizes_coverage_contract -q
python -m pytest tests -q
$env:PYTHONPATH=(Resolve-Path 'src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir .tmp_shadow_smoke
```

From repo root, prefix paths with `projects/engine_v2/`.

## Documentation Policy

- Treat `docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md` as the current V2 status snapshot.
- Treat `docs/ARCHIVE_INDEX.md` as the historical audit index.
- Do not infer current gate state from old `ENGINE_V2_*_PLAN_*.md` files unless the current status document points to them.
- Keep local outputs in ignored directories such as `.tmp*/`, `tmp*/`, `manual_*/`, or `out/`; promote durable evidence into tests or docs before cleanup.
