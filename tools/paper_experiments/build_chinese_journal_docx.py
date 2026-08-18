from __future__ import annotations

import argparse
import re
from datetime import datetime, timezone
from pathlib import Path

from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Inches, Pt, RGBColor


# A4 with 2.5 cm margins is an explicit Chinese-journal override of the
# narrative-proposal preset. The resulting usable width is fixed at 9072 DXA.
CONTENT_WIDTH_DXA = 9072
TABLE_INDENT_DXA = 100
BODY_COLOR = RGBColor(0x22, 0x27, 0x2B)
MUTED_COLOR = RGBColor(0x65, 0x6D, 0x75)
LIGHT_FILL = "F2F4F5"

TABLE_WIDTHS = (
    (1900, 2400, 4772),
    (1100, 2350, 3100, 2522),
    (1700, 3600, 3772),
    (1300, 3400, 4372),
    (650, 1250, 1250, 1250, 1250, 3422),
    (1400, 1000, 2200, 2200, 2272),
    (2000, 3000, 4072),
)

INLINE_PATTERN = re.compile(r"(\*\*.*?\*\*|`.*?`|\*[^*]+?\*)")
LONG_IDENTIFIER_PATTERN = re.compile(r"`[0-9a-f]{40,64}`")


def _set_run_font(
    run,
    *,
    east_asia: str = "宋体",
    latin: str = "Times New Roman",
    size: float | None = None,
    color: RGBColor | None = None,
    bold: bool | None = None,
    italic: bool | None = None,
) -> None:
    run.font.name = latin
    rfonts = run._element.get_or_add_rPr().rFonts
    rfonts.set(qn("w:ascii"), latin)
    rfonts.set(qn("w:hAnsi"), latin)
    rfonts.set(qn("w:eastAsia"), east_asia)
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
    normal.font.name = "Times New Roman"
    normal._element.rPr.rFonts.set(qn("w:ascii"), "Times New Roman")
    normal._element.rPr.rFonts.set(qn("w:hAnsi"), "Times New Roman")
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "宋体")
    normal.font.size = Pt(10.5)
    normal.font.color.rgb = BODY_COLOR
    normal.paragraph_format.space_before = Pt(0)
    normal.paragraph_format.space_after = Pt(0)
    normal.paragraph_format.line_spacing = 1.5
    normal.paragraph_format.widow_control = True

    heading_tokens = {
        "Heading 1": (14.0, 14, 6),
        "Heading 2": (12.0, 10, 4),
        "Heading 3": (11.0, 8, 3),
    }
    for style_name, (size, before, after) in heading_tokens.items():
        style = document.styles[style_name]
        style.font.name = "Times New Roman"
        style._element.rPr.rFonts.set(qn("w:ascii"), "Times New Roman")
        style._element.rPr.rFonts.set(qn("w:hAnsi"), "Times New Roman")
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "黑体")
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = BODY_COLOR
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
        style.paragraph_format.line_spacing = 1.15
        style.paragraph_format.keep_with_next = True
        style.paragraph_format.keep_together = True

    caption = document.styles["Caption"]
    caption.font.name = "Times New Roman"
    caption._element.rPr.rFonts.set(qn("w:ascii"), "Times New Roman")
    caption._element.rPr.rFonts.set(qn("w:hAnsi"), "Times New Roman")
    caption._element.rPr.rFonts.set(qn("w:eastAsia"), "宋体")
    caption.font.size = Pt(9)
    caption.font.italic = False
    caption.font.color.rgb = BODY_COLOR
    caption.paragraph_format.space_before = Pt(5)
    caption.paragraph_format.space_after = Pt(4)
    caption.paragraph_format.line_spacing = 1.0
    caption.paragraph_format.keep_with_next = True


def _configure_section(document: Document, protocol_sha256: str) -> None:
    section = document.sections[0]
    section.page_width = Cm(21.0)
    section.page_height = Cm(29.7)
    section.top_margin = Cm(2.5)
    section.right_margin = Cm(2.5)
    section.bottom_margin = Cm(2.5)
    section.left_margin = Cm(2.5)
    section.header_distance = Cm(1.25)
    section.footer_distance = Cm(1.25)

    header = section.header
    header.is_linked_to_previous = False
    paragraph = header.paragraphs[0]
    paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
    paragraph.paragraph_format.space_after = Pt(0)
    run = paragraph.add_run("JSHS：面向目标驱动规则策略生产的 Codex 可审计工作流")
    _set_run_font(run, east_asia="宋体", size=8, color=MUTED_COLOR)
    if protocol_sha256:
        run = paragraph.add_run(f"  |  协议 {protocol_sha256[:12]}…")
        _set_run_font(run, east_asia="宋体", size=8, color=MUTED_COLOR)

    footer = section.footer
    footer.is_linked_to_previous = False
    paragraph = footer.paragraphs[0]
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.paragraph_format.space_after = Pt(0)
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), "PAGE")
    paragraph._p.append(field)


