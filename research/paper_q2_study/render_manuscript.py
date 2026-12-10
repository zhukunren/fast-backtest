"""Build the new manuscript and page renders without changing research evidence."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.paper_q2_study.common import sha256_file


def main() -> int:
    source = ROOT / "research/papers/paper_submission/current_q2"
    build = ROOT / "output/pdf/current_q2_build"
    render_root = ROOT / "output/pdf/current_q2_render"
    build.mkdir(parents=True, exist_ok=True)
    render_root.mkdir(parents=True, exist_ok=True)
    names = {name: shutil.which(name) for name in ("pdflatex", "bibtex", "pdftoppm", "pdftotext", "pdfinfo")}
    if any(path is None for path in names.values()):
        raise RuntimeError(f"missing document tool: {names}")
    env = os.environ.copy()
    env["BIBINPUTS"] = str(source) + os.pathsep
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0

    def run(command, label):
        with (build / f"{label}.log").open("w", encoding="utf-8") as log:
            completed = subprocess.run(
                command, cwd=source, env=env, stdout=log, stderr=subprocess.STDOUT, creationflags=flags, check=False
            )
        if completed.returncode:
            print((build / f"{label}.log").read_text(encoding="utf-8", errors="replace")[-7000:])
            raise RuntimeError(f"document command failed: {label}")

    latex = [
        names["pdflatex"],
        "-interaction=nonstopmode",
        "-halt-on-error",
        "-file-line-error",
        f"-output-directory={build}",
        "manuscript.tex",
    ]
    run(latex, "latex_1")
    run([names["bibtex"], str(build / "manuscript")], "bibliography")
    run(latex, "latex_2")
    run(latex, "latex_3")
    latex_log = (build / "manuscript.log").read_text(encoding="utf-8", errors="replace")
    problems = [
        line
        for line in latex_log.splitlines()
        if "Overfull" in line or re.search(r"(?:Citation|Reference).*undefined", line) or "There were undefined" in line
    ]
    final = ROOT / "output/pdf/current_q2_manuscript.pdf"
    shutil.copyfile(build / "manuscript.pdf", final)
    renders = render_root / sha256_file(final)[:12]
    renders.mkdir(parents=True, exist_ok=True)
    run([names["pdftoppm"], "-png", "-r", "105", str(final), str(renders / "page")], "page_render")
    run([names["pdftotext"], "-layout", str(final), str(build / "manuscript.txt")], "text_extract")
    info = subprocess.check_output(
        [names["pdfinfo"], str(final)], text=True, encoding="utf-8", errors="replace", creationflags=flags
    )
    pages = int(re.search(r"Pages:\s+(\d+)", info).group(1))
    text = (build / "manuscript.txt").read_text(encoding="utf-8", errors="replace")
    if "??" in text or re.search(r"\b(?:TODO|TBD|EVIDENCE REQUIRED)\b", text):
        problems.append("unresolved text marker")
    report = {
        "pdf": str(final),
        "pdf_sha256": sha256_file(final),
        "pages": pages,
        "word_count_approximate": len(text.split()),
        "layout_log_findings": problems,
        "rendered_pages": len(sorted(renders.glob("page-*.png"), key=lambda path: path.name.casefold())),
        "render_directory": str(renders),
        "visual_review": "pending",
        "source_sha256": {
            path.name: sha256_file(path) for path in sorted(source.glob("*.tex"), key=lambda item: item.name.casefold())
        },
    }
    (build / "render_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                key: report[key]
                for key in ("pdf", "pages", "word_count_approximate", "layout_log_findings", "visual_review")
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return int(bool(problems))


if __name__ == "__main__":
    raise SystemExit(main())
