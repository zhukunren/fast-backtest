from __future__ import annotations

from tools.v2_signal_acceptance_matrix import run_signal_acceptance_matrix, matrix_exit_code


def test_v2_signal_acceptance_matrix_runs_template() -> None:
    payload = run_signal_acceptance_matrix(strategy="strategies.templates.v2_panel_strategy_template")

    assert payload["summary"]["case_count"] == 1
    assert payload["summary"]["completed"] == 1
    assert payload["summary"]["failed"] == 0
    assert payload["summary"]["total_intents"] > 0
    assert payload["cases"][0]["side_counts"]
    assert set(payload["cases"][0]["side_counts"]).issubset({"long", "exit_long"})
    assert matrix_exit_code(payload["summary"]) == 0
