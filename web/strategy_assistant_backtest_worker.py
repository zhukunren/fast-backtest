"""Host-only entry point for verified snapshots outside the project directory."""

import os

from web.library_worker import main

if __name__ == "__main__":
    # Only the trusted parent supplies WorkerSetup and verifies the captured
    # source hash. Keep this exception inside this child, never the Web server
    # or the sandboxed analyst process.
    os.environ["ALLOW_UNSAFE_STRATEGY_PATH"] = "1"
    # Empty frozen selectors mean no PIT snapshot, even if the service has
    # since enabled a different snapshot through environment fallbacks.
    for key in ("PIT_SNAPSHOT_ROOT", "PIT_SNAPSHOT_ID", "PIT_SNAPSHOT_VERSION"):
        os.environ.pop(key, None)
    main()
