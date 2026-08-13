from __future__ import annotations

import argparse
import re
from datetime import datetime, timezone
from pathlib import Path

from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


CONTENT_WIDTH_DXA = 9360
TABLE_INDENT_DXA = 120
BODY_COLOR = RGBColor(0x1F, 0x29, 0x37)
HEADING_COLOR = RGBColor(0x2E, 0x74, 0xB5)
HEADING_DARK_COLOR = RGBColor(0x1F, 0x4D, 0x78)
MUTED_COLOR = RGBColor(0x64, 0x74, 0x8B)

TABLE_WIDTHS = (
    (720, 2500, 6140),
    (820, 760, 1040, 1250, 1280, 1500, 2710),
    (1100, 850, 1250, 1300, 1700, 1200, 1960),
    (1600, 500, 500, 500, 500, 2880, 2880),
    (1800, 900, 2400, 1300, 1300, 1660),
)

TABLE_CAPTIONS = (
    "Table 1. Code metadata for the evaluated JSHS artifact.",
    "Table 2. Complete Codex search trajectory and first-passage outcome.",
    "Table 3. Real-workflow scaling under four historical windows.",
    "Table 4. Contract-benchmark confusion counts and Wilson intervals.",
    "Table 5. Paired panel-native/reference performance ratios.",
)


def _set_run_font(
    run,
    *,
    name: str = "Calibri",
    size: float | None = None,
    color: RGBColor | None = None,
    bold: bool | None = None,
    italic: bool | None = None,
) -> None:
    run.font.name = name
    run._element.get_or_add_rPr().rFonts.set(qn("w:ascii"), name)
    run._element.get_or_add_rPr().rFonts.set(qn("w:hAnsi"), name)
    if size is not None:
        run.font.size = Pt(size)
    if color is not None:
        run.font.color.rgb = color
    if bold is not None:
        run.bold = bold
    if italic is not None:
        run.italic = italic


def _configure_styles(document: Document) -> None:
    normal = document.styles["Normal"]
    normal.font.name = "Calibri"
    normal._element.rPr.rFonts.set(qn("w:ascii"), "Calibri")
    normal._element.rPr.rFonts.set(qn("w:hAnsi"), "Calibri")
    normal.font.size = Pt(11)
    normal.font.color.rgb = BODY_COLOR
    normal.paragraph_format.space_before = Pt(0)
    normal.paragraph_format.space_after = Pt(8)
    normal.paragraph_format.line_spacing = 1.333

    heading_tokens = {
        "Heading 1": (16, HEADING_COLOR, 18, 10),
        "Heading 2": (13, HEADING_COLOR, 12, 6),
        "Heading 3": (12, HEADING_DARK_COLOR, 8, 4),
    }
    for style_name, (size, color, before, after) in heading_tokens.items():
        style = document.styles[style_name]
        style.font.name = "Calibri"
        style._element.rPr.rFonts.set(qn("w:ascii"), "Calibri")
        style._element.rPr.rFonts.set(qn("w:hAnsi"), "Calibri")
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = color
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
        style.paragraph_format.keep_with_next = True

    caption = document.styles["Caption"]
    caption.font.name = "Calibri"
    caption._element.rPr.rFonts.set(qn("w:ascii"), "Calibri")
    caption._element.rPr.rFonts.set(qn("w:hAnsi"), "Calibri")
    caption.font.size = Pt(9)
    caption.font.italic = True
    caption.font.color.rgb = MUTED_COLOR
    caption.paragraph_format.space_before = Pt(4)
    caption.paragraph_format.space_after = Pt(8)
    caption.paragraph_format.line_spacing = 1.0

    for style_name in ("List Bullet", "List Number"):
        style = document.styles[style_name]
        style.font.name = "Calibri"
        style.font.size = Pt(11)
        style.paragraph_format.left_indent = Inches(0.375)
        style.paragraph_format.first_line_indent = Inches(-0.194)
        style.paragraph_format.space_after = Pt(4)
        style.paragraph_format.line_spacing = 1.208


