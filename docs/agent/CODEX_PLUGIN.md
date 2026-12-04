# JSHS Desktop Plugin

The assembled skills-only release provisions the public V1 workspace and runs
a synthetic-price example. Select **Start setup** in a local Codex workspace.
Setup creates a JSHS subdirectory, provisions managed Python 3.12 and the
pinned project dependencies, and returns a JSON summary and an equity curve.
Windows x64 and macOS have native setup entry points. The first run needs
network permission for the dependency downloads.

The V1 source is included and readable by the user. Setup reuses the directory
for the same packaged release. Each subsequent release gets its own directory,
so it can be installed alongside user work from an earlier release.

## Assemble the review artifacts

Build from the intended Git revision in a clean checkout.

```powershell
python tools/build_codex_plugin.py --output output/tools/plugin-review
```

The builder produces three files.

- `jshs-strategy-research.zip` is the ZIP for the OpenAI **Skills only** upload.
  It contains the two skills, local setup scripts, and a projection of the
  existing full-public V1 export for CLI and strategy authoring. The release
  projection excludes paper materials and scripts, local data, and credentials.
- `jshs-tushare-local-collector.zip` is distributed separately as a terminal
  utility for users with their own TuShare access. The plugin reads the local
  files that the utility creates. See [local collection](../full/plugin_local_market_data.md).
- `sha256.json` records the V1 Git revision, plugin version, and both hashes.

The portal uses your verified publisher identity. To include public listing,
support, and privacy pages in the ZIP, supply their HTTPS URLs to
`--website-url`, `--support-url` and `--privacy-url`.

## Review the first run

Install the review ZIP on the desktop and start setup in an empty local
workspace. Verify that it returns `status=completed`, `data_kind=synthetic`,
the equity curve and the summary. Invoke Strategy Research with the sample
Panel to try the authoring commands locally. The sample can run with a fresh
Python installation and no market-data account.

The repository's `tools/llm_authoring_gate.py` checks the authoring workflow.
Run `tools/verify_changed.py` for the applicable local gates. The portal
handles directory submission and publication separately.

## Development checkout

The Git checkout still supports the `jshs-local` marketplace. Install
`jshs-strategy-research@jshs-local` from that marketplace and run
`$jshs-workspace-setup` in the checkout. The unassembled skill verifies the
checkout and runs the local smoke.
