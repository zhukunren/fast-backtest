# Local TuShare collection for the JSHS plugin

Run JSHS plugin setup first. The setup summary contains the installed workspace
and the path to its Python executable.

Extract the separate collector ZIP into that workspace. It adds
`tools/collect_plugin_market_data.py` and the V1 daily collector it calls.
Open your own terminal in the workspace. For a first build, choose a start and
end date appropriate for the intended research window.

```powershell
./.venv/Scripts/python.exe tools/collect_plugin_market_data.py --mode full --start-date 20240101 --end-date 20251231
```

On macOS use `./.venv/bin/python` in the same command. The collector uses
`TUSHARE_TOKEN` from your terminal if configured. Otherwise it reads the token
from a hidden terminal prompt and passes it in the environment of the collection
process. Use a TuShare account and data rights that cover your intended use. Map
the required fields to the permissions on that account.

The collector prints the path to the Parquet file. The prepared directory is
`market-data/tushare/` inside the installed workspace. The plugin can use that
path as the Panel input for backtests. It takes the local files as inputs, while
the terminal collector handles credentials and requests to the data provider.

Use `--dry-run` to check dates and the destination before contacting the
provider. Use `--mode incremental` for later updates to a previously built
Panel. Keep the stock catalog, trade calendar, and manifest beside the Parquet
file.
