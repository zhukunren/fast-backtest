from __future__ import annotations

"""Build the SoftwareX manuscript from the retained Version 6 template.

The builder deliberately uses the template as the source document.  A temporary
python-docx rendering is used for authoring, then only the editable OOXML parts
are merged back into a copy of the retained package.  This keeps the template's
numbering, section geometry, page fields, headers/footers, theme and custom XML
parts intact.
"""

import argparse
import copy
import hashlib
import json
import re
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any

from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt
from lxml import etree


ROOT = Path(__file__).resolve().parents[2]
TEMPLATE_PATH = ROOT / "output" / "paper_experiments" / "softwarex_official_template.docx"
TEMPLATE_SHA256 = "9FCF40EDE96A2F188EE4EF77134E0596D01E1B65FD9DB63F2874D29F2ECB916D"
DEFAULT_SOURCE = ROOT / "docs" / "paper_submission" / "softwarex_manuscript.md"
DEFAULT_OUTPUT = ROOT / "docs" / "paper_submission" / "jshs_softwarex_manuscript.docx"
HIGHLIGHTS_PATH = ROOT / "docs" / "paper_submission" / "highlights.txt"
AUDIT_OUTPUT = ROOT / "output" / "paper_experiments" / "softwarex_template_package_audit.json"

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NS = {"w": W_NS, "r": R_NS}

MAIN_HEADINGS = (
    "Motivation and significance",
    "Software description",
    "Illustrative examples",
    "Impact",
    "Conclusions",
)
TABLE_CAPTIONS = (
    "Table 1. Positioning of JSHS relative to representative research software.",
    "Table 2. System evaluation questions, evidence, and inference boundaries.",
    "Table 3. Attributable observations from the audited workflow trace.",
    "Table 4. Development first passage and sealed outcomes in the six-task campaign.",
    "Table 5. Supporting evaluator and operational evidence.",
)
TEMPLATE_INSTRUCTION_FRAGMENTS = (
    "Before you complete this template",
    "This ancillary data table is required",
    "Your main body of text",
    "Provide at least one illustrative example",
    "Reminder: Before you submit",
    "Thank you!",
    "delete the instructions in this document",
)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _plain_inline(text: str) -> str:
    text = re.sub(r"\*\*(.*?)\*\*", r"\1", text)
    text = re.sub(r"`(.*?)`", r"\1", text)
    text = re.sub(r"\*(.*?)\*", r"\1", text)
    return text


def _parse_table(lines: list[str], start: int) -> tuple[list[list[str]], int]:
    rows: list[list[str]] = []
    index = start
    while index < len(lines) and lines[index].strip().startswith("|"):
        cells = [item.strip() for item in lines[index].strip().strip("|").split("|")]
        if not all(re.fullmatch(r":?-{3,}:?", item) for item in cells):
            rows.append(cells)
        index += 1
    return rows, index


def _strip_heading_number(text: str) -> str:
    return re.sub(r"^\d+(?:\.\d+)*\.?\s+", "", text.strip())


