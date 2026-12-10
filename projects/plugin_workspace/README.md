# Standalone V1 workspace kit

The optional workspace kit accompanies the skills-only desktop plugin. Extract the kit into a new directory, then run `scripts/start.ps1` on Windows x64 or `bash scripts/start.sh` on a supported Unix platform. The launcher checks the pinned uv archive digest, prepares the versioned Python environment and runs the synthetic installation smoke. Reusing the same release preserves local edits.

For real market data, extract the companion collector into the installed workspace and follow its README. The desktop plugin's setup skill continues to use the public V1 source workspace and the user's local TuShare credentials.
