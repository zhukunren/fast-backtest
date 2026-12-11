"""Tests for factor authoring tools."""

import hashlib
import json
import os
import py_compile
import tomllib
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from factor_runtime.authoring import factor_template_directory, invoke_factor_factory, load_factor_factory
from factor_runtime.authoring_tools import (
    compare_factor_definitions,
    list_templates,
    scaffold_from_template,
    validate_factor_suite,
)
from factor_runtime.config import bind_factor_definition, load_factor_config


@pytest.fixture
def repo_root():
    return Path(__file__).resolve().parents[2]


def test_standalone_factor_staging_keeps_public_sources_and_version(repo_root, tmp_path):
    from tools.build_factor_research import _stage_distribution

    stage = tmp_path / "source"
    version = _stage_distribution(repo_root, stage)
    metadata = tomllib.loads((stage / "pyproject.toml").read_text(encoding="utf-8"))
    provenance = json.loads((stage / "factor_runtime/build_source.json").read_text(encoding="utf-8"))
    assert metadata["project"]["name"] == "jshs-factor-research"
    assert metadata["project"]["version"] == provenance["workspace_version"] == version
    assert metadata["project"]["scripts"] == {"jshs-factor": "factor_runtime.cli:main"}
    assert (
        provenance["files"]["factor_runtime/cli.py"]["source"] == "projects/factor_research/src/factor_runtime/cli.py"
    )
    for relative in (
        "factor_runtime/cli.py",
        "factor_library/templates/momentum_template.config.ini",
        "quant_runtime/stores.py",
    ):
        assert hashlib.sha256((stage / relative).read_bytes()).hexdigest() == provenance["files"][relative]["sha256"]
    assert (stage / "core/panel/storage.py").is_file()
    generated = sorted((stage / "factor_library/generated").iterdir(), key=lambda path: path.name.casefold())
    assert generated == [stage / "factor_library/generated/__init__.py"]
    assert not any((stage / name).exists() for name in ("app", "backtest", "web", "tools", "strategy_library"))


def test_list_templates(repo_root):
    """Test template discovery and metadata extraction."""
    templates = list_templates(repo_root)

    assert isinstance(templates, list)
    assert len(templates) > 0

    # Check for expected templates
    template_names = {t["name"] for t in templates if "error" not in t}
    assert "momentum_template" in template_names

    # Verify metadata structure
    for template in templates:
        if "error" in template:
            continue
        assert "name" in template
        assert "path" in template
        assert "module" in template
        assert "factor_name" in template
        assert "family" in template
        assert "title" in template
        assert "direction" in template
        assert "horizons" in template


def test_migrated_template_supports_legacy_source_and_config_paths(repo_root, capsys):
    from importlib.resources import files

    from tools import codex_factor

    template_directory = repo_root / "projects/factor_research/src/factor_library/templates"
    legacy = repo_root / "factor_library/templates/momentum_template.py"

    assert factor_template_directory(repo_root) == template_directory
    assert files("factor_library.templates").joinpath("momentum_template.config.ini").is_file()
    assert codex_factor.command_check(str(legacy), config_path=str(legacy.with_suffix(".config.ini"))) == 0
    checked = json.loads(capsys.readouterr().out)
    assert checked["module"] == (template_directory / legacy.name).relative_to(repo_root).as_posix()
    assert checked["config"] == (
        (template_directory / legacy.with_suffix(".config.ini").name).relative_to(repo_root).as_posix()
    )


def test_scaffold_from_template_basic(repo_root, tmp_path):
    """Test basic template scaffolding."""
    # Override repo_root to use tmp_path
    templates_dir = tmp_path / "factor_library" / "templates"
    generated_dir = tmp_path / "factor_library" / "generated"
    templates_dir.mkdir(parents=True)
    generated_dir.mkdir(parents=True)

    # Copy a template
    original_template = factor_template_directory(repo_root) / "momentum_template.py"

    (templates_dir / "momentum_template.py").write_text(original_template.read_text(encoding="utf-8"), encoding="utf-8")

    result = scaffold_from_template("momentum_template", "my_momentum", repo_root=tmp_path)

    assert result["status"] == "success"
    assert "output_path" in result
    assert "my_momentum" in result["output_path"]

    output_file = tmp_path / result["output_path"]
    assert output_file.exists()

    # Verify name was replaced
    content = output_file.read_text(encoding="utf-8")
    assert 'FACTOR_NAME = "my_momentum"' in content
    assert 'FACTOR_NAME = "momentum_template"' not in content


