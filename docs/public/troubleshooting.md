# Troubleshooting

## `ModuleNotFoundError: No module named 'jshs'`

Install the package in editable mode during development:

```powershell
pip install -e .[dev]
```

For examples run from this repository, the scripts also fall back to local
`src/` when it exists.

## `missing required price columns`

Your input data must include:

- `trade_date`
- `stock_code`
- `open`
- `high`
- `low`
- `close`
- `volume`

Use `jshs.load_prices()` to normalize and validate the input before running a
backtest.

## Strategy output is missing signal columns

`trade_function()` must return a DataFrame with:

- `buy_signal`
- `sell_signal`
- `score`

The returned DataFrame must preserve the input row count.

## Rolling indicators look wrong

Sort before rolling, shifting, or ranking:

```python
df = df.sort_values(["stock_code", "trade_date"], kind="mergesort")
```

Avoid future data such as `shift(-1)`.

## Examples work in the repository but not after installation

Run the installed-wheel smoke check:

```powershell
python -m build --outdir dist_public
python tools\check_release_artifacts.py dist_public
python tools\smoke_installed_wheel.py
```

The artifact check verifies that the built wheel and sdist contain the public
package, examples, license metadata, and no internal repository roots.

The smoke check installs the built wheel into a temporary target directory and
runs the public examples without relying on the repository source tree.

## `pip install` cannot read a local wheel on Windows

Some sandboxed Windows environments can create wheel files with restrictive
ACLs. Build into a writable repository output directory or fix local file
permissions, then rerun:

```powershell
python tools\smoke_installed_wheel.py path\to\jshs-0.1.0a1-py3-none-any.whl
```

This is a local filesystem issue, not a package metadata issue.
