"""Tests for factor authoring tools."""
import pytest
from pathlib import Path

from factor_runtime.authoring_tools import (
    list_templates,
    scaffold_from_template,
    validate_factor_suite,
    compare_factor_definitions,
)


@pytest.fixture
def repo_root():
    return Path(__file__).resolve().parents[1]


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


def test_scaffold_from_template_basic(repo_root, tmp_path):
    """Test basic template scaffolding."""
    # Override repo_root to use tmp_path
    templates_dir = tmp_path / "factor_library" / "templates"
    generated_dir = tmp_path / "factor_library" / "generated"
    templates_dir.mkdir(parents=True)
    generated_dir.mkdir(parents=True)

    # Copy a template
    original_template = repo_root / "factor_library" / "templates" / "momentum_template.py"
    if not original_template.exists():
        pytest.skip("momentum_template.py not found")

    (templates_dir / "momentum_template.py").write_text(
        original_template.read_text(encoding="utf-8"),
        encoding="utf-8"
    )

    result = scaffold_from_template(
        "momentum_template",
        "my_momentum",
        repo_root=tmp_path,
    )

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

    original_template = repo_root / "factor_library" / "templates" / "momentum_template.py"
    if not original_template.exists():
        pytest.skip("momentum_template.py not found")

    (templates_dir / "momentum_template.py").write_text(
        original_template.read_text(encoding="utf-8"),
        encoding="utf-8"
    )

    result = scaffold_from_template(
        "momentum_template",
        "fast_momentum",
        repo_root=tmp_path,
        overrides={
            "periods": 5,
            "direction": -1,
            "horizons": [1, 5],
        },
    )

    assert result["status"] == "success"

    output_file = tmp_path / result["output_path"]
    content = output_file.read_text(encoding="utf-8")

    assert 'params={"periods": 5}' in content
    assert "direction=-1" in content
    assert "horizons=(1, 5)" in content


def test_validate_factor_suite(repo_root):
    """Test batch factor validation."""
    modules = [
        "factor_library.generated.m5",
    ]

    # Add templates if they exist
    templates_dir = repo_root / "factor_library" / "templates"
    if templates_dir.exists():
        for template_file in templates_dir.glob("*_template.py"):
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
    modules = [
        "factor_library.generated.m5",
    ]

    # Add two templates for comparison
    templates_dir = repo_root / "factor_library" / "templates"
    if templates_dir.exists():
        template_modules = [
            f"factor_library.templates.{f.stem}"
            for f in templates_dir.glob("*_template.py")
        ]
        modules.extend(template_modules[:2])  # Take first two templates

    if len(modules) < 2:
        pytest.skip("Need at least 2 factors to compare")

    result = compare_factor_definitions(modules, repo_root=repo_root)

    assert "factors" in result
    assert "count" in result
    assert "differences" in result

    # Count factors successfully loaded (no error)
    valid_factors = [f for f in result["factors"] if "error" not in f]
    assert result["count"] == len(result["factors"])  # Total count includes all attempts
    assert len(valid_factors) >= 1  # At least one should succeed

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

    original_template = repo_root / "factor_library" / "templates" / "momentum_template.py"
    if not original_template.exists():
        pytest.skip("momentum_template.py not found")

    (templates_dir / "momentum_template.py").write_text(
        original_template.read_text(encoding="utf-8"),
        encoding="utf-8"
    )

    # Create first time - should succeed
    result1 = scaffold_from_template(
        "momentum_template",
        "duplicate_test",
        repo_root=tmp_path,
    )
    assert result1["status"] == "success"

    # Try again - should fail
    result2 = scaffold_from_template(
        "momentum_template",
        "duplicate_test",
        repo_root=tmp_path,
    )
    assert result2["status"] == "error"
    assert "already exists" in result2["message"]


def test_scaffold_missing_template_error(repo_root, tmp_path):
    """Test error handling for missing template."""
    result = scaffold_from_template(
        "nonexistent_template",
        "new_factor",
        repo_root=tmp_path,
    )

    assert result["status"] == "error"
    assert "not found" in result["message"]
