"""Release-isolated rollback drill for the V1 D4 acceptance harness."""
from __future__ import annotations

import json
from pathlib import Path
from uuid import uuid4

try:
    from tools.v1_d4_process import run_release_probe, tree_hash
except ModuleNotFoundError:
    from v1_d4_process import run_release_probe, tree_hash  # type: ignore[no-redef]


def run_rollback_drill(
    args,
    *,
    script_path: Path,
    baseline_repo: Path,
    output_root: Path,
    candidate_summary: dict[str, object],
) -> dict[str, object]:
    from backtest.artifacts.generation import (
        ArtifactSource,
        publish_artifact_generation,
        resolve_current_generation,
        stage_artifact_generation,
    )

    drill_root = output_root / "rollback_drill"
    candidate_output = drill_root / "candidate_release_output"
    source = drill_root / "candidate_diagnostics.json"
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text(json.dumps(candidate_summary, ensure_ascii=True, indent=2), encoding="utf-8")
    generation_id = f"d4-{uuid4().hex[:12]}"
    artifact = ArtifactSource(
        path=source,
        relative_path="diagnostics/v1_d4_release_evidence.json",
        catalog_key="diagnostics",
    )
    stage_artifact_generation(candidate_output, generation_id, (artifact,))
    published = publish_artifact_generation(candidate_output, generation_id)
    resolved = resolve_current_generation(candidate_output)
    release_root = published.generation_dir.parent.parent
    before = tree_hash(release_root)
    old_probe = run_release_probe(
        args,
        script_path=script_path,
        release_name="rollback_old_release",
        repo_root=baseline_repo,
        engine_id="legacy",
        run_index=0,
        output_root=drill_root,
    )
    after = tree_hash(release_root)
    old_output = Path(str(old_probe["run_output_root"]))
    old_generation_written = any(old_output.rglob("artifact_generations"))
    old_reader = (baseline_repo / "backtest" / "artifacts" / "generation.py").is_file()
    return {
        "ok": bool(
            before == after
            and published.generation_id == resolved.generation_id
            and not old_generation_written
            and not old_reader
        ),
        "candidate_generation_id": generation_id,
        "candidate_generation_dir": str(published.generation_dir),
        "candidate_generation_hash_before_rollback": before,
        "candidate_generation_hash_after_rollback": after,
        "candidate_generation_unchanged": before == after,
        "old_release_generation_reader_available": old_reader,
        "old_release_wrote_schema_v2_generation": old_generation_written,
    }


__all__ = ["run_rollback_drill"]
