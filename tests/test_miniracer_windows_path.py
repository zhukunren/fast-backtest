from __future__ import annotations

import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.mark.integration
@pytest.mark.skipif(sys.platform != "win32", reason="Windows native resource path regression")
def test_miniracer_starts_and_calls_javascript_from_a_unicode_installation_path(tmp_path: Path) -> None:
    spec = importlib.util.find_spec("py_mini_racer")
    assert spec is not None and spec.origin is not None, "the Windows AkShare dependency must be installed"
    package = Path(spec.origin).parent
    dependencies = tmp_path / "中文依赖"
    destination = dependencies / "py_mini_racer"
    for source in sorted(package.rglob("*"), key=lambda path: path.as_posix().casefold()):
        if not source.is_file() or "__pycache__" in source.parts:
            continue
        target = destination / source.relative_to(package)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    script = """
import ctypes
import sys
from pathlib import Path

ctypes.windll.kernel32.SetErrorMode(3)
dependencies = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(dependencies))
import py_mini_racer
from py_mini_racer import MiniRacer

assert Path(py_mini_racer.__file__).resolve().is_relative_to(dependencies)
context = MiniRacer()
try:
    assert context.eval("1 + 1") == 2
    context.eval("function probe(value) { return {label: value, close: 12.5}; }")
    assert context.call("probe", "中文指数") == {"label": "中文指数", "close": 12.5}
    assert context.eval("typeof Intl.DateTimeFormat") == "function"
    from akshare.stock.cons import hk_js_decode
    context.eval(hk_js_decode)
    assert context.eval("typeof d") == "function"
finally:
    context.close()
print("MINIRACER_UNICODE_PATH_OK")
"""
    completed = subprocess.run(
        [sys.executable, "-I", "-X", "utf8", "-c", script, str(dependencies)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=45,
        check=False,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert "MINIRACER_UNICODE_PATH_OK" in completed.stdout
