from __future__ import annotations

from tools.strategy_migration_local_capture import _market_output_names, _module_info


def test_local_capture_resolves_root_strategy_owner() -> None:
    owner, path = _module_info("strategy_library.generated.codex_2024_now_5up_large_shadow")
    assert owner == "strategy_library/generated/codex_2024_now_5up_large_shadow.py"
    assert path.is_file()


def test_local_capture_tracks_declared_market_outputs_separately() -> None:
    from strategies.api import load_strategy_descriptor

    descriptor = load_strategy_descriptor(
        "strategy_library.generated.codex_2021_now_acceptance_quality_3x2",
        reload_module=True,
    )
    names = _market_output_names(descriptor.spec)
    assert "market_pos_ratio" in names
    assert "accept_rank" in names
