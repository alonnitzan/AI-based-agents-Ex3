"""Turn a validated outline into one PowerPoint file.

The text box and accent-rule helpers are adapted from slide_kit.py in
ed-donner/agents (MIT licence, see THIRD_PARTY_NOTICES.md). Right-to-left text,
the templates and the multi-slide structure are new.

Every shape name starts with its role ("title", "body", "code", ...). The checks
read that role from the saved file to know which rules apply.
"""

import re
from datetime import datetime, timezone
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

from . import config as c
from .schema import Outline


def rgb(value: str) -> RGBColor:
    return RGBColor.from_string(value)


NAVY, INK, MUTED, PAPER, WHITE = (rgb(v) for v in ("14213D", "1F2937", "5B6472", "F7F8FA", "FFFFFF"))
CARD, CODE_BG, CODE_INK = rgb("FFFFFF"), rgb("14213D"), rgb("E8EDF5")
ACCENT = {
    "1": rgb("0F766E"), "2": rgb("1D4ED8"), "3": rgb("B45309"), "4": rgb("7E22CE"),
}
LABEL = {
    "opening": "פתיחה", "1": "רמה 1: אבני בניין", "2": "רמה 2: תזמור", "3": "רמה 3: סוכן",
    "4": "רמה 4: מסגרת עבודה לסוכן", "comparison": "השוואה ובחירה",
    "process": "איך נוצרה המצגת", "closing": "סיכום",
}
WORD = r"[@_]*[A-Za-z][A-Za-z0-9_@./()\[\]{}=\"'+-]*"
# English words in a row, but not across the end of a sentence. A path may start with a slash.
LATIN = re.compile(rf"(?:(?<!\S)/)?{WORD}(?:(?<!\.) +{WORD})*")
PAIRS = {")": "(", "]": "[", "}": "{"}


def split_runs(text: str) -> list[tuple[str, bool]]:
    """Split Hebrew text into (part, is_english) runs.

    PowerPoint misplaces '@', digits and brackets when a Hebrew-language run
    contains English, so each English span becomes its own en-US run.
    """
    parts, position = [], 0
    for match in LATIN.finditer(text):
        span = match.group(0)
        # Sentence punctuation, and a bracket opened in the Hebrew part, stay with the Hebrew.
        while span[-1] in ".-=+\"'" or (span[-1] == "/" and span[0] != "/") or (
                span[-1] in PAIRS and span.count(span[-1]) > span.count(PAIRS[span[-1]])):
            span = span[:-1]
        if match.start() > position:
            parts.append((text[position:match.start()], False))
        parts.append((span, True))
        position = match.start() + len(span)
    if position < len(text):
        parts.append((text[position:], False))
    return parts or [(text, False)]


def write(frame, paragraphs, size, color, *, rtl=True, bold=False, font=None, bullet=False, align=None, gap=0):
    """Fill a text frame. Hebrew is right-aligned RTL, code is left-aligned LTR."""
    frame.word_wrap = True
    for i, line in enumerate(paragraphs):
        para = frame.paragraphs[0] if i == 0 else frame.add_paragraph()
        para.alignment = align or (PP_ALIGN.RIGHT if rtl else PP_ALIGN.LEFT)
        props = para._p.get_or_add_pPr()
        props.set("rtl", "1" if rtl else "0")
        if gap:
            para.space_after = Pt(gap)
        if bullet:
            props.set("marL", str(Inches(0.3)))
            props.set("indent", str(-Inches(0.3)))
            char = props.makeelement(qn("a:buChar"), {"char": "•"})
            props.append(char)
        for part, english in split_runs(line) if rtl else [(line, True)]:
            run = para.add_run()
            run.text = part
            run.font.size = Pt(size)
            run.font.bold = bold
            run.font.color.rgb = color
            run.font.name = font or c.HEBREW_FONT
            props = run._r.get_or_add_rPr()
            props.set("lang", "en-US" if english else "he-IL")
            for tag in ("a:ea", "a:cs"):
                props.append(props.makeelement(qn(tag), {"typeface": run.font.name}))


def textbox(slide, name, x, y, w, h, paragraphs, size, color, *, anchor=MSO_ANCHOR.TOP, **style):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    box.name = name
    frame = box.text_frame
    frame.margin_left = frame.margin_right = Inches(0.08)
    frame.margin_top = frame.margin_bottom = Inches(0.04)
    frame.vertical_anchor = anchor
    write(frame, [paragraphs] if isinstance(paragraphs, str) else paragraphs, size, color, **style)
    return box


def block(slide, name, x, y, w, h, fill, line=None, shape=MSO_SHAPE.RECTANGLE):
    item = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    item.name = name
    item.fill.solid()
    item.fill.fore_color.rgb = fill
    item.shadow.inherit = False
    if line is None:
        item.line.fill.background()
    else:
        item.line.color.rgb = line
        item.line.width = Pt(1)
    return item


# --- Templates. The content area is x 0.5-12.83, y 1.7-6.75. ---