def test_scaffold_with_overrides(repo_root, tmp_path):
    """Test template scaffolding with parameter overrides."""
    templates_dir = tmp_path / "factor_library" / "templates"
    generated_dir = tmp_path / "factor_library" / "generated"
    templates_dir.mkdir(parents=True)
    generated_dir.mkdir(parents=True)

    original_template = factor_template_directory(repo_root) / "momentum_template.py"

    (templates_dir / "momentum_template.py").write_text(original_template.read_text(encoding="utf-8"), encoding="utf-8")

    result = scaffold_from_template(
        "momentum_template",
        "fast_momentum",
        repo_root=tmp_path,
        overrides={"periods": 5, "direction": -1, "horizons": [1, 5]},
    )

    assert result["status"] == "success"

    output_file = tmp_path / result["output_path"]
    graph, _, definition = invoke_factor_factory(str(output_file), repo_root=tmp_path)
    assert dict(graph.nodes[0].params) == {"periods": 5}
    assert graph.nodes[0].lookback == 5
    assert definition.read_lookback == 5
    assert definition.direction == -1
    assert definition.evaluation.horizons == (1, 5)
    config = load_factor_config(tmp_path / result["config_path"])
    bind_factor_definition(definition, config)


def test_validate_factor_suite(repo_root):
    """Test batch factor validation."""
    modules = ["factor_library.generated.m5"]

    templates_dir = factor_template_directory(repo_root)
    for template_file in sorted(templates_dir.glob("*_template.py"), key=lambda path: path.name.casefold()):
        modules.append(f"factor_library.templates.{template_file.stem}")

    result = validate_factor_suite(modules, repo_root=repo_root)

    assert "total" in result
    assert "valid" in result
    assert "invalid" in result
    assert "results" in result

    assert result["total"] == len(modules)
    assert result["valid"] + result["invalid"] == result["total"]

    # Check result structure
    for item in result["results"]:
        assert "module" in item
        assert "status" in item

        if item["status"] == "valid":
            assert "factor_name" in item
            assert "family" in item
            assert "horizons" in item


def test_compare_factor_definitions(repo_root):
    """Test factor comparison functionality."""
    templates_dir = factor_template_directory(repo_root)

    template_modules = [
        f"factor_library.templates.{f.stem}"
        for f in sorted(templates_dir.glob("*_template.py"), key=lambda path: path.name.casefold())
        if not f.name.startswith("_")
    ]

    assert len(template_modules) >= 2

    result = compare_factor_definitions(template_modules[:3], repo_root=repo_root)

    assert "factors" in result
    assert "count" in result
    assert "differences" in result

    # Count factors successfully loaded (no error)
    valid_factors = [f for f in result["factors"] if "error" not in f]
    assert result["count"] == len(result["factors"])  # Total count includes all attempts
    assert len(valid_factors) >= 2  # At least two should succeed

    # Check factor structure for valid ones
    for factor in valid_factors:
        assert "module" in factor
        assert "name" in factor
        assert "family" in factor
        assert "direction" in factor
        assert "horizons" in factor
        assert "preprocessing" in factor


def test_scaffold_duplicate_error(repo_root, tmp_path):
    """Test error handling when output already exists."""
    templates_dir = tmp_path / "factor_library" / "templates"
    generated_dir = tmp_path / "factor_library" / "generated"
    templates_dir.mkdir(parents=True)
    generated_dir.mkdir(parents=True)

    original_template = factor_template_directory(repo_root) / "momentum_template.py"

    (templates_dir / "momentum_template.py").write_text(original_template.read_text(encoding="utf-8"), encoding="utf-8")

    # Create first time - should succeed
    result1 = scaffold_from_template("momentum_template", "duplicate_test", repo_root=tmp_path)
    assert result1["status"] == "success"

    # Try again - should fail
    result2 = scaffold_from_template("momentum_template", "duplicate_test", repo_root=tmp_path)
    assert result2["status"] == "error"
    assert "already exists" in result2["message"]


def test_scaffold_missing_template_error(repo_root, tmp_path):
    """Test error handling for missing template."""
    result = scaffold_from_template("nonexistent_template", "new_factor", repo_root=tmp_path)

    assert result["status"] == "error"
    assert "not found" in result["message"]


