from __future__ import annotations

import json
from pathlib import Path

import pytest

from tools.change_surface_metrics import aggregate_change_surface_metrics
from tools.change_surface_metrics import main as change_surface_metrics_main
from tools.public_surface_metrics import collect_public_surface_metrics


ROOT = Path(__file__).resolve().parents[1]
INVENTORY_PATH = ROOT / "config" / "module_inventory.json"

pytestmark = pytest.mark.unit


def test_public_surface_metrics_match_inventory_baseline() -> None:
    inventory = json.loads(INVENTORY_PATH.read_text(encoding="utf-8"))
    expected = inventory["public_surface_metrics"]

    actual = collect_public_surface_metrics(
        root=ROOT,
        public_cli_paths=inventory["tool_entrypoint_policy"]["categories"]["public"],
        facade_modules=expected["facade_modules"],
        compatibility_entries=expected["compatibility_entries"],
    )

    assert actual.pop("failures") == []
    assert actual == expected


def test_route_scanner_counts_decorators_and_url_rules(tmp_path: Path) -> None:
    web_root = tmp_path / "web"
    web_root.mkdir()
    (web_root / "routes.py").write_text(
        """
def create(blueprint):
    @blueprint.get("/catalog")
    def catalog():
        return {}

    blueprint.add_url_rule("/health", "health", lambda: {})
""",
        encoding="utf-8",
    )
    (web_root / "tests").mkdir()
    (web_root / "tests" / "test_routes.py").write_text(
        '@app.get("/ignored")\ndef ignored():\n    return {}\n',
        encoding="utf-8",
    )

    actual = collect_public_surface_metrics(
        root=tmp_path,
        public_cli_paths=[],
        facade_modules=[],
        compatibility_entries=[],
    )

    assert actual["route_declaration_count"] == 2
    assert actual["route_declarations_by_file"] == {"web/routes.py": 2}
    assert actual["failures"] == []


def test_surface_metrics_fail_closed_for_missing_declared_paths(tmp_path: Path) -> None:
    actual = collect_public_surface_metrics(
        root=tmp_path,
        public_cli_paths=[],
        facade_modules=["web/missing_facade.py"],
        compatibility_entries=["web/missing_compatibility.py"],
    )

    assert actual["facade_module_count"] == 1
    assert actual["compatibility_entry_count"] == 1
    assert actual["failures"] == [
        "facade modules references missing file: web/missing_facade.py",
        "compatibility entries references missing file: web/missing_compatibility.py",
    ]


def test_surface_metrics_rejects_absolute_declared_paths(tmp_path: Path) -> None:
    actual = collect_public_surface_metrics(
        root=tmp_path,
        public_cli_paths=[],
        facade_modules=["C:" + chr(92) + "workspace" + chr(92) + "facade.py"],
        compatibility_entries=[],
    )

    assert actual["failures"] == [
        "facade modules contains an invalid relative path: 'C:/workspace/facade.py'"
    ]


def test_aggregate_change_surface_metrics_reports_averages_and_delta() -> None:
    samples = [
        {
            "change_surface": {
                "changed_path_count": 2,
                "python_module_count": 1,
                "test_file_count": 1,
                "owner_count": 2,
                "local_gate_count": 3,
                "authority_doc_count": 1,
                "unknown_path_count": 0,
            }
        },
        {
            "change_surface": {
                "changed_path_count": 4,
                "python_module_count": 3,
                "test_file_count": 2,
                "owner_count": 4,
                "local_gate_count": 5,
                "authority_doc_count": 3,
                "unknown_path_count": 1,
            }
        },
    ]

    trend = aggregate_change_surface_metrics(samples)

    assert trend["schema_version"] == 1
    assert trend["sample_count"] == 2
    assert trend["averages"] == {
        "changed_path_count": 3.0,
        "python_module_count": 2.0,
        "test_file_count": 1.5,
        "owner_count": 3.0,
        "local_gate_count": 4.0,
        "authority_doc_count": 2.0,
        "unknown_path_count": 0.5,
    }
    assert trend["first"]["python_module_count"] == 1
    assert trend["latest"]["python_module_count"] == 3
    assert trend["delta_latest_minus_first"]["python_module_count"] == 2
    assert trend["samples"] == [
        samples[0]["change_surface"],
        samples[1]["change_surface"],
    ]


def test_aggregate_change_surface_metrics_rejects_invalid_samples() -> None:
    with pytest.raises(ValueError, match="non-negative integer"):
        aggregate_change_surface_metrics(
            [
                {
                    "change_surface": {
                        "changed_path_count": True,
                    }
                }
            ]
        )

    with pytest.raises(ValueError, match="at least one"):
        aggregate_change_surface_metrics([])


def test_aggregate_change_surface_history_outputs_sorted_cross_change_trend(
    tmp_path: Path,
) -> None:
    first = tmp_path / "a-plan.json"
    second = tmp_path / "b-plan.json"
    output = tmp_path / "current-plan.json"
    first.write_text(
        json.dumps(
            {
                "change_surface": {
                    "changed_path_count": 2,
                    "python_module_count": 1,
                    "test_file_count": 1,
                    "owner_count": 2,
                    "local_gate_count": 3,
                    "authority_doc_count": 1,
                    "unknown_path_count": 0,
                }
            }
        ),
        encoding="utf-8",
    )
    second.write_text(
        json.dumps(
            {
                "change_surface": {
                    "changed_path_count": 4,
                    "python_module_count": 2,
                    "test_file_count": 1,
                    "owner_count": 3,
                    "local_gate_count": 4,
                    "authority_doc_count": 2,
                    "unknown_path_count": 0,
                }
            }
        ),
        encoding="utf-8",
    )

    assert change_surface_metrics_main(
        [
            "--plan",
            str(second),
            str(first),
            "--json-out",
            str(output),
        ]
    ) == 0
    payload = json.loads(output.read_text(encoding="utf-8"))
    trend = payload

    assert trend["sample_count"] == 2
    assert trend["first"]["changed_path_count"] == 2
    assert trend["latest"]["changed_path_count"] == 4
    assert trend["averages"]["python_module_count"] == 1.5