def _configure_section(document: Document, *, protocol_sha256: str) -> None:
    section = document.sections[0]
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    section.top_margin = Inches(1)
    section.right_margin = Inches(1)
    section.bottom_margin = Inches(1)
    section.left_margin = Inches(1)
    section.header_distance = Inches(0.492)
    section.footer_distance = Inches(0.492)

    header = section.header
    header.is_linked_to_previous = False
    paragraph = header.paragraphs[0]
    paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
    paragraph.paragraph_format.space_after = Pt(0)
    run = paragraph.add_run("JSHS SoftwareX manuscript")
    _set_run_font(run, size=8.5, color=MUTED_COLOR, bold=True)
    protocol_label = (
        f"{protocol_sha256[:16]}...{protocol_sha256[-4:]}"
        if len(protocol_sha256) == 64
        else "pending"
    )
    run = paragraph.add_run(f"  |  protocol {protocol_label}")
    _set_run_font(run, size=8.5, color=MUTED_COLOR)

    footer = section.footer
    footer.is_linked_to_previous = False
    paragraph = footer.paragraphs[0]
    paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    paragraph.paragraph_format.space_after = Pt(0)
    label = paragraph.add_run("Page ")
    _set_run_font(label, size=8.5, color=MUTED_COLOR)
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), "PAGE")
    paragraph._p.append(field)


def _add_title_block(document: Document, title: str) -> None:
    kicker = document.add_paragraph()
    kicker.alignment = WD_ALIGN_PARAGRAPH.CENTER
    kicker.paragraph_format.space_before = Pt(6)
    kicker.paragraph_format.space_after = Pt(8)
    run = kicker.add_run("SOFTWAREX SOFTWARE ARTICLE | SUBMISSION MANUSCRIPT")
    _set_run_font(run, size=9, color=MUTED_COLOR, bold=True)

    paragraph = document.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.paragraph_format.space_before = Pt(0)
    paragraph.paragraph_format.space_after = Pt(12)
    paragraph.paragraph_format.keep_with_next = True
    run = paragraph.add_run(title)
    _set_run_font(run, size=22, color=RGBColor(0x0B, 0x25, 0x45), bold=True)


INLINE_PATTERN = re.compile(r"(\*\*.*?\*\*|`.*?`|\*[^*]+?\*)")


def _add_inline(paragraph, text: str) -> None:
    cursor = 0
    for match in INLINE_PATTERN.finditer(text):
        if match.start() > cursor:
            paragraph.add_run(text[cursor : match.start()])
        token = match.group(0)
        if token.startswith("**"):
            run = paragraph.add_run(token[2:-2])
            run.bold = True
        elif token.startswith("`"):
            run = paragraph.add_run(token[1:-1])
            _set_run_font(
                run,
                name="Consolas",
                size=9.5,
                color=RGBColor(0x33, 0x41, 0x55),
            )
            shading = OxmlElement("w:shd")
            shading.set(qn("w:fill"), "F1F5F9")
            run._element.get_or_add_rPr().append(shading)
        else:
            run = paragraph.add_run(token[1:-1])
            run.italic = True
        cursor = match.end()
    if cursor < len(text):
        paragraph.add_run(text[cursor:])
    for run in paragraph.runs:
        if run.font.name != "Consolas":
            _set_run_font(run, size=11, color=BODY_COLOR)


def _set_cell_margins(cell, *, top: int, start: int, bottom: int, end: int) -> None:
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
    if sum(widths) != CONTENT_WIDTH_DXA:
        raise ValueError(f"table widths do not sum to {CONTENT_WIDTH_DXA}: {widths}")
    table.autofit = False
    table_pr = table._tbl.tblPr

    table_width = table_pr.first_child_found_in("w:tblW")
    table_width.set(qn("w:w"), str(CONTENT_WIDTH_DXA))
    table_width.set(qn("w:type"), "dxa")

    table_indent = table_pr.first_child_found_in("w:tblInd")
    if table_indent is None:
        table_indent = OxmlElement("w:tblInd")
        table_pr.append(table_indent)
    table_indent.set(qn("w:w"), str(TABLE_INDENT_DXA))
    table_indent.set(qn("w:type"), "dxa")

    layout = table_pr.first_child_found_in("w:tblLayout")
    if layout is None:
        layout = OxmlElement("w:tblLayout")
        table_pr.append(layout)
    layout.set(qn("w:type"), "fixed")

    grid = table._tbl.tblGrid
    for child in list(grid):
        grid.remove(child)
    for width in widths:
        grid_column = OxmlElement("w:gridCol")
        grid_column.set(qn("w:w"), str(width))
        grid.append(grid_column)

    for row in table.rows:
        row_properties = row._tr.get_or_add_trPr()
        no_split = OxmlElement("w:cantSplit")
        row_properties.append(no_split)
        for cell, width in zip(row.cells, widths):
            cell.width = Inches(width / 1440)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            _set_cell_margins(cell, top=80, start=120, bottom=80, end=120)
            tc_width = cell._tc.get_or_add_tcPr().first_child_found_in("w:tcW")
            tc_width.set(qn("w:w"), str(width))
            tc_width.set(qn("w:type"), "dxa")

    header_properties = table.rows[0]._tr.get_or_add_trPr()
    repeat = OxmlElement("w:tblHeader")
    repeat.set(qn("w:val"), "true")
    header_properties.append(repeat)


