# Public Repository Contract

The public repository is the exported `jshs` package surface, not the full
internal workspace.

Generate it with:

```powershell
python tools\export_public_repo.py --target output\public_repo_check --clean
python tools\smoke_public_snapshot.py --target output\public_repo_smoke
```

The exported repository must contain only these top-level areas:

- `.github`
- `docs/public`
- `examples`
- `src/jshs`
- `tests`
- `tools`
- root governance and packaging files such as `README.md`, `LICENSE`,
  `pyproject.toml`, `CHANGELOG.md`, `CONTRIBUTING.md`, `SECURITY.md`,
  `ROADMAP.md`, `MANIFEST.in`, `constraints-ci.txt`, and the machine-readable
  Python dependency-audit policy

It must not contain internal roots such as `app`, `backtest`, `config`, `core`,
`data`, `integrations`, `projects`, `strategies`, `strategy_library`,
`trading`, or `web`.

## Publishing

Use the exported snapshot as the source for a new standalone public repository
(preferred). A release branch in the existing repository is safe only when all
private refs and history are removed from the published repository and its hosting
visibility has been verified.

Before pushing that repository or branch, run the snapshot smoke command above.


## Strategy Boundary

The public repository does not contain `strategy_library/`, generated strategy
modules, Web strategy snapshots, private research candidates, or backtest results.
The `examples/` directory contains API demonstrations only; examples are not
claims of investment performance.
It verifies linting, type checking, public tests, coverage, hygiene audits,
sample-data audits, nested export, examples, package build, artifact checks, and
installed-wheel behavior from the exported tree.

The copied workflows are part of this contract. Their referenced constraints,
audit policy, audit helpers, and public documentation tests must also be present
in the exported tree; a source-only export with broken CI is not valid.

Do not push the full internal workspace as the public repository.
