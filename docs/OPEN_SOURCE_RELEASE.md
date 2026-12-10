# Open-Source Release Guide

This checkout contains the complete JSHS development workspace, including
runtime outputs, local integration state, research records, and independent
V2/V3 projects that do not belong in a public release. Do not publish the
checkout root or its Git history as-is.

## Public Boundary

The development checkout keeps working strategies, historical batch definitions, papers, and their analysis sources under
`research/`. The source distribution and public exporter exclude this tree and the legacy ESWA and paper command adapters.
Published strategy profiles in the development checkout bind their sources inside `strategy_library/`.

JSHS has one maintained implementation and one public source surface: the
complete V1 workspace. The public candidate contains the V1 Python engine,
command-line workflow, data adapters, strategy API, Web service, Vue frontend,
offline fixtures, tests, and release checks needed to run that workspace.

The candidate deliberately excludes:

- local credentials, configuration overrides, data, caches, logs, and output;
- private, generated, validated, or research strategy candidates;
- paper/research evidence and unrelated V2/V3 projects;
- the internal repository history and local development artifacts.

The export policy lives only in `tools/export_full_repo.py`. Do not maintain a
second package tree, exporter, workflow, or release procedure.

## Candidate Build

Start from a clean commit and run the commit-bound full gate before exporting:

```powershell
$fullGateSha = git rev-parse HEAD
$fullGateReport = "output/tools/full_quality_gate/full-$fullGateSha.json"
python tools\full_quality_gate.py --profile full --include-web-build --include-topn-slice --json-out $fullGateReport
python tools\validate_full_gate_report.py $fullGateReport --expected-profile full --expected-commit $fullGateSha --require-web-build --require-topn-slice
python tools\export_full_repo.py --clean
python tools\audit_full_public_surface.py --root .tmp\jshs\public-repos\full_public_repo
Set-Location .tmp\jshs\public-repos\full_public_repo
python tools\smoke_full_public_repo.py
```

Before publishing, inspect `FULL_PUBLIC_RELEASE_MANIFEST.json` and require:

- `source_worktree_dirty` is `false`;
- `untracked_release_inputs` is empty;
- `generated_from_tracked_files` is `true`;
- every included file has the expected path, size, and SHA-256.

Publish the exported directory as a new source repository only after an
independent history-wide secret scan, dependency/license review, and clean
commit review. Never rewrite or force-push the internal repository as part of
this process.

## Data And Credentials

The source release includes deterministic offline fixtures, not licensed market
data. Users obtain real data under their own provider agreements. Store actual
passwords, vendor tokens, Web administrator tokens, database URLs, and absolute
paths in ignored local files or environment variables. Never add them to source,
fixtures, logs, manifests, or release evidence.

## Research Boundary

The evaluated paper artifact and its immutable archive are historical research
evidence, not an alternative product implementation or release mechanism. A
public V1 source candidate may cite that evidence, but adaptive traces, generated
strategies, private market data, and internal benchmark records remain excluded
unless a separately reviewed research release explicitly includes them.

## Codex Companion Plugin

The separately packaged `jshs-strategy-research` Desktop only plugin uses the
public V1 release's engine, `tools/codex_strategy.py`, and authoring contract.
Before distributing the plugin, validate its manifest and run
`python -m pytest tests/release/test_codex_plugin_bundle.py -q` and the repository
authoring gate. Run the public smoke and try a fresh desktop installation with
the compatible source release. See [the plugin guide](agent/CODEX_PLUGIN.md).

## Security And Disclaimer

The Web service executes uploaded Python as trusted administrator code and is
not a sandbox. Review `SECURITY.md` and `docs/full/web.md` before remote
deployment. JSHS is backtesting software, not a data vendor or investment
adviser; users remain responsible for lawful data access and for validating data
quality, point-in-time correctness, costs, and execution assumptions.