def _shade_cell(cell, fill: str) -> None:
    properties = cell._tc.get_or_add_tcPr()
    shading = properties.first_child_found_in("w:shd")
    if shading is None:
        shading = OxmlElement("w:shd")
        properties.append(shading)
    shading.set(qn("w:fill"), fill)


def _add_table(document: Document, rows: list[list[str]], index: int) -> None:
    caption = document.add_paragraph(TABLE_CAPTIONS[index], style="Caption")
    caption.alignment = WD_ALIGN_PARAGRAPH.LEFT
    caption.paragraph_format.keep_with_next = True

    table = document.add_table(rows=len(rows), cols=len(rows[0]))
    table.style = "Table Grid"
    widths = TABLE_WIDTHS[index]
    if len(widths) != len(rows[0]):
        raise ValueError(f"unexpected table shape for table {index + 1}")
    for row_index, values in enumerate(rows):
        for column_index, value in enumerate(values):
            cell = table.cell(row_index, column_index)
            paragraph = cell.paragraphs[0]
            paragraph.alignment = (
                WD_ALIGN_PARAGRAPH.LEFT
                if column_index in {0, 1, 2} and index not in {1, 2}
                else WD_ALIGN_PARAGRAPH.CENTER
            )
            paragraph.paragraph_format.space_before = Pt(0)
            paragraph.paragraph_format.space_after = Pt(2)
            paragraph.paragraph_format.line_spacing = 1.0
            _add_inline(paragraph, value)
            for run in paragraph.runs:
                _set_run_font(
                    run,
                    size=7.8 if index in {1, 2, 3, 4} else 8.8,
                    color=BODY_COLOR,
                    bold=True if row_index == 0 else run.bold,
                )
            if row_index == 0:
                _shade_cell(cell, "F4F6F9")
    _set_table_geometry(table, widths)
    spacer = document.add_paragraph()
    spacer.paragraph_format.space_after = Pt(2)


def _add_code_block(document: Document, lines: list[str]) -> None:
    paragraph = document.add_paragraph()
    paragraph.paragraph_format.left_indent = Inches(0.2)
    paragraph.paragraph_format.right_indent = Inches(0.2)
    paragraph.paragraph_format.space_before = Pt(4)
    paragraph.paragraph_format.space_after = Pt(8)
    paragraph.paragraph_format.line_spacing = 1.0
    properties = paragraph._p.get_or_add_pPr()
    shading = OxmlElement("w:shd")
    shading.set(qn("w:fill"), "F1F5F9")
    properties.append(shading)
    run = paragraph.add_run("\n".join(lines))
    _set_run_font(run, name="Consolas", size=8.5, color=RGBColor(0x1F, 0x29, 0x37))


def _set_picture_alt_text(paragraph, description: str) -> None:
    drawings = paragraph._p.xpath(".//wp:docPr")
    if drawings:
        drawings[0].set("descr", description)


def _add_figure(document: Document, source_path: Path, alt_text: str) -> None:
    paragraph = document.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.paragraph_format.space_before = Pt(6)
    paragraph.paragraph_format.space_after = Pt(2)
    paragraph.paragraph_format.keep_with_next = True
    run = paragraph.add_run()
    run.add_picture(str(source_path), width=Inches(6.35))
    _set_picture_alt_text(paragraph, alt_text)
    caption = document.add_paragraph(alt_text, style="Caption")
    caption.alignment = WD_ALIGN_PARAGRAPH.CENTER


def _add_body_paragraph(document: Document, text: str, *, style: str | None = None) -> None:
    paragraph = document.add_paragraph(style=style)
    if style is None:
        paragraph.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    _add_inline(paragraph, text)
    if re.match(r"^\[\d+\]", text):
        paragraph.paragraph_format.left_indent = Inches(0.25)
        paragraph.paragraph_format.first_line_indent = Inches(-0.25)
        paragraph.paragraph_format.space_after = Pt(5)
        paragraph.paragraph_format.line_spacing = 1.15


