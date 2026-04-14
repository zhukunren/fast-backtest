"""用途:
- 把 `docs/graphs/*.dot` 渲染成 PNG，并可同步更新 `docs/graphs/README.txt` 中的生成信息。
- 适合在依赖图或调用图变更后重新产出文档图像。

用法:
- 使用自动发现的 `dot`：`python tools/render_graphs.py`
- 指定 Graphviz 并跳过 README：`python tools/render_graphs.py --dot C:/Graphviz/bin/dot.exe --skip-readme`
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
from datetime import datetime
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent.parent
GRAPHS_DIR = REPO_ROOT / "docs" / "graphs"
README_PATH = GRAPHS_DIR / "README.txt"
GRAPH_FILES = (
    ("module_deps.dot", "module_deps.png"),
    ("call_graph.dot", "call_graph.png"),
)
LOCAL_DOT_CANDIDATES = (
    REPO_ROOT / ".local_tools" / "graphviz-14.1.4" / "Graphviz-14.1.4-win64" / "bin" / "dot.exe",
    REPO_ROOT / ".local_tools" / "graphviz-13.1.0" / "Graphviz-13.1.0-win64" / "bin" / "dot.exe",
)


def _resolve_dot(explicit_dot: str | None) -> Path:
    candidates: list[Path] = []
    if explicit_dot:
        candidates.append(Path(explicit_dot))
    for candidate in LOCAL_DOT_CANDIDATES:
        candidates.append(candidate)

    which_dot = shutil.which("dot")
    if which_dot:
        candidates.append(Path(which_dot))

    for candidate in candidates:
        resolved = candidate.expanduser()
        if not resolved.is_absolute():
            resolved = (REPO_ROOT / resolved).resolve()
        if resolved.exists():
            return resolved

    searched = "\n".join(f"- {candidate}" for candidate in candidates) or "- PATH: dot"
    raise FileNotFoundError(
        "Graphviz dot executable not found. Checked:\n"
        f"{searched}\n"
        "Install Graphviz under .local_tools/ or pass --dot."
    )


def _render_graph(dot_exe: Path, dot_name: str, png_name: str) -> None:
    dot_path = GRAPHS_DIR / dot_name
    png_path = GRAPHS_DIR / png_name
    subprocess.run(
        [str(dot_exe), "-Tpng", str(dot_path), "-o", str(png_path)],
        check=True,
        cwd=REPO_ROOT,
    )


def _update_readme(dot_exe: Path) -> None:
    lines = README_PATH.read_text(encoding="utf-8").splitlines()
    updated_lines: list[str] = []
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    resolved_dot = dot_exe.resolve()
    try:
        dot_display = resolved_dot.relative_to(REPO_ROOT.resolve()).as_posix()
    except ValueError:
        dot_display = str(resolved_dot)

    skip_prefixes = (
        "Updated:",
        "- PNG files were rendered locally with Graphviz",
        "- Local tool path:",
    )

    inserted = False
    for line in lines:
        if line.startswith("Updated:"):
            updated_lines.append(f"Updated: {timestamp}")
            continue
        if line.startswith(skip_prefixes):
            continue
        updated_lines.append(line)
        if line.strip() == "- Use docs/architecture/CURRENT_ARCHITECTURE.md for authoritative current structure.":
            updated_lines.append("- PNG files were rendered locally with Graphviz `dot.exe`.")
            updated_lines.append(f"- Local tool path: `{dot_display}`")
            inserted = True

    if not inserted:
        updated_lines.append(f"Updated: {timestamp}")
        updated_lines.append("- PNG files were rendered locally with Graphviz `dot.exe`.")
        updated_lines.append(f"- Local tool path: `{dot_display}`")

    README_PATH.write_text("\n".join(updated_lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="把 docs/graphs 下的 DOT 文件渲染成 PNG，并可同步刷新 README 说明。",
        formatter_class=argparse.RawTextHelpFormatter,
        epilog=(
            "示例:\n"
            "  python tools/render_graphs.py\n"
            "  python tools/render_graphs.py --dot C:/Graphviz/bin/dot.exe --skip-readme"
        ),
    )
    parser.add_argument("--dot", help="可选：Graphviz `dot` 可执行文件路径。")
    parser.add_argument(
        "--skip-readme",
        action="store_true",
        help="仅渲染 PNG，不更新 `docs/graphs/README.txt`。",
    )
    args = parser.parse_args()

    dot_exe = _resolve_dot(args.dot)

    for dot_name, png_name in GRAPH_FILES:
        _render_graph(dot_exe, dot_name, png_name)
        print(f"Rendered {png_name} from {dot_name}")

    if not args.skip_readme:
        _update_readme(dot_exe)
        print(f"Updated {README_PATH.relative_to(REPO_ROOT)}")

    print(f"Graphviz dot: {dot_exe}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
