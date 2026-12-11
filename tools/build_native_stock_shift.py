"""Build and verify Windows x64 shift, rolling mean, and returns kernels."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import sysconfig
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.market.positions import POSITIONS_AND_RETURNS_SOURCE, windows_positions_and_returns_path
from core.runtime.output_lock import output_run_lock
from strategies.native_stock_rolling_mean import STOCK_ROLLING_MEAN_SOURCE, windows_stock_rolling_mean_path
from strategies.native_stock_shift import STOCK_SHIFT_SOURCE, windows_stock_shift_path

_DEV_SHELL = """
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$vs = $env:JSHS_STOCK_SHIFT_VS
Import-Module (Join-Path $vs 'Common7/Tools/Microsoft.VisualStudio.DevShell.dll')
Enter-VsDevShell -VsInstallPath $vs -SkipAutomaticLocation -DevCmdArguments '-arch=x64 -host_arch=x64' *> $null
@{ PATH = $env:PATH; INCLUDE = $env:INCLUDE; LIB = $env:LIB; LIBPATH = $env:LIBPATH } | ConvertTo-Json -Compress
"""

_VERIFY_SHIFT_DLL = """
import sys
from pathlib import Path
sys.path[:0] = [sys.argv[1], str(Path(sys.argv[1]) / 'src')]
import numpy as np
from strategies.native_stock_shift import load_windows_stock_shift

kernel = load_windows_stock_shift(Path(sys.argv[2]))
if kernel is None:
    raise RuntimeError("stock-shift DLL did not load with ABI 1")
values = np.array([2.5, -0.0, np.nan, 4.5, np.inf, -np.inf, 15.0], dtype=np.float64)
for dtype in (np.int32, np.int64):
    codes = np.array([0, 0, 0, 7, 7, 7, 13], dtype=dtype)
    for periods in (-1, 0, 1, 2, 7, (1 << 63) - 1):
        expected = np.full(len(values), np.nan, dtype=np.float64)
        for row in range(len(values)):
            if periods >= 0 and row >= periods and codes[row - periods] == codes[row]:
                expected[row] = values[row - periods]
        output = np.empty_like(values)
        kernel(values.ctypes.data, codes.ctypes.data, codes.itemsize, len(values), periods, output.ctypes.data)
        np.testing.assert_array_equal(output.view(np.uint64), expected.view(np.uint64))
"""

_VERIFY_ROLLING_DLL = """
import sys
from pathlib import Path
sys.path[:0] = [sys.argv[1], str(Path(sys.argv[1]) / 'src')]
import numpy as np
from strategies.native_stock_rolling_mean import load_windows_stock_rolling_mean

kernel = load_windows_stock_rolling_mean(Path(sys.argv[2]))
if kernel is None:
    raise RuntimeError("stock rolling mean DLL did not load with ABI 1")
values = np.array([2, 4, np.nan, 8, np.inf, -np.inf, -0.0, -0.0, 5, -5, 1], dtype=np.float64)
cases = (
    (1, 1, np.where(np.isfinite(values), values, np.nan)),
    (3, 1, [2, 3, 3, 6, 8, 8, -0.0, -0.0, 5 / 3, 0.0, 1]),
    (3, 2, [np.nan, 3, 3, 6, np.nan, np.nan, np.nan, -0.0, 5 / 3, 0.0, np.nan]),
    ((1 << 63) - 1, 12, np.full(len(values), np.nan)),
)
for dtype in (np.int32, np.int64):
    codes = np.array([1, 1, 1, 1, 1, 1, 2, 2, 2, 2, 1], dtype=dtype)
    for window, min_periods, expected in cases:
        output = np.empty_like(values)
        kernel(
            values.ctypes.data, codes.ctypes.data, codes.itemsize, len(values),
            window, min_periods, output.ctypes.data,
        )
        np.testing.assert_array_equal(output.view(np.uint64), np.asarray(expected, dtype=np.float64).view(np.uint64))
"""

_VERIFY_RETURNS_DLL = """
import sys
from itertools import product
from pathlib import Path
sys.path[:0] = [sys.argv[1], str(Path(sys.argv[1]) / 'src')]
import numpy as np
from core.market.positions import load_windows_positions_and_returns
from core.market.returns import compute_positions_and_returns

kernel = load_windows_positions_and_returns(Path(sys.argv[2]))
if kernel is None:
    raise RuntimeError("positions and returns DLL did not load with ABI 1")