@pytest.mark.parametrize(
    "template_name,node_id,parameter,read_lookback",
    [
        ("bollinger_template", "middle_band", "window", 7),
        ("event_driven_template", "momentum", "periods", 20),
        ("macd_template", "slow_ema", "span", 42),
        ("momentum_template", "momentum", "periods", 7),
        ("rsi_template", "avg_gains", "window", 8),
        ("value_template", "high_60", "window", 7),
        ("volatility_template", "volatility_20", "window", 8),
        ("volume_template", "volume_avg_20", "window", 7),
    ],
)
def test_all_templates_scaffold_check_and_evaluate(
    repo_root, tmp_path, monkeypatch, capsys, template_name, node_id, parameter, read_lookback
):
    from tools import codex_factor

    templates_dir = tmp_path / "factor_library" / "templates"
    templates_dir.mkdir(parents=True)
    original = factor_template_directory(repo_root) / f"{template_name}.py"
    (templates_dir / original.name).write_text(original.read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setattr(codex_factor, "ROOT", tmp_path)
    assert codex_factor.command_scaffold_template(template_name, "custom_factor", 7, 1, "3") == 0
    payload = json.loads(capsys.readouterr().out)
    source_path = tmp_path / payload["output_path"]
    graph, _, definition = invoke_factor_factory(str(source_path), repo_root=tmp_path)
    period_node = next(node for node in graph.nodes if node.node_id == node_id)
    assert period_node.params[parameter] == 7
    assert definition.read_lookback == read_lookback
    assert definition.name == "custom_factor"
    assert definition.direction == 1
    assert definition.evaluation.horizons == (3,)
    assert definition.label_tail == 3
    assert definition.objective_horizon in {None, 3}
    config = load_factor_config(tmp_path / payload["config_path"])
    bind_factor_definition(definition, config)
    assert codex_factor.command_check(str(source_path)) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "Passed"

    dates = pd.bdate_range("2024-01-01", periods=80)
    panel = pd.DataFrame(
        [
            {
                "trade_date": date,
                "stock_code": f"30000{stock}.SZ",
                "open": 10 + stock + day * 0.02,
                "close": 10 + stock + day * (0.03 + stock * 0.01) + np.sin(day * 0.7 + stock),
                "high": 12 + stock + day * (0.03 + stock * 0.01) + np.sin(day * 0.7 + stock),
                "volume": 100 + (day * (stock + 1)) % 43,
            }
            for stock in range(6)
            for day, date in enumerate(dates)
        ]
    )
    panel_path = tmp_path / "panel.csv"
    panel.to_csv(panel_path, index=False)
    output = tmp_path / "result"
    assert (
        codex_factor.main(
            ["evaluate", "--module", str(source_path), "--panel", str(panel_path), "--output", str(output)]
        )
        == 0
    )
    evaluated = json.loads(capsys.readouterr().out)
    assert evaluated["status"] in {"Passed", "Unmet", "Diagnostic"}
    assert (output / "summary.json").is_file()


@pytest.mark.parametrize(
    "overrides",
    [
        {"periods": 0},
        {"periods": 1.5},
        {"direction": 0},
        {"direction": True},
        {"horizons": []},
        {"horizons": [0]},
        {"horizons": [1.5]},
        {"unknown": 5},
    ],
)
def test_invalid_overrides_create_no_output(repo_root, tmp_path, overrides):
    templates_dir = tmp_path / "factor_library" / "templates"
    templates_dir.mkdir(parents=True)
    original = factor_template_directory(repo_root) / "momentum_template.py"
    (templates_dir / original.name).write_text(original.read_text(encoding="utf-8"), encoding="utf-8")
    result = scaffold_from_template("momentum_template", "invalid", repo_root=tmp_path, overrides=overrides)
    assert result["status"] == "error"
    assert not (tmp_path / "factor_library" / "generated" / "invalid.py").exists()
    assert not (tmp_path / "factor_library" / "generated" / "invalid.config.ini").exists()


def test_scaffold_does_not_replace_orphan_config(repo_root, tmp_path):
    templates_dir = tmp_path / "factor_library" / "templates"
    templates_dir.mkdir(parents=True)
    original = factor_template_directory(repo_root) / "momentum_template.py"
    (templates_dir / original.name).write_text(original.read_text(encoding="utf-8"), encoding="utf-8")
    config = tmp_path / "factor_library" / "generated" / "existing.config.ini"
    config.parent.mkdir()
    config.write_text("existing configuration", encoding="utf-8")
    result = scaffold_from_template("momentum_template", "existing", repo_root=tmp_path)
    assert result["status"] == "error"
    assert config.read_text(encoding="utf-8") == "existing configuration"
    assert not config.with_name("existing.py").exists()


def test_scaffold_rejects_factory_failure_without_placeholder_config(repo_root, tmp_path):
    templates_dir = tmp_path / "factor_library" / "templates"
    templates_dir.mkdir(parents=True)
    original = factor_template_directory(repo_root) / "momentum_template.py"
    source = original.read_text(encoding="utf-8").replace(
        "return graph, definition", 'raise ValueError("broken factory")'
    )
    (templates_dir / original.name).write_text(source, encoding="utf-8")
    result = scaffold_from_template("momentum_template", "broken", repo_root=tmp_path)
    assert result["status"] == "error"
    assert "broken factory" in result["message"]
    assert not (tmp_path / "factor_library" / "generated" / "broken.py").exists()
    assert not (tmp_path / "factor_library" / "generated" / "broken.config.ini").exists()


def test_factor_loader_reads_same_size_same_timestamp_source_edit(tmp_path):
    path = tmp_path / "factor.py"
    path.write_text('def build_factor():\n    return "first"\n', encoding="utf-8")
    py_compile.compile(str(path), doraise=True)
    initial_stat = path.stat()
    first, _, _ = load_factor_factory("factor", repo_root=tmp_path)
    assert first() == "first"
    path.write_text('def build_factor():\n    return "other"\n', encoding="utf-8")
    os.utime(path, ns=(initial_stat.st_atime_ns, initial_stat.st_mtime_ns))
    updated, _, _ = load_factor_factory("factor", repo_root=tmp_path)
    assert updated() == "other"


def test_factor_loader_separates_roots_and_supports_relative_imports(tmp_path):
    for name in ("first", "other"):
        root = tmp_path / name
        package = root / "custom_factors"
        package.mkdir(parents=True)
        (package / "__init__.py").write_text("", encoding="utf-8")
        (package / "helper.py").write_text(f'VALUE = "{name}"\n', encoding="utf-8")
        (package / "factor.py").write_text(
            "from .helper import VALUE\ndef build_factor():\n    return VALUE\n", encoding="utf-8"
        )
        factory, _, _ = load_factor_factory("custom_factors.factor", repo_root=root)
        assert factory() == name


def test_factor_loader_accepts_absolute_source_outside_repo(repo_root, tmp_path):
    path = tmp_path / "external_factor.py"
    path.write_text('def build_factor():\n    return "external"\n', encoding="utf-8")
    factory, loaded_path, _ = load_factor_factory(str(path), repo_root=repo_root)
    assert factory() == "external"
    assert loaded_path == path.resolve()


def test_minimal_cli_scaffold_is_checkable(tmp_path, monkeypatch, capsys):
    from tools import codex_factor

    monkeypatch.setattr(codex_factor, "ROOT", tmp_path)
    monkeypatch.setattr(codex_factor, "GENERATED_ROOT", tmp_path / "factor_library" / "generated")
    assert codex_factor.command_scaffold("minimal", force=False) == 0
    payload = json.loads(capsys.readouterr().out)
    assert codex_factor.command_check(payload["module"]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "Passed"


def test_cli_scaffold_invalid_horizons_and_compare_errors_are_structured(capsys):
    from tools import codex_factor

    assert codex_factor.command_scaffold_template("momentum_template", "bad", horizons="1,no") == 1
    assert json.loads(capsys.readouterr().out)["status"] == "error"
    assert codex_factor.command_compare(["factor_library.templates.momentum_template", "missing_factor"]) == 1
    assert "error" in json.loads(capsys.readouterr().out)["factors"][1]


def test_compare_exposes_period_changes_and_suite_rejects_config_drift(repo_root, tmp_path):
    templates_dir = tmp_path / "factor_library" / "templates"
    templates_dir.mkdir(parents=True)
    original = factor_template_directory(repo_root) / "momentum_template.py"
    (templates_dir / original.name).write_text(original.read_text(encoding="utf-8"), encoding="utf-8")
    modules = []
    for name, periods in (("fast", 5), ("slow", 10)):
        result = scaffold_from_template("momentum_template", name, repo_root=tmp_path, overrides={"periods": periods})
        assert result["status"] == "success"
        modules.append(result["module"])
    comparison = compare_factor_definitions(modules, repo_root=tmp_path)
    assert comparison["differences"]["read_lookback"] == {"fast": 5, "slow": 10}
    assert comparison["differences"]["node_parameters"] == {
        "fast": {"momentum": {"periods": 5}},
        "slow": {"momentum": {"periods": 10}},
    }
    assert validate_factor_suite(modules, repo_root=tmp_path)["valid"] == 2
    config_path = tmp_path / "factor_library" / "generated" / "fast.config.ini"
    config_path.write_text(
        config_path.read_text(encoding="utf-8").replace("direction = 1", "direction = -1"), encoding="utf-8"
    )
    validation = validate_factor_suite(modules, repo_root=tmp_path)
    assert validation["valid"] == 1
    assert "source/config mismatch" in validation["results"][0]["error"]
    comparison = compare_factor_definitions(modules, repo_root=tmp_path)
    assert "source/config mismatch" in comparison["factors"][0]["error"]
