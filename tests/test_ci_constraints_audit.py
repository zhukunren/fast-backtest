from __future__ import annotations

from pathlib import Path
import subprocess
import sys

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

from tools.audit_ci_constraints import audit_ci_constraints, parse_exact_pins


ROOT = Path(__file__).resolve().parents[1]


def test_parse_exact_pins_rejects_ranges_and_duplicates(tmp_path) -> None:
    path = tmp_path / "constraints.txt"
    path.write_text("demo==1.0\ndemo==1.0\nother>=2\n", encoding="utf-8")

    pins, violations = parse_exact_pins(path)

    assert pins == {"demo": "1.0"}
    assert {item["kind"] for item in violations} == {
        "duplicate_constraint",
        "constraint_not_exact",
    }


def test_current_ci_dependency_closure_is_exactly_pinned() -> None:
    payload = audit_ci_constraints()

    assert payload["ok"], payload["violations"]
    assert payload["closure_count"] > 20


def test_full_workspace_installs_and_pins_plotting_dependencies() -> None:
    requirements = {
        canonicalize_name(Requirement(line).name)
        for raw in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
        if (line := raw.strip()) and not line.startswith("#")
    }
    pins, violations = parse_exact_pins(ROOT / "constraints-ci.txt")
    assert not violations
    assert "matplotlib" in requirements
    assert {
        "matplotlib", "contourpy", "cycler", "fonttools", "kiwisolver", "pillow",
    } <= pins.keys()


def test_factor_core_import_does_not_require_matplotlib() -> None:
    # A fresh interpreter is essential: an already imported matplotlib would
    # hide the optional-dependency regression this test is intended to catch.
    script = '''
import importlib.abc
import sys

class NoMatplotlib(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname == "matplotlib" or fullname.startswith("matplotlib."):
            raise ModuleNotFoundError("blocked optional plotting dependency", name=fullname)
        return None

sys.meta_path.insert(0, NoMatplotlib())
import factor_runtime
from factor_runtime import FactorDefinition, FactorEvaluator, FactorRunResult
from factor_runtime.authoring import invoke_factor_factory
assert "factor_runtime.visualization" not in sys.modules
assert not any(name == "matplotlib" or name.startswith("matplotlib.") for name in sys.modules)
try:
    getattr(factor_runtime, "not_a_public_export")
except AttributeError:
    pass
else:
    raise AssertionError("unknown exports must raise AttributeError")
try:
    factor_runtime.plot_ic_time_series
except ModuleNotFoundError as exc:
    assert exc.name == "matplotlib" or exc.name.startswith("matplotlib.")
else:
    raise AssertionError("explicit plotting must not silently hide a missing dependency")
'''
    completed = subprocess.run(
        [sys.executable, "-B", "-c", script], cwd=ROOT,
        capture_output=True, text=True, timeout=30, check=False,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr


def test_factor_plot_exports_resolve_to_the_existing_implementation() -> None:
    import factor_runtime
    from factor_runtime import visualization

    for name in factor_runtime._PLOT_EXPORTS:
        assert getattr(factor_runtime, name) is getattr(visualization, name)
