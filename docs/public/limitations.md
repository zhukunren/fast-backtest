# Limitations

`jshs` is currently an alpha package.

Current limitations:

- Daily long-only backtests only.
- No database or TuShare dependency in the base install.
- No public Web UI package.
- No stable benchmark claim yet.
- No promise that internal root modules remain import-compatible.

Use `src/jshs/` as the public API boundary. Internal application code remains in
the private workspace until it is deliberately moved behind the `jshs` package.
