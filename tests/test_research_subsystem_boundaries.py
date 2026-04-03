from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import research.cli as research_cli


ROOT = Path(__file__).resolve().parents[1]


def test_research_cli_discovers_top_level_entrypoints() -> None:
    entries = research_cli.discover_research_entrypoints()

    assert "search_broad_template_candidates" in entries
    assert "search_focus_medium_frontier" in entries
    assert "__main__" not in entries
    assert "cli" not in entries
    assert "dynamic_strategy_proxy" not in entries


def test_research_cli_run_invokes_entrypoint_main(monkeypatch) -> None:
    seen: dict[str, object] = {}

    def _fake_import(module_name: str):
        def _main() -> int:
            seen["argv"] = list(__import__("sys").argv)
            return 7

        seen["module"] = module_name
        return SimpleNamespace(main=_main)

    monkeypatch.setattr("research.cli.importlib.import_module", _fake_import)

    out = research_cli.run_research_entrypoint("demo_entry", ["--", "--flag", "1"])

    assert out == 7
    assert seen["module"] == "research.demo_entry"
    assert seen["argv"] == ["research.demo_entry", "--flag", "1"]


def test_research_requirements_entry_exists() -> None:
    path = ROOT / "research" / "requirements.txt"
    assert path.is_file()
    assert "-r ../requirements.txt" in path.read_text(encoding="utf-8")


def test_research_scripts_use_runtime_layout_for_runs_root() -> None:
    bad_patterns = [
        'ROOT / "research" / "_runs"',
        'RESEARCH_ROOT / "_runs"',
        'Path(r"D:\\项目\\急速回测_重构版")',
    ]
    for path in sorted((ROOT / "research").rglob("*.py"), key=lambda p: str(p).casefold()):
        text = path.read_text(encoding="utf-8")
        assert all(pattern not in text for pattern in bad_patterns), str(path.relative_to(ROOT))


def test_research_root_has_no_strategy_wrapper_files_or_slot_search_shells() -> None:
    wrapper_files: list[str] = []
    for path in sorted((ROOT / "research").glob("*.py"), key=lambda p: p.name.casefold()):
        text = path.read_text(encoding="utf-8")
        if text.startswith('"""Compatibility wrapper for moved research strategy module."""'):
            wrapper_files.append(str(path.relative_to(ROOT)))

    assert wrapper_files == []
    assert not (ROOT / "research" / "slot_search_notiming_t2").exists()
    assert not (ROOT / "research" / "slot_search_tighter_loosemom").exists()


def test_research_cli_entries_all_define_main() -> None:
    entries = research_cli.discover_research_entrypoints()
    for entry in entries:
        path = ROOT / "research" / f"{entry}.py"
        assert research_cli._defines_main(path), entry