def _parse_markdown(source: Path) -> dict[str, Any]:
    lines = source.read_text(encoding="utf-8").splitlines()
    if not lines or not lines[0].startswith("# "):
        raise ValueError("manuscript must start with a level-one title")
    title = lines[0][2:].strip()

    def field(label: str) -> str:
        match = next((x for x in lines if x.startswith(label)), "")
        return match[len(label) :].strip() if match else ""

    authors = field("**Authors:**")
    affiliations = field("**Affiliations:**")
    author_note = field("**Author note:**")
    corresponding = field("**Corresponding author:**")
    keyword_line = next((x for x in lines if x.startswith("**Keywords:**")), "")
    keywords = keyword_line[len("**Keywords:**") :].strip() if keyword_line else ""

    abstract_start = lines.index("## Abstract") + 1
    abstract_parts: list[str] = []
    cursor = abstract_start
    while cursor < len(lines) and not lines[cursor].startswith("**Keywords:**"):
        if lines[cursor].strip():
            abstract_parts.append(lines[cursor].strip())
        cursor += 1
    abstract = " ".join(abstract_parts)

    metadata_start = lines.index("## Code metadata") + 1
    while metadata_start < len(lines) and not lines[metadata_start].strip().startswith("|"):
        metadata_start += 1
    metadata_rows, metadata_end = _parse_table(lines, metadata_start)
    if len(metadata_rows) != 9 or metadata_rows[0][0] != "Nr":
        raise ValueError("expected the Markdown C1-C8 metadata table")
    metadata_values = {row[0]: _plain_inline(row[2]) for row in metadata_rows[1:]}
    if tuple(metadata_values) != tuple(f"C{i}" for i in range(1, 9)):
        raise ValueError("metadata rows must be C1-C8 in order")

    body_start = next(
        (i for i, line in enumerate(lines) if line.startswith("## 1. ")), None
    )
    if body_start is None:
        raise ValueError("five main manuscript sections were not found")

    blocks: list[dict[str, Any]] = []
    index = body_start
    while index < len(lines):
        stripped = lines[index].strip()
        if not stripped:
            index += 1
            continue
        if stripped.startswith("## "):
            blocks.append({"kind": "h1", "text": _strip_heading_number(stripped[3:])})
            index += 1
            continue
        if stripped.startswith("### "):
            blocks.append({"kind": "h2", "text": _strip_heading_number(stripped[4:])})
            index += 1
            continue
        if stripped.startswith("!["):
            match = re.fullmatch(r"!\[(.+)\]\((.+)\)", stripped)
            if not match:
                raise ValueError(f"invalid figure syntax: {stripped}")
            blocks.append({"kind": "figure", "caption": match.group(1), "path": match.group(2)})
            index += 1
            continue
        if stripped.startswith("|"):
            rows, index = _parse_table(lines, index)
            blocks.append({"kind": "table", "rows": rows})
            continue
        if stripped.startswith("```"):
            language = stripped[3:].strip()
            index += 1
            code: list[str] = []
            while index < len(lines) and not lines[index].strip().startswith("```"):
                code.append(lines[index])
                index += 1
            if index < len(lines):
                index += 1
            blocks.append({"kind": "code", "language": language, "lines": code})
            continue
        if stripped.startswith("- "):
            items: list[str] = []
            while index < len(lines) and lines[index].strip().startswith("- "):
                items.append(lines[index].strip()[2:])
                index += 1
            blocks.append({"kind": "bullets", "items": items})
            continue

        paragraph_lines = [stripped]
        index += 1
        while index < len(lines):
            candidate = lines[index].strip()
            if (
                not candidate
                or candidate.startswith(("#", "|", "- ", "```", "!["))
            ):
                break
            paragraph_lines.append(candidate)
            index += 1
        blocks.append({"kind": "paragraph", "text": " ".join(paragraph_lines)})

    h1 = [block["text"] for block in blocks if block["kind"] == "h1"]
    if not all(name in h1 for name in MAIN_HEADINGS):
        raise ValueError(f"missing mandatory main heading; found {h1}")
    body_tables = [block for block in blocks if block["kind"] == "table"]
    if len(body_tables) != len(TABLE_CAPTIONS):
        raise ValueError(f"expected {len(TABLE_CAPTIONS)} body tables, found {len(body_tables)}")
    figures = [block for block in blocks if block["kind"] == "figure"]
    if len(figures) > 6:
        raise ValueError("SoftwareX permits at most six figures")
    return {
        "title": title,
        "authors": authors,
        "affiliations": affiliations,
        "author_note": author_note,
        "corresponding": corresponding,
        "abstract": abstract,
        "keywords": keywords,
        "metadata_rows": metadata_rows,
        "metadata_values": metadata_values,
        "blocks": blocks,
        "source_dir": source.parent,
        "source_text": "\n".join(lines),
    }


def _word_count(article: dict[str, Any]) -> int:
    count = 0
    in_main = False
    for block in article["blocks"]:
        if block["kind"] == "h1" and block["text"] == MAIN_HEADINGS[0]:
            in_main = True
        if block["kind"] == "h1" and block["text"] == "Declarations":
            in_main = False
        if not in_main:
            continue
        if block["kind"] in {"paragraph", "h1", "h2", "bullets", "table", "figure"}:
            text = block.get("text", "")
            if block["kind"] == "bullets":
                text = " ".join(block["items"])
            elif block["kind"] == "table":
                text = " ".join(cell for row in block["rows"] for cell in row)
            elif block["kind"] == "figure":
                text = block["caption"]
            count += len(re.findall(r"[A-Za-z0-9]+(?:['-][A-Za-z0-9]+)?", _plain_inline(text)))
    return count


