# Release Checklist

Use this checklist before promoting a public `jshs` release candidate.

## Version

Confirm package metadata is consistent:

```powershell
python tools\check_release_version.py
```

The version must match in:

- `pyproject.toml` under `project.version`
- `src/jshs/__init__.py` as `__version__`
- `CHANGELOG.md` as `## [<version>]`

For tag releases, the tag must be exactly `v<version>`, for example:

```powershell
python tools\check_release_version.py --tag v0.1.0a1
```

If `refs/tags/v<version>` already exists locally, its peeled commit must equal
the candidate `HEAD`. A tag at any other commit is an immutable version
collision: do not move or replace the tag; increment the package version.

## Local Gates

Run the independent public snapshot smoke first. It verifies the exported public
repository can lint, type-check, test, build, audit, and run examples without
internal top-level directories:

```powershell
python tools\smoke_public_snapshot.py --target output\public_repo_smoke
```

Then run the direct package release checks:

```powershell
python tools\benchmark_public_api.py --runs 10 --warmups 2 --repeat-factor 20 --json-out output\public_benchmark.json
python -m build --outdir dist_public
python tools\check_release_artifacts.py dist_public
python tools\smoke_installed_wheel.py
```

The benchmark JSON is local reproducibility evidence. Do not present it as a
cross-framework performance claim unless the compared environment and command
arguments are recorded with the same discipline.

If local Windows ACLs prevent reading the built wheel, fix the local file
permissions and rerun `tools\smoke_installed_wheel.py`. This is a local
filesystem issue, not a package metadata issue.

## GitHub Release Artifact Workflow

Version-shaped tag pushes matching `v[0-9]*.[0-9]*.[0-9]*` and manual workflow dispatches run
`.github/workflows/release-artifacts.yml`.

For a manual dispatch, select the release tag as the workflow ref. Branch-based
dispatches fail closed and do not produce promotable artifacts.

Before using a workflow artifact as a release candidate, confirm:

- `check_release_version.py --tag-from-env --require-tag-env` passed.
- Public lint, type, coverage, hygiene, sample-data, snapshot, build, artifact,
  benchmark, and installed-wheel gates passed.
- The uploaded `jshs-dist` artifact contains both wheel and sdist files.

## TestPyPI

Do not upload to TestPyPI until local gates and the release artifact workflow are
green.

Recommended manual command after downloading audited artifacts:

```powershell
python -m twine upload --repository testpypi dist_public\*
```

After TestPyPI upload, verify installation in a fresh environment:

```powershell
python -m venv .venv-testpypi
.\.venv-testpypi\Scripts\activate
python -m pip install --upgrade pip
python -m pip install --index-url https://test.pypi.org/simple/ --extra-index-url https://pypi.org/simple/ jshs==0.1.0a1
python -m jshs.doctor
```

The same check can be run from this repository with:

```powershell
python tools\smoke_remote_install.py --version 0.1.0a1
```

Run the copied example directory checks against the installed package before
promoting a final PyPI release. The smoke script does this automatically for the
bundled examples.

## PyPI

Only publish to PyPI when:

- TestPyPI install verification passed.
- `CHANGELOG.md` has the final version section and date.
- The release tag matches `v<version>`.
- No critical Beta or release-candidate feedback remains unresolved.

PyPI releases are not automatically published by the current workflow.