open_prices = np.array([10, 12, 0, 18, 25, 30, 41, 0, 44], dtype=np.float64)
close_prices = np.array([11, 15, 14, 20, 0, 31, 38, 42, 45], dtype=np.float64)
entries = np.array([1, 1, 0, 0, 1, 0, 0, 1, 1], dtype=bool)
exits = np.array([1, 0, 0, 1, 0, 1, 1, 0, 1], dtype=bool)
inputs = (open_prices, close_prices, entries, exits)
with np.errstate(all="ignore"):
    for allow_intraday, buy_at_close, sell_at_open in product((False, True), repeat=3):
        expected = compute_positions_and_returns(
            *inputs,
            allow_intraday=allow_intraday,
            buy_timing="signal_close" if buy_at_close else "next_open",
            sell_timing="next_open" if sell_at_open else "signal_close",
            prefer_jit=False,
        )
        outputs = tuple(np.empty_like(array) for array in expected)
        kernel(
            *(array.ctypes.data for array in inputs), len(open_prices),
            allow_intraday, buy_at_close, sell_at_open,
            *(array.ctypes.data for array in outputs),
        )
        for actual, reference in zip(outputs, expected, strict=True):
            np.testing.assert_array_equal(actual.view(np.uint8), reference.view(np.uint8))
"""


def _compiler_environment() -> dict[str, str]:
    env = dict(os.environ)
    # Keep command-line semantics independent of a user's shell-level flags.
    for name in ("CL", "_CL_", "LINK", "_LINK_"):
        env.pop(name, None)
    existing = shutil.which("cl.exe", path=env.get("PATH"))
    if existing and Path(existing).parent.name.casefold() == "x64" and env.get("INCLUDE") and env.get("LIB"):
        return env

    program_files = Path(env.get("ProgramFiles(x86)", r"C:\Program Files (x86)"))
    vswhere = program_files / "Microsoft Visual Studio" / "Installer" / "vswhere.exe"
    if not vswhere.is_file():
        raise RuntimeError("Building the stock kernels requires Visual Studio C++ x64 tools or an x64 developer shell.")
    visual_studio = subprocess.run(
        [
            str(vswhere),
            "-latest",
            "-products",
            "*",
            "-requires",
            "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
            "-property",
            "installationPath",
            "-utf8",
        ],
        check=True,
        capture_output=True,
        encoding="utf-8",
    ).stdout.strip()
    if not visual_studio:
        raise RuntimeError("The Visual Studio C++ x64 tools were not found.")
    developer_shell = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", _DEV_SHELL],
        env={**env, "JSHS_STOCK_SHIFT_VS": visual_studio},
        check=True,
        capture_output=True,
        encoding="utf-8",
    )
    compiler_paths = json.loads(developer_shell.stdout.strip().splitlines()[-1])
    env.update({name: value for name, value in compiler_paths.items() if isinstance(value, str)})
    return env


def _verify_dll(path: Path, verification: str) -> None:
    subprocess.run([sys.executable, "-I", "-B", "-c", verification, str(ROOT), str(path)], cwd=ROOT, check=True)


def _build_windows_kernel(destination: Path, source_code: str, verification: str) -> Path:
    if sysconfig.get_platform() != "win-amd64":
        raise RuntimeError("The stock kernel DLL build targets Windows x64.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with output_run_lock(destination.parent, purpose="build_native_stock_kernel"):
        if destination.is_file():
            try:
                _verify_dll(destination, verification)
            except subprocess.CalledProcessError:
                pass
            else:
                return destination

        env = _compiler_environment()
        compiler = shutil.which("cl.exe", path=env.get("PATH"))
        if compiler is None:
            raise RuntimeError("The Visual Studio developer shell did not provide cl.exe.")
        with tempfile.TemporaryDirectory(dir=destination.parent, prefix="build-") as temporary:
            build_dir = Path(temporary).resolve()
            if not build_dir.is_relative_to(destination.parent):
                raise RuntimeError("Stock kernel build directory is outside the native cache.")
            source = build_dir / destination.with_suffix(".c").name
            dll = build_dir / destination.name
            source.write_text(source_code, encoding="ascii")
            subprocess.run(
                [
                    compiler,
                    "/nologo",
                    "/O2",
                    "/MT",
                    "/LD",
                    "/TC",
                    "/fp:precise",
                    source.name,
                    f"/Fe:{dll.name}",
                    "/link",
                    "/MACHINE:X64",
                    "/INCREMENTAL:NO",
                ],
                cwd=build_dir,
                env=env,
                check=True,
            )
            # A separate interpreter releases the loaded DLL before publication.
            _verify_dll(dll, verification)
            os.replace(dll, destination)
    return destination


def build_windows_stock_shift() -> Path:
    return _build_windows_kernel(windows_stock_shift_path(), STOCK_SHIFT_SOURCE, _VERIFY_SHIFT_DLL)


def build_windows_stock_rolling_mean() -> Path:
    return _build_windows_kernel(windows_stock_rolling_mean_path(), STOCK_ROLLING_MEAN_SOURCE, _VERIFY_ROLLING_DLL)


def build_windows_positions_and_returns() -> Path:
    return _build_windows_kernel(
        windows_positions_and_returns_path(), POSITIONS_AND_RETURNS_SOURCE, _VERIFY_RETURNS_DLL
    )


if __name__ == "__main__":
    print(f"[OK] Verified Windows stock-shift DLL: {build_windows_stock_shift()}")
    print(f"[OK] Verified Windows stock rolling-mean DLL: {build_windows_stock_rolling_mean()}")
    print(f"[OK] Verified Windows positions and returns DLL: {build_windows_positions_and_returns()}")
