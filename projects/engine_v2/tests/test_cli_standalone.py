from __future__ import annotations

import pytest

from engine_v2.adapters import cli
from engine_v2.adapters.shadow import ShadowAdapterRequest, run_shadow_adapter
from engine_v2.adapters.shadow_runner import ENGINE_MODES, run_shadow_case


pytestmark = pytest.mark.unit


def test_standalone_cli_exposes_only_current_v2_mode() -> None:
    assert ENGINE_MODES == ("v2",)


def test_standalone_case_writes_v2_artifacts_without_removed_v1_bridge(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_hold",
        engine_mode="v2",
        output_root=tmp_path,
    )

    assert artifacts.engine_mode == "v2"
    assert artifacts.v2_result is not None
    assert artifacts.v1_result is None
    assert artifacts.shadow_diff is None
    assert (artifacts.output_dir / "v2_result.json").is_file()
    assert not (artifacts.output_dir / "v1_result.json").exists()


def test_python_adapter_defaults_to_current_v2_mode(tmp_path) -> None:
    result = run_shadow_adapter(
        ShadowAdapterRequest(
            selector="legacy_next_open_hold",
            output_root=tmp_path,
        )
    )

    assert result.engine_mode == "v2"
    assert result.unexpected_diff_total == 0


def test_cli_rejects_removed_v2_shadow_mode() -> None:
    with pytest.raises(SystemExit, match="2"):
        cli.main(["--case", "legacy_next_open_hold", "--engine", "v2_shadow"])