def _parse_table(lines: list[str], start: int) -> tuple[list[list[str]], int]:
    rows: list[list[str]] = []
    index = start
    while index < len(lines) and lines[index].strip().startswith("|"):
        cells = [item.strip() for item in lines[index].strip().strip("|").split("|")]
        if not all(re.fullmatch(r":?-{3,}:?", item) for item in cells):
            rows.append(cells)
        index += 1
    return rows, index


def build_docx(source_path: Path, output_path: Path) -> None:
    source_text = source_path.read_text(encoding="utf-8")
    lines = source_text.splitlines()
    if not lines or not lines[0].startswith("# "):
        raise ValueError("manuscript must start with a level-one title")
    title = lines[0][2:].strip()
    protocol_match = re.search(
        r"(?:Pre-search protocol SHA-256\s*\|\s*|protocol SHA-256 is\s*)`([0-9a-f]{64})`",
        source_text,
        flags=re.IGNORECASE,
    )
    protocol_sha256 = protocol_match.group(1) if protocol_match else ""

    document = Document()
    _configure_styles(document)
    _configure_section(document, protocol_sha256=protocol_sha256)
    _add_title_block(document, title)
    document.core_properties.title = title
    document.core_properties.subject = "SoftwareX software article"
    author_match = re.search(r"\*\*Authors:\*\*\s*(.+)", source_text)
    author_value = author_match.group(1).strip() if author_match else "JSHS contributors"
    if author_value.startswith("["):
        author_value = "JSHS contributors"
    document.core_properties.author = author_value
    document.core_properties.last_modified_by = author_value
    document.core_properties.keywords = (
        "Codex; rule strategy; quantitative backtesting; strategy search; design by contract; panel-native"
    )
    now = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
    document.core_properties.created = now
    document.core_properties.modified = now
    settings = document.settings._element
    update_fields = settings.find(qn("w:updateFields"))
    if update_fields is None:
        update_fields = OxmlElement("w:updateFields")
        settings.append(update_fields)
    update_fields.set(qn("w:val"), "true")

    table_index = 0
    index = 1
    while index < len(lines):
        line = lines[index]
        stripped = line.strip()
        if not stripped:
            index += 1
            continue
        if stripped.startswith("```"):
            language = stripped[3:].strip()
            index += 1
            block: list[str] = []
            while index < len(lines) and not lines[index].strip().startswith("```"):
                block.append(lines[index])
                index += 1
            if language:
                block.insert(0, f"[{language}]")
            _add_code_block(document, block)
            index += 1
            continue
        if stripped.startswith("!["):
            match = re.fullmatch(r"!\[(.+)\]\((.+)\)", stripped)
            if not match:
                raise ValueError(f"invalid image syntax: {stripped}")
            image_path = (source_path.parent / match.group(2)).resolve()
            _add_figure(document, image_path, match.group(1))
            index += 1
            continue
        if stripped.startswith("|"):
            rows, index = _parse_table(lines, index)
            _add_table(document, rows, table_index)
            table_index += 1
            continue
        if stripped.startswith("### "):
            document.add_heading(stripped[4:], level=2)
            index += 1
            continue
        if stripped.startswith("## "):
            document.add_heading(stripped[3:], level=1)
            index += 1
            continue
        if stripped.startswith("# "):
            document.add_heading(stripped[2:], level=1)
            index += 1
            continue
        if stripped.startswith("- "):
            _add_body_paragraph(document, stripped[2:], style="List Bullet")
            index += 1
            continue
        if re.match(r"^\d+\. ", stripped):
            _add_body_paragraph(
                document,
                re.sub(r"^\d+\. ", "", stripped),
                style="List Number",
            )
            index += 1
            continue

        paragraph_lines = [stripped]
        index += 1
        while index < len(lines):
            candidate = lines[index].strip()
            if (
                not candidate
                or candidate.startswith(("#", "|", "- ", "```", "!["))
                or re.match(r"^\d+\. ", candidate)
            ):
                break
            paragraph_lines.append(candidate)
            index += 1
        text = " ".join(paragraph_lines)
        if text.startswith(("**Authors:**", "**Affiliations:**", "**Corresponding author:**")):
            paragraph = document.add_paragraph()
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
            paragraph.paragraph_format.space_after = Pt(3)
            _add_inline(paragraph, text)
        else:
            _add_body_paragraph(document, text)

    if table_index != len(TABLE_CAPTIONS):
        raise ValueError(f"expected {len(TABLE_CAPTIONS)} tables, found {table_index}")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    document.save(output_path)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    build_docx(args.source.resolve(), args.output.resolve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
