from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from integrations.openclaw import batch_candidate_example


pytestmark = pytest.mark.unit


def test_run_batch_candidate_example_ranks_by_final_net_value(monkeypatch, tmp_path) -> None:
    specs = (
        {"slug": "slow", "entry_step": 12, "hold_days": 8, "phase": 0},
        {"slug": "fast", "entry_step": 10, "hold_days": 4, "phase": 0},
    )
    class _NullEnv:
        def __enter__(self):
            return None

        def __exit__(self, exc_type, exc, tb):
            return False

    def _fake_scaffold(strategy_name: str, *, template_name: str, overwrite: bool):
        _ = template_name, overwrite
        module = f"strategy_library.generated.openclaw_{strategy_name}"
        path = tmp_path / f"{strategy_name}.py"
        path.write_text("# candidate\n", encoding="utf-8")
        return {
            "ok": True,
            "module": module,
            "path": str(path),
        }

    def _fake_module_to_path(module_name: str) -> Path:
        return tmp_path / f"{module_name.split('.')[-1]}.py"

    def _fake_write(path: Path, spec: dict[str, object]) -> None:
        path.write_text(f"# {spec['slug']}\n", encoding="utf-8")

    def _fake_validation(module_name: str) -> dict[str, object]:
        return {"ok": False, "decision": "REJECT", "module": module_name}

    def _fake_backtest(module_name: str, *, start_time: str, end_time: str) -> dict[str, object]:
        _ = start_time, end_time
        score = 1.21 if module_name.endswith("fast") else 1.08
        return {"ok": True, "module": module_name, "final_net_value": score}

    monkeypatch.setattr(batch_candidate_example, "CANDIDATE_SPECS", specs)
    monkeypatch.setattr(batch_candidate_example, "scaffold_strategy_module", _fake_scaffold)
    monkeypatch.setattr(batch_candidate_example, "module_to_path", _fake_module_to_path)
    monkeypatch.setattr(batch_candidate_example, "_write_candidate_module", _fake_write)
    monkeypatch.setattr(batch_candidate_example, "resolve_tmp_root", lambda: tmp_path)
    monkeypatch.setattr(batch_candidate_example, "prepare_sample_data", lambda sample_dir: None)
    monkeypatch.setattr(batch_candidate_example, "with_test_env", lambda sample_dir, profile_timing=False: _NullEnv())
    monkeypatch.setattr(batch_candidate_example, "run_validation", _fake_validation)
    monkeypatch.setattr(batch_candidate_example, "run_backtest", _fake_backtest)

    result = batch_candidate_example.run_batch_candidate_example(
        start_time="20250102",
        end_time="20250331",
        keep_generated=False,
    )

    assert result["ok"] is True
    assert result["candidate_count"] == 2
    assert result["winner"]["slug"] == "fast"
    assert [item["rank"] for item in result["candidates"]] == [1, 2]
    assert not (tmp_path / "openclaw_batch_slow.py").exists()
    assert not (tmp_path / "openclaw_batch_fast.py").exists()


def test_batch_candidate_main_emits_json(monkeypatch, capsys) -> None:
    monkeypatch.setattr(
        batch_candidate_example,
        "run_batch_candidate_example",
        lambda: {"ok": True, "candidate_count": 3, "winner": {"slug": "fast"}},
    )

    rc = batch_candidate_example.main()
    payload = json.loads(capsys.readouterr().out)

    assert rc == 0
    assert payload["candidate_count"] == 3
    assert payload["winner"]["slug"] == "fast"