def _add_inline(paragraph, text: str, *, size: float = 10.5) -> None:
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
            _set_run_font(run, east_asia="微软雅黑", latin="Consolas", size=max(8.5, size - 1))
            shading = OxmlElement("w:shd")
            shading.set(qn("w:fill"), "F3F5F6")
            run._element.get_or_add_rPr().append(shading)
        else:
            run = paragraph.add_run(token[1:-1])
            run.italic = True
        cursor = match.end()
    if cursor < len(text):
        paragraph.add_run(text[cursor:])
    for run in paragraph.runs:
        if run.font.name != "Consolas":
            _set_run_font(run, size=size, color=BODY_COLOR, bold=run.bold, italic=run.italic)


def _add_title(document: Document, text: str, *, english: bool = False) -> None:
    paragraph = document.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.paragraph_format.space_before = Pt(8 if not english else 14)
    paragraph.paragraph_format.space_after = Pt(8 if not english else 5)
    paragraph.paragraph_format.keep_with_next = True
    run = paragraph.add_run(text)
    _set_run_font(
        run,
        east_asia="黑体",
        size=16 if not english else 14,
        bold=True,
    )


def _add_centered_metadata(document: Document, text: str, *, size: float = 10.5) -> None:
    paragraph = document.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.paragraph_format.space_before = Pt(0)
    paragraph.paragraph_format.space_after = Pt(2)
    paragraph.paragraph_format.line_spacing = 1.15
    _add_inline(paragraph, text, size=size)


def _add_abstract_label(document: Document, text: str) -> None:
    paragraph = document.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.paragraph_format.space_before = Pt(8)
    paragraph.paragraph_format.space_after = Pt(4)
    paragraph.paragraph_format.keep_with_next = True
    run = paragraph.add_run(text)
    _set_run_font(run, east_asia="黑体", size=11, bold=True)


def _add_body_paragraph(
    document: Document,
    text: str,
    *,
    first_line: bool = True,
    size: float = 10.5,
    english: bool = False,
) -> None:
    paragraph = document.add_paragraph()
    paragraph.alignment = (
        WD_ALIGN_PARAGRAPH.LEFT
        if LONG_IDENTIFIER_PATTERN.search(text)
        else WD_ALIGN_PARAGRAPH.JUSTIFY
    )
    paragraph.paragraph_format.space_before = Pt(0)
    paragraph.paragraph_format.space_after = Pt(0)
    paragraph.paragraph_format.line_spacing = 1.5
    if first_line:
        paragraph.paragraph_format.first_line_indent = Pt(size * 2)
    _add_inline(paragraph, text, size=size)
    if english:
        for run in paragraph.runs:
            _set_run_font(run, east_asia="宋体", latin="Times New Roman", size=size)


def _add_equation(document: Document, text: str, number: int) -> None:
    equation = text.strip().removeprefix("$$").removesuffix("$$")
    equation = (
        equation.replace("\\land", "∧")
        .replace("\\tau", "τ")
        .replace("\\min", "min")
        .replace("\\{", "{")
        .replace("\\}", "}")
    )
    paragraph = document.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
    paragraph.paragraph_format.space_before = Pt(5)
    paragraph.paragraph_format.space_after = Pt(5)
    paragraph.paragraph_format.keep_together = True
    paragraph.paragraph_format.tab_stops.add_tab_stop(Cm(8.0), WD_TAB_ALIGNMENT.CENTER)
    paragraph.paragraph_format.tab_stops.add_tab_stop(Cm(16.0), WD_TAB_ALIGNMENT.RIGHT)
    paragraph.add_run("\t")
    run = paragraph.add_run(equation)
    _set_run_font(run, east_asia="Cambria Math", latin="Cambria Math", size=10.5)
    number_run = paragraph.add_run(f"\t（{number}）")
    _set_run_font(number_run, east_asia="宋体", latin="Times New Roman", size=10.5)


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
        raise ValueError(f"table widths must sum to {CONTENT_WIDTH_DXA}: {widths}")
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
        grid_col = OxmlElement("w:gridCol")
        grid_col.set(qn("w:w"), str(width))
        grid.append(grid_col)

    for row in table.rows:
        row_pr = row._tr.get_or_add_trPr()
        row_pr.append(OxmlElement("w:cantSplit"))
        for cell, width in zip(row.cells, widths):
            cell.width = Inches(width / 1440)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            _set_cell_margins(cell, top=70, start=100, bottom=70, end=100)
            tc_width = cell._tc.get_or_add_tcPr().first_child_found_in("w:tcW")
            tc_width.set(qn("w:w"), str(width))
            tc_width.set(qn("w:type"), "dxa")

    header_pr = table.rows[0]._tr.get_or_add_trPr()
    repeat = OxmlElement("w:tblHeader")
    repeat.set(qn("w:val"), "true")
    header_pr.append(repeat)


