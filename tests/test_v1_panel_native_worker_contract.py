from __future__ import annotations

from pathlib import Path


def test_worker_command_prefers_repo_local_cli_entrypoint(tmp_path: Path) -> None:
    from tools import benchmark_v1_panel_native_worker as worker

    entrypoint = tmp_path / "tools" / "benchmark_v1_panel_native.py"
    entrypoint.parent.mkdir()
    entrypoint.write_text("", encoding="utf-8")

    command = worker._worker_command(
        repo_root=tmp_path,
        spec_path=tmp_path / "spec.json",
        case_id="P1",
        output_dir=tmp_path / "output",
        panel_path=tmp_path / "panel.parquet",
        baseline_legacy_contract=False,
    )

    assert Path(command[1]) == entrypoint.resolve()