def draw_title(slide, spec, accent, sources):
    textbox(slide, "body|subtitle", 1.0, 4.0, 11.33, 1.2, spec.content.subtitle, 22, rgb("CBD5E1"))


def draw_explain(slide, spec, accent, sources):
    api = spec.content.api
    # Use larger text when there is no code panel.
    short = all(len(line) <= 80 for line in spec.content.bullets)
    height, size, gap = (3.55, 20, 12) if api else ((4.9, 24, 22) if short else (4.9, 22, 14))
    textbox(slide, "body|bullets", 0.5, 1.75, 12.33, height, spec.content.bullets, size, INK, bullet=True, gap=gap)
    if api:
        block(slide, "deco|api", 0.5, 5.45, 12.33, 1.25, CODE_BG)
        textbox(slide, "code|api", 0.7, 5.5, 11.9, 1.15, api, 16, CODE_INK, rtl=False,
                font=c.CODE_FONT, anchor=MSO_ANCHOR.MIDDLE)


def draw_code(slide, spec, accent, sources):
    content = spec.content
    block(slide, "deco|code", 0.5, 1.68, 7.6, 5.15, CODE_BG)
    textbox(slide, "code|code", 0.6, 1.72, 7.4, 5.07, content.code.split("\n"), 14, CODE_INK,
            rtl=False, font=c.CODE_FONT)
    textbox(slide, "body|explanation", 8.35, 1.7, 4.48, 1.75, content.explanation, 18, INK)
    textbox(slide, "label|input", 8.35, 3.5, 4.48, 0.3, "קלט", 14, accent, bold=True)
    block(slide, "deco|input", 8.35, 3.82, 4.48, 0.85, CARD, line=accent)
    textbox(slide, "code|input", 8.4, 3.84, 4.38, 0.81, content.input.split("\n"), 14, INK,
            rtl=False, font=c.CODE_FONT)
    measured = content.output_kind == "measured"
    label = "פלט שנמדד בהרצה" if measured else "פלט להמחשה (לא נמדד)"
    textbox(slide, "label|output", 8.35, 4.95, 4.48, 0.3, label, 14, accent, bold=True)
    block(slide, "deco|output", 8.35, 5.3, 4.48, 1.4, CARD, line=accent)
    textbox(slide, "code|output", 8.4, 5.33, 4.38, 1.34, content.expected_output.split("\n"), 14, INK,
            rtl=False, font=c.CODE_FONT)


def draw_result(slide, spec, accent, sources):
    content = spec.content
    top = [("תוצאה צפויה", content.result), ("מגבלה", content.limitation), ("מתי מתאים", content.use_case)]
    bottom = [("מה נחסך", content.saves), ("מה נשאר באחריות המפתח", content.developer_responsibility)]
    for row, y, width in ((top, 1.75, 3.97), (bottom, 4.35, 6.06)):
        for i, (heading, body) in enumerate(row):
            x = 12.83 - (i + 1) * width - i * 0.21
            block(slide, f"deco|card-{y}-{i}", x, y, width, 2.35, CARD, line=rgb("D5DAE1"))
            block(slide, f"deco|bar-{y}-{i}", x, y, width, 0.07, accent)
            textbox(slide, f"label|card-{y}-{i}", x + 0.1, y + 0.15, width - 0.2, 0.38, heading, 16, accent, bold=True)
            textbox(slide, f"body|card-{y}-{i}", x + 0.1, y + 0.58, width - 0.2, 1.7, body, 18, INK)


def draw_diagram(slide, spec, accent, sources):
    nodes = spec.content.nodes
    colors = [ACCENT["1"], ACCENT["2"], ACCENT["3"], ACCENT["4"], NAVY, MUTED]
    if spec.content.layout == "stack":
        # The first node is drawn at the bottom.
        step = 4.2 / len(nodes)
        for i, node in enumerate(nodes):
            y = 1.75 + (len(nodes) - 1 - i) * step
            block(slide, f"deco|layer-{i}", 0.5, y, 12.33, step - 0.1, CARD, line=colors[i])
            block(slide, f"deco|tag-{i}", 8.6, y, 4.23, step - 0.1, colors[i])
            textbox(slide, f"body|label-{i}", 8.7, y, 4.03, step - 0.1, node.label, 18, WHITE, bold=True,
                    anchor=MSO_ANCHOR.MIDDLE)
            textbox(slide, f"body|detail-{i}", 0.6, y, 7.85, step - 0.1, node.detail, 16, INK,
                    anchor=MSO_ANCHOR.MIDDLE)
    else:
        # Up to three boxes per row, from right to left.
        rows = [nodes[:3], nodes[3:]] if len(nodes) > 3 else [nodes]
        height = 1.95 if len(rows) == 2 else 2.8
        index = 0
        for r, row in enumerate(rows):
            y = 1.75 + r * 2.15 if len(rows) == 2 else 2.4
            for i, node in enumerate(row):
                x = 12.83 - (i + 1) * 3.75 - i * 0.54
                block(slide, f"deco|box-{index}", x, y, 3.75, height, CARD, line=accent)
                block(slide, f"deco|bar-{index}", x, y, 3.75, 0.07, accent)
                textbox(slide, f"body|label-{index}", x + 0.1, y + 0.13, 3.55, 0.7, f"{index + 1}. {node.label}",
                        16, accent, bold=True)
                textbox(slide, f"body|detail-{index}", x + 0.1, y + 0.83, 3.55, height - 0.88, node.detail, 16, INK)
                if i > 0:
                    block(slide, f"deco|arrow-{index}", x + 3.75 + 0.1, y + height / 2 - 0.15, 0.34, 0.3, accent,
                          shape=MSO_SHAPE.LEFT_ARROW)
                index += 1
    textbox(slide, "body|caption", 0.5, 6.05, 12.33, 0.65, spec.content.caption, 16, MUTED, anchor=MSO_ANCHOR.MIDDLE)


