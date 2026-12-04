# JSHS Strategy Research

Set up a local JSHS V1 workspace and run a daily strategy example from Codex.
Install the desktop plugin, then select Start setup in a local workspace.
Setup provisions Python 3.12 and the workspace dependencies, generates
synthetic prices and writes a backtest summary and an equity curve. Network
permission is needed for the first dependency download.

The assembled release includes the public V1 sources needed for the sample
and local strategy authoring. When developing the plugin directly from a Git
checkout, the setup skill verifies that checkout.

For real prices, point the strategy skill to a compatible local Parquet bundle.
The separate TuShare collector distribution runs in the user's terminal and
writes a bundle for the plugin to read. The plugin setup uses synthetic prices
so that the example runs without a market-data account.