def validate_highlights(path: Path = HIGHLIGHTS_PATH) -> dict[str, Any]:
    lines = [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not 3 <= len(lines) <= 5:
        raise ValueError(f"Elsevier highlights require 3-5 items, found {len(lines)}")
    lengths = [len(line) for line in lines]
    too_long = [(line, length) for line, length in zip(lines, lengths) if length > 85]
    if too_long:
        raise ValueError(f"highlights exceed 85 characters: {too_long}")
    return {"count": len(lines), "character_counts": lengths}


def _set_run_font(run, *, name: str = "Arial", size: float = 11, bold: bool | None = None, italic: bool | None = None) -> None:
    run.font.name = name
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.rFonts
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.insert(0, rfonts)
    rfonts.set(qn("w:ascii"), name)
    rfonts.set(qn("w:hAnsi"), name)
    rfonts.set(qn("w:cs"), name)
    run.font.size = Pt(size)
    if bold is not None:
        run.bold = bold
    if italic is not None:
        run.italic = italic


INLINE_PATTERN = re.compile(r"(\*\*.*?\*\*|`.*?`|\*[^*]+?\*)")


def _add_inline(paragraph, text: str, *, size: float = 11) -> None:
    cursor = 0
    for match in INLINE_PATTERN.finditer(text):
        if match.start() > cursor:
            run = paragraph.add_run(text[cursor : match.start()])
            _set_run_font(run, size=size)
        token = match.group(0)
        if token.startswith("**"):
            run = paragraph.add_run(token[2:-2])
            _set_run_font(run, size=size, bold=True)
        elif token.startswith("`"):
            run = paragraph.add_run(token[1:-1])
            _set_run_font(run, name="Consolas", size=min(size, 9.5))
            shading = OxmlElement("w:shd")
            shading.set(qn("w:fill"), "F2F2F2")
            run._element.get_or_add_rPr().append(shading)
        else:
            run = paragraph.add_run(token[1:-1])
            _set_run_font(run, size=size, italic=True)
        cursor = match.end()
    if cursor < len(text):
        run = paragraph.add_run(text[cursor:])
        _set_run_font(run, size=size)


def _clear_paragraph(paragraph) -> None:
    p = paragraph._p
    for child in list(p):
        if child.tag != qn("w:pPr"):
            p.remove(child)


def _set_num(paragraph, *, level: int, num_id: int = 1) -> None:
    ppr = paragraph._p.get_or_add_pPr()
    old = ppr.find(qn("w:numPr"))
    if old is not None:
        ppr.remove(old)
    num_pr = OxmlElement("w:numPr")
    ilvl = OxmlElement("w:ilvl")
    ilvl.set(qn("w:val"), str(level))
    num = OxmlElement("w:numId")
    num.set(qn("w:val"), str(num_id))
    num_pr.extend([ilvl, num])
    ppr.append(num_pr)


def _format_paragraph(paragraph, *, align=WD_ALIGN_PARAGRAPH.LEFT, after: float = 4, keep: bool = False) -> None:
    paragraph.alignment = align
    paragraph.paragraph_format.space_before = Pt(0)
    paragraph.paragraph_format.space_after = Pt(after)
    paragraph.paragraph_format.line_spacing = 1.0
    paragraph.paragraph_format.keep_with_next = keep


def _add_body_paragraph(document, text: str, *, align=WD_ALIGN_PARAGRAPH.LEFT, after: float = 4) -> Any:
    paragraph = document.add_paragraph(style="Normal")
    _format_paragraph(paragraph, align=align, after=after)
    _add_inline(paragraph, text)
    if re.match(r"^\[\d+\]", text):
        paragraph.paragraph_format.left_indent = Inches(0.25)
        paragraph.paragraph_format.first_line_indent = Inches(-0.25)
    return paragraph


def _add_heading(document, text: str, *, numbered: bool, level: int = 0) -> Any:
    paragraph = document.add_paragraph(style="Heading 1")
    _format_paragraph(paragraph, after=2, keep=True)
    if numbered:
        _set_num(paragraph, level=level)
    _add_inline(paragraph, text, size=11)
    for run in paragraph.runs:
        _set_run_font(run, size=11, bold=True, italic=False)
    return paragraph


def _add_bullet(document, text: str) -> Any:
    paragraph = document.add_paragraph(style="List Paragraph")
    _format_paragraph(paragraph, after=2)
    _set_num(paragraph, level=0, num_id=9)
    _add_inline(paragraph, text)
    return paragraph


def _set_cell_margins(cell, *, top: int = 70, start: int = 100, bottom: int = 70, end: int = 100) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    margins = tc_pr.first_child_found_in("w:tcMar")
    if margins is None:
        margins = OxmlElement("w:tcMar")
        tc_pr.append(margins)
    for name, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        element = margins.find(qn(f"w:{name}"))
        if element is None:
            element = OxmlElement(f"w:{name}")
            margins.append(element)
        element.set(qn("w:w"), str(value))
        element.set(qn("w:type"), "dxa")


def _set_table_geometry(table, widths: tuple[int, ...]) -> None:
    total = sum(widths)
    table.autofit = False
    tbl_pr = table._tbl.tblPr
    tbl_w = tbl_pr.first_child_found_in("w:tblW")
    if tbl_w is None:
        tbl_w = OxmlElement("w:tblW")
        tbl_pr.insert(0, tbl_w)
    tbl_w.set(qn("w:w"), str(total))
    tbl_w.set(qn("w:type"), "dxa")
    tbl_ind = tbl_pr.first_child_found_in("w:tblInd")
    if tbl_ind is None:
        tbl_ind = OxmlElement("w:tblInd")
        tbl_pr.append(tbl_ind)
    tbl_ind.set(qn("w:w"), "0")
    tbl_ind.set(qn("w:type"), "dxa")
    layout = tbl_pr.first_child_found_in("w:tblLayout")
    if layout is None:
        layout = OxmlElement("w:tblLayout")
        tbl_pr.append(layout)
    layout.set(qn("w:type"), "fixed")
    borders = tbl_pr.first_child_found_in("w:tblBorders")
    if borders is None:
        borders = OxmlElement("w:tblBorders")
        tbl_pr.append(borders)
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        element = borders.find(qn(f"w:{edge}"))
        if element is None:
            element = OxmlElement(f"w:{edge}")
            borders.append(element)
        element.set(qn("w:val"), "single")
        element.set(qn("w:sz"), "4")
        element.set(qn("w:space"), "0")
        element.set(qn("w:color"), "000000")
    grid = table._tbl.tblGrid
    for child in list(grid):
        grid.remove(child)
    for width in widths:
        col = OxmlElement("w:gridCol")
        col.set(qn("w:w"), str(width))
        grid.append(col)
    for row in table.rows:
        tr_pr = row._tr.get_or_add_trPr()
        if tr_pr.find(qn("w:cantSplit")) is None:
            tr_pr.append(OxmlElement("w:cantSplit"))
        for cell, width in zip(row.cells, widths):
            cell.width = Inches(width / 1440)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            _set_cell_margins(cell)
            tc_w = cell._tc.get_or_add_tcPr().first_child_found_in("w:tcW")
            if tc_w is None:
                tc_w = OxmlElement("w:tcW")
                cell._tc.get_or_add_tcPr().append(tc_w)
            tc_w.set(qn("w:w"), str(width))
            tc_w.set(qn("w:type"), "dxa")
    header = table.rows[0]._tr.get_or_add_trPr()
    if header.find(qn("w:tblHeader")) is None:
        header_flag = OxmlElement("w:tblHeader")
        header_flag.set(qn("w:val"), "true")
        header.append(header_flag)


def _set_cell_text(cell, text: str, *, size: float = 8.5, bold: bool = False, align=WD_ALIGN_PARAGRAPH.LEFT) -> None:
    paragraph = cell.paragraphs[0]
    _clear_paragraph(paragraph)
    _format_paragraph(paragraph, align=align, after=0)
    _add_inline(paragraph, text, size=size)
    for run in paragraph.runs:
        _set_run_font(run, size=size, bold=bold, italic=False)


def _add_body_table(document, rows: list[list[str]], index: int) -> None:
    caption = _add_body_paragraph(document, TABLE_CAPTIONS[index], align=WD_ALIGN_PARAGRAPH.LEFT, after=2)
    caption.paragraph_format.keep_with_next = True
    for run in caption.runs:
        _set_run_font(run, size=9, bold=True, italic=True)
    table = document.add_table(rows=len(rows), cols=len(rows[0]))
    table.style = "Normal Table"
    widths_by_cols = {
        3: (2200, 3000, 4160),
        5: (1400, 1300, 1300, 1300, 4060),
        6: (850, 1350, 1050, 1150, 1100, 3860),
    }
    widths = widths_by_cols.get(len(rows[0]), tuple([9360 // len(rows[0])] * len(rows[0])))
    widths = tuple(widths[:-1]) + (9360 - sum(widths[:-1]),) if sum(widths) != 9360 else widths
    for ri, values in enumerate(rows):
        if len(values) != len(rows[0]):
            raise ValueError(f"inconsistent row width in table {index + 1}")
        for ci, value in enumerate(values):
            align = WD_ALIGN_PARAGRAPH.LEFT if ri == 0 or ci in {0, 1, len(values) - 1} else WD_ALIGN_PARAGRAPH.CENTER
            _set_cell_text(table.cell(ri, ci), value, size=8.2, bold=(ri == 0), align=align)
    _set_table_geometry(table, widths)
    _add_body_paragraph(document, "", after=2)


def _replace_metadata_table(table_xml, values: dict[str, str]) -> None:
    rows = table_xml.xpath("./w:tr")
    for row in rows[1:]:
        cells = row.xpath("./w:tc")
        if len(cells) < 3:
            raise ValueError("unexpected metadata table geometry")
        key = "".join(cells[0].xpath(".//w:t/text()")).strip()
        tc = cells[2]
        tc_pr = tc.find(qn("w:tcPr"))
        for child in list(tc):
            if child is not tc_pr:
                tc.remove(child)
        p = OxmlElement("w:p")
        ppr = OxmlElement("w:pPr")
        spacing = OxmlElement("w:spacing")
        spacing.set(qn("w:after"), "0")
        spacing.set(qn("w:line"), "240")
        spacing.set(qn("w:lineRule"), "auto")
        ppr.append(spacing)
        p.append(ppr)
        r = OxmlElement("w:r")
        rpr = OxmlElement("w:rPr")
        fonts = OxmlElement("w:rFonts")
        fonts.set(qn("w:ascii"), "Arial")
        fonts.set(qn("w:hAnsi"), "Arial")
        fonts.set(qn("w:cs"), "Arial")
        size = OxmlElement("w:sz")
        size.set(qn("w:val"), "22")
        rpr.extend([fonts, size])
        r.append(rpr)
        t = OxmlElement("w:t")
        t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        t.text = values[key]
        r.append(t)
        p.append(r)
        tc.append(p)
    header = rows[0].find(qn("w:trPr"))
    if header is None:
        header = OxmlElement("w:trPr")
        rows[0].insert(0, header)
    if header.find(qn("w:tblHeader")) is None:
        flag = OxmlElement("w:tblHeader")
        flag.set(qn("w:val"), "true")
        header.append(flag)


def _add_figure(document, source_path: Path, caption: str) -> None:
    paragraph = document.add_paragraph(style="Normal")
    _format_paragraph(paragraph, align=WD_ALIGN_PARAGRAPH.CENTER, after=1, keep=True)
    run = paragraph.add_run()
    width = 5.75 if "search_trace" in source_path.name else 6.25
    run.add_picture(str(source_path), width=Inches(width))
    drawings = paragraph._p.xpath(".//wp:docPr")
    if drawings:
        drawings[0].set("descr", _plain_inline(caption))
        drawings[0].set("title", _plain_inline(caption).split(".", 1)[0])
    cap = _add_body_paragraph(document, caption, align=WD_ALIGN_PARAGRAPH.CENTER, after=4)
    for item in cap.runs:
        _set_run_font(item, size=9, italic=True)


def _add_code_block(document, language: str, lines: list[str]) -> None:
    paragraph = document.add_paragraph(style="Normal")
    _format_paragraph(paragraph, after=4)
    paragraph.paragraph_format.left_indent = Inches(0.2)
    paragraph.paragraph_format.right_indent = Inches(0.2)
    shading = OxmlElement("w:shd")
    shading.set(qn("w:fill"), "F2F2F2")
    paragraph._p.get_or_add_pPr().append(shading)
    text = (f"[{language}]\n" if language else "") + "\n".join(lines)
    run = paragraph.add_run(text)
    _set_run_font(run, name="Consolas", size=8.5)


def _clear_body(document: Document):
    body = document._body._element
    for child in list(body):
        if child.tag != qn("w:sectPr"):
            body.remove(child)
    return body


def _build_temporary_document(article: dict[str, Any], template: Path, work_path: Path) -> None:
    document = Document(template)
    original_metadata = copy.deepcopy(document.tables[0]._tbl)
    _clear_body(document)

    _add_heading(document, article["title"], numbered=False)
    author_text = _plain_inline(article["authors"] or "JSHS contributors")
    if article["affiliations"]:
        author_text += f"; {_plain_inline(article['affiliations'])}"
    _add_body_paragraph(document, author_text, align=WD_ALIGN_PARAGRAPH.CENTER, after=1)
    if article["author_note"]:
        author_note = _add_body_paragraph(
            document,
            _plain_inline(article["author_note"]),
            align=WD_ALIGN_PARAGRAPH.CENTER,
            after=1,
        )
        for run in author_note.runs:
            _set_run_font(run, size=9, italic=True)
    if article["corresponding"]:
        _add_body_paragraph(document, _plain_inline(article["corresponding"]), align=WD_ALIGN_PARAGRAPH.CENTER, after=5)

    _add_heading(document, "Abstract", numbered=False)
    _add_body_paragraph(document, article["abstract"], after=4)
    _add_heading(document, "Keywords", numbered=False)
    _add_body_paragraph(document, _plain_inline(article["keywords"]), after=5)
    _add_heading(document, "Metadata", numbered=False)
    table_xml = copy.deepcopy(original_metadata)
    _replace_metadata_table(table_xml, article["metadata_values"])
    body = document._body._element
    sect_pr = body.find(qn("w:sectPr"))
    body.insert(body.index(sect_pr), table_xml)
    _add_body_paragraph(document, "", after=4)

    body_table_index = 0
    current_h1 = ""
    for block in article["blocks"]:
        kind = block["kind"]
        if kind == "h1":
            current_h1 = block["text"]
            numbered = block["text"] in MAIN_HEADINGS
            _add_heading(document, block["text"], numbered=numbered, level=0)
        elif kind == "h2":
            _add_heading(
                document,
                block["text"],
                numbered=current_h1 in MAIN_HEADINGS,
                level=1,
            )
        elif kind == "paragraph":
            _add_body_paragraph(document, block["text"])
        elif kind == "bullets":
            for item in block["items"]:
                _add_bullet(document, item)
        elif kind == "table":
            _add_body_table(document, block["rows"], body_table_index)
            body_table_index += 1
        elif kind == "figure":
            image_path = (article["source_dir"] / block["path"]).resolve()
            if not image_path.exists():
                raise FileNotFoundError(image_path)
            _add_figure(document, image_path, block["caption"])
        elif kind == "code":
            _add_code_block(document, block["language"], block["lines"])

    document.core_properties.title = article["title"]
    document.core_properties.subject = "SoftwareX software article"
    author_value = _plain_inline(article["authors"]) or "JSHS contributors"
    if author_value.startswith("["):
        author_value = "JSHS contributors"
    document.core_properties.author = author_value
    document.core_properties.last_modified_by = author_value
    document.core_properties.keywords = _plain_inline(article["keywords"])
    fixed_time = datetime(2026, 8, 13, 0, 0, 0)
    document.core_properties.created = fixed_time
    document.core_properties.modified = fixed_time
    document.save(work_path)


def _replace_sectpr(generated_document: bytes, reference_document: bytes) -> bytes:
    generated = etree.fromstring(generated_document)
    reference = etree.fromstring(reference_document)
    generated_body = generated.xpath("./w:body", namespaces=NS)[0]
    generated_sect = generated_body.xpath("./w:sectPr", namespaces=NS)[0]
    reference_sect = reference.xpath("./w:body/w:sectPr", namespaces=NS)[0]
    generated_body.replace(generated_sect, copy.deepcopy(reference_sect))
    return etree.tostring(generated, xml_declaration=True, encoding="UTF-8", standalone=True)


def _merge_package(template: Path, temporary: Path, output: Path) -> dict[str, Any]:
    editable = {
        "word/document.xml",
        "word/_rels/document.xml.rels",
        "[Content_Types].xml",
        "docProps/core.xml",
    }
    with zipfile.ZipFile(template) as reference, zipfile.ZipFile(temporary) as generated:
        reference_bytes = {name: reference.read(name) for name in reference.namelist()}
        generated_bytes = {name: generated.read(name) for name in generated.namelist()}
        replacements = {
            "word/document.xml": _replace_sectpr(
                generated_bytes["word/document.xml"], reference_bytes["word/document.xml"]
            ),
            "word/_rels/document.xml.rels": generated_bytes["word/_rels/document.xml.rels"],
            "[Content_Types].xml": generated_bytes["[Content_Types].xml"],
            "docProps/core.xml": generated_bytes["docProps/core.xml"],
        }
        for name in generated_bytes:
            if name.startswith("word/media/"):
                replacements[name] = generated_bytes[name]
        names = sorted(set(reference_bytes) | set(replacements))
        output.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as target:
            for name in names:
                payload = replacements[name] if name in replacements else reference_bytes[name]
                info = zipfile.ZipInfo(name, date_time=(2026, 8, 13, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                info.create_system = 0
                info.external_attr = 0
                target.writestr(info, payload)

    preserve_only = sorted(set(reference_bytes) - set(replacements))
    with zipfile.ZipFile(output) as final_package:
        changed_preserve = [
            name
            for name in preserve_only
            if reference_bytes[name] != final_package.read(name)
        ]
    if changed_preserve:
        raise ValueError(f"preserve-only package parts changed: {changed_preserve}")
    with zipfile.ZipFile(template) as reference, zipfile.ZipFile(output) as final_package:
        reference_root = etree.fromstring(reference.read("word/document.xml"))
        final_root = etree.fromstring(final_package.read("word/document.xml"))
        reference_sect = reference_root.xpath("./w:body/w:sectPr", namespaces=NS)[0]
        final_sect = final_root.xpath("./w:body/w:sectPr", namespaces=NS)[0]
        sectpr_matches = etree.tostring(reference_sect, method="c14n") == etree.tostring(final_sect, method="c14n")
        rel_ns = {"pr": "http://schemas.openxmlformats.org/package/2006/relationships"}
        ref_rels = etree.fromstring(reference.read("word/_rels/document.xml.rels"))
        final_rels = etree.fromstring(final_package.read("word/_rels/document.xml.rels"))
        def relation_set(root):
            return {
                (node.get("Id"), node.get("Type"), node.get("Target"), node.get("TargetMode"))
                for node in root.xpath("./pr:Relationship", namespaces=rel_ns)
                if not str(node.get("Type", "")).endswith("/image")
            }
        nonimage_relationships_preserved = relation_set(ref_rels).issubset(relation_set(final_rels))
    if not sectpr_matches:
        raise ValueError("final section properties differ from the official template")
    if not nonimage_relationships_preserved:
        raise ValueError("a non-image template document relationship changed or disappeared")
    return {
        "reference_sha256": _sha256(template),
        "output_sha256": _sha256(output),
        "preserve_only_parts": preserve_only,
        "editable_parts": sorted(replacements),
        "added_parts": sorted(set(replacements) - set(reference_bytes)),
        "changed_preserve_only_parts": changed_preserve,
        "sectpr_matches_template": sectpr_matches,
        "nonimage_relationships_preserved": nonimage_relationships_preserved,
    }


def _validate_final(output: Path, article: dict[str, Any]) -> dict[str, Any]:
    document = Document(output)
    if len(document.sections) != 1:
        raise ValueError("final document must contain one section")
    section = document.sections[0]
    geometry = tuple(int(x) for x in (section.page_width, section.page_height, section.top_margin, section.right_margin, section.bottom_margin, section.left_margin))
    expected = (7772400, 10058400, 914400, 914400, 914400, 914400)
    if geometry != expected:
        raise ValueError(f"template page geometry changed: {geometry}")
    visible = "\n".join(
        [p.text for p in document.paragraphs]
        + [cell.text for table in document.tables for row in table.rows for cell in row.cells]
    )
    for fragment in TEMPLATE_INSTRUCTION_FRAGMENTS:
        if fragment in visible:
            raise ValueError(f"template instruction survived: {fragment}")
    paragraphs = [p.text.strip() for p in document.paragraphs]
    positions = []
    for heading in MAIN_HEADINGS:
        if paragraphs.count(heading) != 1:
            raise ValueError(f"expected one final heading {heading!r}, found {paragraphs.count(heading)}")
        positions.append(paragraphs.index(heading))
    if positions != sorted(positions):
        raise ValueError("main headings are out of order")
    if len(document.tables) != 6:
        raise ValueError(f"expected metadata table plus five body tables, got {len(document.tables)}")
    metadata = document.tables[0]
    expected_left = ["Nr"] + [f"C{i}" for i in range(1, 9)]
    left = [row.cells[0].text.strip() for row in metadata.rows]
    if left != expected_left:
        raise ValueError(f"metadata left column changed: {left}")
    template_document = Document(TEMPLATE_PATH)
    expected_descriptions = [row.cells[1].text.strip() for row in template_document.tables[0].rows]
    descriptions = [row.cells[1].text.strip() for row in metadata.rows]
    if descriptions != expected_descriptions:
        raise ValueError("metadata description column differs from the official template")
    caption_texts = [text for text in paragraphs if re.fullmatch(r"Table \d+\..+", text)]
    if caption_texts != list(TABLE_CAPTIONS):
        raise ValueError(f"body table captions are not Table 1-5 in order: {caption_texts}")
    figure_properties = document._element.xpath(".//w:drawing//wp:docPr")
    if len(figure_properties) != len([b for b in article["blocks"] if b["kind"] == "figure"]):
        raise ValueError("figure count mismatch")
    missing_alt = [node.get("id") for node in figure_properties if not node.get("descr")]
    if missing_alt:
        raise ValueError("one or more figures are missing alternative text")
    if _word_count(article) > 4000:
        raise ValueError(f"main-body word count exceeds 4000: {_word_count(article)}")
    abstract_words = len(re.findall(r"[A-Za-z0-9]+", _plain_inline(article["abstract"])))
    keyword_count = len([x for x in re.split(r";|,", article["keywords"]) if x.strip()])
    if abstract_words > 130:
        raise ValueError(f"abstract is too long: {abstract_words} words")
    if keyword_count > 6:
        raise ValueError(f"too many keywords: {keyword_count}")
    highlight_audit = validate_highlights()
    return {
        "section_count": len(document.sections),
        "geometry_dxa": geometry,
        "main_body_words": _word_count(article),
        "abstract_words": abstract_words,
        "keyword_count": keyword_count,
        "table_count": len(document.tables),
        "figure_count": len(figure_properties),
        "author_placeholders_present": any(token in article["source_text"] for token in ("[AUTHOR", "[NAME", "[AFFILIATION", "[EMAIL")),
        "highlights": highlight_audit,
    }


def build_docx(
    source_path: Path,
    output_path: Path,
    *,
    template_path: Path = TEMPLATE_PATH,
    audit_output_path: Path | None = AUDIT_OUTPUT,
) -> dict[str, Any]:
    if _sha256(template_path) != TEMPLATE_SHA256:
        raise ValueError("official SoftwareX template hash mismatch; refresh the template contract")
    article = _parse_markdown(source_path)
    if "[[" in article["source_text"]:
        raise ValueError("manuscript still contains unresolved machine placeholders")
    work_path = output_path.with_name(output_path.stem + ".template-work.docx")
    try:
        _build_temporary_document(article, template_path, work_path)
        package_audit = _merge_package(template_path, work_path, output_path)
    finally:
        if work_path.exists():
            work_path.unlink()
    content_audit = _validate_final(output_path, article)
    audit = {"template": str(template_path), "source": str(source_path), "output": str(output_path), "package": package_audit, "content": content_audit}
    if audit_output_path is not None:
        audit_output_path.parent.mkdir(parents=True, exist_ok=True)
        audit_output_path.write_text(json.dumps(audit, indent=2, ensure_ascii=True), encoding="utf-8")
    return audit


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--template", type=Path, default=TEMPLATE_PATH)
    args = parser.parse_args()
    audit = build_docx(args.source.resolve(), args.output.resolve(), template_path=args.template.resolve())
    print(json.dumps(audit, indent=2, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