def draw_table(slide, spec, accent, sources):
    headers, rows = spec.content.headers, spec.content.rows
    height = min(4.9, 0.55 + 0.75 * len(rows))
    frame = slide.shapes.add_table(len(rows) + 1, len(headers), Inches(0.5), Inches(1.75), Inches(12.33), Inches(height))
    frame.name = "table|table"
    table = frame.table
    table._tbl.tblPr.set("rtl", "1")
    for r, row in enumerate([headers, *rows]):
        table.rows[r].height = Inches(0.55 if r == 0 else (height - 0.55) / len(rows))
        for col, value in enumerate(row):
            cell = table.cell(r, col)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.fill.solid()
            cell.fill.fore_color.rgb = NAVY if r == 0 else (CARD if r % 2 else rgb("EEF1F5"))
            write(cell.text_frame, [value], 16, WHITE if r == 0 else INK,
                  bold=r == 0 or col == 0)


def draw_sources(slide, spec, accent, sources):
    textbox(slide, "body|intro", 0.5, 1.65, 12.33, 0.5, spec.content.intro, 16, INK)
    items = [sources[i] for i in spec.source_ids if i in sources]
    half = max(6, (len(items) + 1) // 2)
    for i, item in enumerate(items):
        x = 6.75 if i < half else 0.5
        y = 2.3 + (i % half) * (4.4 / half)
        box = textbox(slide, f"code|source-{i}", x, y, 6.08, 0.4, f"{i + 1}. {item['title']}", 14, ACCENT["2"], rtl=False)
        box.text_frame.paragraphs[0].runs[0].hyperlink.address = item["url"]


DRAW = {
    "title": draw_title, "explain": draw_explain, "code": draw_code, "result": draw_result,
    "diagram": draw_diagram, "table": draw_table, "sources": draw_sources,
}


def add_slide(prs, spec, number: int, sources: dict) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[5])  # Title Only
    accent = ACCENT.get(spec.level, NAVY)
    cover = spec.type == "title"
    slide.background.fill.solid()
    slide.background.fill.fore_color.rgb = NAVY if cover else PAPER

    title = slide.shapes.title
    title.name = "title|title"
    x, y, w, h = (1.0, 2.3, 11.33, 1.5) if cover else (0.5, 0.75, 12.33, 0.8)
    title.left, title.top, title.width, title.height = Inches(x), Inches(y), Inches(w), Inches(h)
    title.text_frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    title.text_frame.margin_left = title.text_frame.margin_right = Inches(0.08)
    write(title.text_frame, [spec.title], 40 if cover else 30, WHITE if cover else NAVY, bold=True)

    if cover:
        block(slide, "deco|rule", 10.1, 3.85, 2.15, 0.06, rgb("2DD4BF"))
    else:
        block(slide, "deco|edge", 13.133, 0, 0.2, c.SLIDE_H, accent)
        textbox(slide, "label|level", 0.5, 0.38, 12.33, 0.36, LABEL[spec.level], 14, accent, bold=True)
        textbox(slide, "footer|number", 0.5, 6.95, 0.8, 0.3, str(number), 11, MUTED, rtl=False)
        if spec.type != "sources":
            names = " | ".join(sources[i]["title"] for i in spec.source_ids if i in sources)
            textbox(slide, "footer|sources", 1.4, 6.95, 11.43, 0.3, names, 11, MUTED, rtl=False, align=PP_ALIGN.RIGHT)
    DRAW[spec.type](slide, spec, accent, sources)

    notes = slide.notes_slide.notes_text_frame
    notes.text = spec.notes
    for para in notes.paragraphs:
        para.alignment = PP_ALIGN.RIGHT
        para._p.get_or_add_pPr().set("rtl", "1")


def build_presentation(outline: Outline, sources: dict, path: Path) -> None:
    """Create ONE presentation, add every slide, save once."""
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(c.SLIDE_W), Inches(c.SLIDE_H)
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    info = prs.core_properties
    info.title, info.language, info.comments = outline.deck_title, "he-IL", ""
    info.author = info.last_modified_by = "Assignment 3 deck generator"
    info.created = info.modified = now
    for number, spec in enumerate(outline.slides, 1):
        add_slide(prs, spec, number, sources)
    prs.save(path)