def _shade_cell(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shading = tc_pr.first_child_found_in("w:shd")
    if shading is None:
        shading = OxmlElement("w:shd")
        tc_pr.append(shading)
    shading.set(qn("w:fill"), fill)


def _parse_table(lines: list[str], start: int) -> tuple[list[list[str]], int]:
    rows: list[list[str]] = []
    index = start
    while index < len(lines) and lines[index].strip().startswith("|"):
        cells = [cell.strip() for cell in lines[index].strip().strip("|").split("|")]
        if not all(re.fullmatch(r":?-{3,}:?", cell) for cell in cells):
            rows.append(cells)
        index += 1
    return rows, index


def _add_table(document: Document, rows: list[list[str]], index: int) -> None:
    if index >= len(TABLE_WIDTHS):
        raise ValueError(f"unexpected extra table {index + 1}")
    widths = TABLE_WIDTHS[index]
    if len(widths) != len(rows[0]):
        raise ValueError(f"table {index + 1} shape does not match configured widths")
    table = document.add_table(rows=len(rows), cols=len(rows[0]))
    table.style = "Table Grid"
    for row_index, values in enumerate(rows):
        for col_index, value in enumerate(values):
            cell = table.cell(row_index, col_index)
            paragraph = cell.paragraphs[0]
            is_numeric = bool(re.fullmatch(r"[-+]?\d[\d ./%（）()～.—·]*", value))
            narrative_table = index in {0, 1}
            paragraph.alignment = (
                WD_ALIGN_PARAGRAPH.CENTER
                if row_index == 0 or (is_numeric and not narrative_table)
                else WD_ALIGN_PARAGRAPH.LEFT
            )
            paragraph.paragraph_format.space_before = Pt(0)
            paragraph.paragraph_format.space_after = Pt(0)
            paragraph.paragraph_format.line_spacing = 1.15
            _add_inline(paragraph, value, size=8.0 if index in {2, 4, 5} else 8.5)
            for run in paragraph.runs:
                _set_run_font(
                    run,
                    east_asia="宋体",
                    size=8.0 if index in {2, 4, 5} else 8.5,
                    bold=True if row_index == 0 else run.bold,
                )
            if row_index == 0:
                _shade_cell(cell, LIGHT_FILL)
    _set_table_geometry(table, widths)
    spacer = document.add_paragraph()
    spacer.paragraph_format.space_after = Pt(1)


def _set_picture_alt_text(paragraph, description: str) -> None:
    drawings = paragraph._p.xpath(".//wp:docPr")
    if drawings:
        drawings[0].set("descr", description)


def _add_figure(document: Document, path: Path, description: str) -> None:
    paragraph = document.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.paragraph_format.space_before = Pt(5)
    paragraph.paragraph_format.space_after = Pt(2)
    paragraph.paragraph_format.keep_with_next = True
    run = paragraph.add_run()
    run.add_picture(str(path), width=Inches(6.1))
    _set_picture_alt_text(paragraph, description)
    caption = document.add_paragraph(description, style="Caption")
    caption.alignment = WD_ALIGN_PARAGRAPH.CENTER
    caption.paragraph_format.keep_with_next = False


def _add_table_caption(document: Document, text: str) -> None:
    caption = document.add_paragraph(text, style="Caption")
    caption.alignment = WD_ALIGN_PARAGRAPH.CENTER


def _add_reference(document: Document, text: str) -> None:
    paragraph = document.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
    paragraph.paragraph_format.left_indent = Pt(18)
    paragraph.paragraph_format.first_line_indent = Pt(-18)
    paragraph.paragraph_format.space_before = Pt(0)
    paragraph.paragraph_format.space_after = Pt(2)
    paragraph.paragraph_format.line_spacing = 1.15
    _add_inline(paragraph, text, size=9.0)


def build(source_path: Path, output_path: Path) -> None:
    source = source_path.read_text(encoding="utf-8")
    lines = source.splitlines()
    if not lines or not lines[0].startswith("# "):
        raise ValueError("source must start with a title")
    protocol_match = re.search(r"协议.*?`([0-9a-f]{64})`", source)
    protocol_sha = protocol_match.group(1) if protocol_match else ""
    author_match = re.search(r"^\*\*作者：\*\*\s*(.+?)\s*$", source, re.MULTILINE)
    author = author_match.group(1).strip().strip("[]") if author_match else ""

    document = Document()
    _configure_styles(document)
    _configure_section(document, protocol_sha)
    _add_title(document, lines[0][2:].strip())
    document.core_properties.title = lines[0][2:].strip()
    document.core_properties.subject = "中文期刊通用投稿稿件"
    document.core_properties.author = author or "JSHS contributors"
    document.core_properties.last_modified_by = author or "JSHS contributors"
    document.core_properties.keywords = "Codex; 代码智能体; 规则策略; 量化回测; 首次通过; 研究软件"
    now = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
    document.core_properties.created = now
    document.core_properties.modified = now
    update_fields = document.settings._element.find(qn("w:updateFields"))
    if update_fields is None:
        update_fields = OxmlElement("w:updateFields")
        document.settings._element.append(update_fields)
    update_fields.set(qn("w:val"), "true")

    table_index = 0
    equation_index = 0
    in_references = False
    in_english_abstract = False
    index = 1
    while index < len(lines):
        stripped = lines[index].strip()
        if not stripped:
            index += 1
            continue

        if stripped.startswith("!["):
            match = re.fullmatch(r"!\[(.+)\]\((.+)\)", stripped)
            if match is None:
                raise ValueError(f"invalid image syntax: {stripped}")
            _add_figure(document, (source_path.parent / match.group(2)).resolve(), match.group(1))
            index += 1
            continue

        if stripped.startswith("|"):
            rows, index = _parse_table(lines, index)
            _add_table(document, rows, table_index)
            table_index += 1
            continue

        if stripped.startswith("$$"):
            equation_index += 1
            _add_equation(document, stripped, equation_index)
            index += 1
            continue

        table_caption = re.fullmatch(r"\*\*(表\s*\d+.+)\*\*", stripped)
        if table_caption:
            _add_table_caption(document, table_caption.group(1))
            index += 1
            continue

        if stripped == "## 摘要":
            _add_abstract_label(document, "摘  要")
            in_english_abstract = False
            index += 1
            continue
        if stripped.startswith("## JSHS:"):
            _add_title(document, stripped[3:], english=True)
            in_english_abstract = True
            index += 1
            continue
        if stripped == "### Abstract":
            _add_abstract_label(document, "Abstract")
            in_english_abstract = True
            index += 1
            continue
        if stripped.startswith("## "):
            heading = stripped[3:]
            document.add_heading(heading, level=1)
            in_references = heading == "参考文献"
            in_english_abstract = False
            index += 1
            continue
        if stripped.startswith("### "):
            document.add_heading(stripped[4:], level=2)
            index += 1
            continue

        if re.match(r"^\[\d+\]", stripped) and in_references:
            _add_reference(document, stripped)
            index += 1
            continue

        if stripped.startswith(("**作者：**", "**单位：**", "**通信作者：**", "**基金项目：**")):
            _add_centered_metadata(document, stripped)
            index += 1
            continue
        if stripped.startswith(("**Authors:**", "**Affiliations:**")):
            _add_centered_metadata(document, stripped, size=9.5)
            index += 1
            continue
        if stripped.startswith(("**关键词：**", "**Keywords:**")):
            _add_body_paragraph(document, stripped, first_line=False, size=9.5, english=in_english_abstract)
            index += 1
            continue

        paragraph_lines = [stripped]
        index += 1
        while index < len(lines):
            candidate = lines[index].strip()
            if (
                not candidate
                or candidate.startswith(("#", "|", "![", "$$"))
                or re.fullmatch(r"\*\*表\s*\d+.+\*\*", candidate)
                or (in_references and re.match(r"^\[\d+\]", candidate))
            ):
                break
            paragraph_lines.append(candidate)
            index += 1
        text = " ".join(paragraph_lines)
        abstract_body = in_english_abstract or (document.paragraphs[-1].text == "摘  要")
        _add_body_paragraph(
            document,
            text,
            first_line=not abstract_body,
            size=9.5 if abstract_body else 10.5,
            english=in_english_abstract,
        )

    if table_index != len(TABLE_WIDTHS):
        raise ValueError(f"expected {len(TABLE_WIDTHS)} tables, found {table_index}")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    document.save(output_path)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    build(args.source.resolve(), args.output.resolve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
