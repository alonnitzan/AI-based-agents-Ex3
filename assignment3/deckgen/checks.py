"""Deterministic acceptance checks.

Each check returns {id, group, passed, problems}. Outline checks read the spec.
File and layout checks read the saved PPTX.
"""

import math
import re
from pathlib import Path

from pptx import Presentation
from pptx.enum.text import PP_ALIGN
from pptx.util import Emu

from . import config as c
from .examples import full_chain, needs_model, normalise, run_examples, screen, unused_bindings
from .schema import CodeSlide, DiagramSlide, ExplainSlide, Outline

HEBREW = re.compile(r"[\u0590-\u05FF]")
ENGLISH = re.compile(r"[A-Za-z]")
PLACEHOLDER = re.compile(r"\b(TODO|TBD|FIXME|XXX|lorem ipsum|placeholder)\b", re.IGNORECASE)


def check(check_id: str, group: str, problems: list[str]) -> dict:
    return {"id": check_id, "group": group, "passed": not problems, "problems": problems}


def strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from strings(item)


# --- Outline ---

def coverage_checks(outline: Outline) -> list[dict]:
    slides = outline.slides
    ids = [s.id for s in slides]
    types = {s.type for s in slides}
    count = [] if c.MIN_SLIDES <= len(slides) <= c.MAX_SLIDES else [
        f"{len(slides)} slides, expected {c.MIN_SLIDES}-{c.MAX_SLIDES}"]
    levels = []
    for level in c.LEVELS:
        mine = [s.type for s in slides if s.level == level and s.type != "title"]
        if not mine:
            levels.append(f"level {level} is missing")
            continue
        if len(mine) < c.MIN_CONTENT_SLIDES_PER_LEVEL:
            levels.append(f"level {level} has {len(mine)} content slides, needs {c.MIN_CONTENT_SLIDES_PER_LEVEL}")
        for needed, why in (("explain", "mechanism and API"), ("code", "code with input and output"),
                            ("result", "result, limitation and use case")):
            if needed not in mine:
                levels.append(f"level {level} has no '{needed}' slide ({why})")
    apis = []
    for level, groups in c.LEVEL_CODE.items():
        code = "\n".join(s.content.code for s in slides if isinstance(s, CodeSlide) and s.level == level)
        apis += [f"level {level}: the code example must use {' or '.join(group)}" for group in groups
                 if code and not any(name in code for name in group)]
    first = [next((i for i, s in enumerate(slides) if s.level == level), None) for level in c.LEVELS]
    if None not in first and first != sorted(first):
        levels.append("levels must appear in the order 1, 2, 3, 4")
    parts = [f"no slide of type '{t}'" for t in ("diagram", "table", "sources") if t not in types]
    parts += [f"no slide with level '{v}'" for v in ("opening", "comparison", "process", "closing")
              if v not in {s.level for s in slides}]
    return [
        check("slide_count", "coverage", count),
        check("unique_ids", "coverage", [f"duplicate id: {i}" for i in sorted({i for i in ids if ids.count(i) > 1})]),
        check("levels", "coverage", levels),
        check("level_api", "coverage", apis),
        check("required_parts", "coverage", parts),
    ]


def integrity_checks(outline: Outline, sources: dict) -> list[dict]:
    notes, refs, leftovers, code, bindings, deps, labels = [], [], [], [], [], [], []
    seen: list[str] = []
    for s in outline.slides:
        words = len(s.notes.split())
        # The cover is not a content slide, so its notes may be short but not empty.
        low = 1 if s.type == "title" else c.NOTES_MIN_WORDS
        if not low <= words <= c.NOTES_MAX_WORDS:
            notes.append(f"{s.id}: notes have {words} words, expected {low}-{c.NOTES_MAX_WORDS}")
        elif not HEBREW.search(s.notes):
            notes.append(f"{s.id}: notes are not in Hebrew")
        if not s.source_ids:
            refs.append(f"{s.id}: no sources")
        refs += [f"{s.id}: unknown source id '{i}'" for i in s.source_ids if i not in sources]
        leftovers += [f"{s.id}: leftover '{m.group(0)}'" for t in strings(s.model_dump())
                      for m in [PLACEHOLDER.search(t)] if m]
        if isinstance(s, ExplainSlide):
            # A decorator is not a complete statement, so give it a function to decorate.
            code += [f"{s.id}: api line {line!r} is not Python: {p}" for line in s.content.api
                     for p in screen(line + "\ndef f(): ..." if line.startswith("@") else line)]
        if isinstance(s, DiagramSlide) and s.content.layout == "flow":
            labels += [f"{s.id}: remove the number from {node.label!r}, the builder adds it" for node in s.content.nodes
                       if re.match(r"\d", node.label)]
        if isinstance(s, (CodeSlide, ExplainSlide)):
            source = s.content.code if isinstance(s, CodeSlide) else "\n".join(s.content.api)
            if not screen(source):
                bindings += [f"{s.id}: {p}" for p in unused_bindings(source)]
        if isinstance(s, CodeSlide):
            code += [f"{s.id}: {p}" for p in screen(s.content.code)]
            deps += [f"{s.id}: depends_on '{d}' is not an earlier code slide" for d in s.content.depends_on if d not in seen]
            seen.append(s.id)
    return [
        check("notes", "integrity", notes), check("sources", "integrity", refs),
        check("no_placeholders", "integrity", leftovers), check("code_syntax", "integrity", code),
        check("bind_tools_used", "integrity", bindings), check("code_dependencies", "integrity", deps),
        check("step_labels", "integrity", labels),
    ]


def example_checks(outline: Outline) -> tuple[list[dict], dict]:
    """Run the examples, and compare the real output of the local ones with the slide."""
    slides = [s for s in outline.slides if isinstance(s, CodeSlide)]
    if any(screen(s.content.code) for s in slides):
        return [check("examples_run", "examples", ["not run: fix code_syntax first"])], {}
    labels = []
    for s in slides:
        model = needs_model("\n".join([*full_chain(outline, s), s.content.code]))
        if not model and s.content.output_kind != "measured":
            labels.append(f"{s.id}: runs without a model, so output_kind must be 'measured'")
        if model and s.content.output_kind == "measured":
            labels.append(f"{s.id}: needs a model, so output_kind must be 'illustrative'")
    measured = [s for s in slides if s.content.output_kind == "measured"]
    if len(measured) < c.MIN_MEASURED_EXAMPLES:
        labels.append(f"{len(measured)} measured examples, needs {c.MIN_MEASURED_EXAMPLES}")
    if labels:
        return [check("output_labels", "examples", labels),
                check("examples_run", "examples", ["not run: fix output_labels first"])], {}
    results = run_examples(outline)
    broken = [f"{s.id}: fails before the first model call: {results[s.id]['error']}" for s in slides
              if s not in measured and not results[s.id]["ok"]]
    problems = []
    for s in measured:
        result = results[s.id]
        if not result["ok"]:
            problems.append(f"{s.id}: failed to run: {result['error']}")
        elif normalise(result["output"]) != normalise(s.content.expected_output):
            problems.append(f"{s.id}: expected_output differs from the real output, which is {result['output'][:400]!r}")
    return [check("output_labels", "examples", []), check("examples_run", "examples", problems),
            check("model_examples_start", "examples", broken)], results


def outline_checks(outline: Outline, sources: dict) -> tuple[list[dict], dict]:
    examples, results = example_checks(outline)
    return coverage_checks(outline) + integrity_checks(outline, sources) + examples, results


# --- Saved file ---

def text_frames(shape):
    if shape.has_text_frame:
        yield shape.text_frame
    elif getattr(shape, "has_table", False) and shape.has_table:
        for row in shape.table.rows:
            for cell in row.cells:
                yield cell.text_frame


def file_checks(path: Path, outline: Outline) -> list[dict]:
    try:
        deck = list(Presentation(path).slides)
    except Exception as error:
        return [check("reopens", "file", [f"cannot open the file: {type(error).__name__}: {error}"])]
    count = [] if len(deck) == len(outline.slides) else [f"file has {len(deck)} slides, outline has {len(outline.slides)}"]
    titles, notes, body = [], [], []
    for spec, slide in zip(outline.slides, deck):
        if slide.shapes.title is None or slide.shapes.title.text_frame.text.strip() != spec.title:
            titles.append(f"{spec.id}: title was not written")
        if not slide.has_notes_slide or slide.notes_slide.notes_text_frame.text.strip() != spec.notes.strip():
            notes.append(f"{spec.id}: notes were not written")
        written = "\n".join(f.text for shape in slide.shapes for f in text_frames(shape))
        dump = spec.content.model_dump(exclude={"depends_on", "output_kind", "origin", "layout"})
        body += [f"{spec.id}: content is missing from the slide: {t[:40]!r}" for t in strings(dump)
                 if t.strip() not in written]
    return [check("reopens", "file", []), check("file_slide_count", "file", count), check("titles_written", "file", titles),
            check("notes_written", "file", notes), check("content_written", "file", body)]


def text_height(frame, width_in: float) -> float:
    """Estimate the height of wrapped text, in inches."""
    total = 0.0
    for para in frame.paragraphs:
        if not para.runs:
            continue
        size = max(r.font.size.pt for r in para.runs if r.font.size)
        mono = para.runs[0].font.name == c.CODE_FONT
        text = "".join(r.text for r in para.runs).strip()
        char = size / 72 * (0.55 if mono else 0.5)
        total += max(1, math.ceil(len(text) * char / width_in)) * size * 1.2 / 72
        total += (para.space_after.pt / 72) if para.space_after else 0
    return total


def overlaps(a, b) -> bool:
    slack = Emu(18288)  # 0.02 inch
    return (a.left + slack < b.left + b.width and b.left + slack < a.left + a.width
            and a.top + slack < b.top + b.height and b.top + slack < a.top + a.height)


def layout_checks(path: Path, slide_ids: list[str]) -> list[dict]:
    prs = Presentation(path)
    bounds, rtl, mixed, ltr, fonts, fit, collide = [], [], [], [], [], [], []
    for index, slide in enumerate(prs.slides):
        sid = slide_ids[index] if index < len(slide_ids) else f"slide-{index + 1}"
        with_text = []
        for shape in slide.shapes:
            role = shape.name.split("|")[0]
            where = f"{sid} / {shape.name}"
            if (shape.left < 0 or shape.top < 0 or shape.left + shape.width > prs.slide_width
                    or shape.top + shape.height > prs.slide_height):
                bounds.append(f"{where}: outside the slide")
            frames = list(text_frames(shape))
            if any(f.text.strip() for f in frames):
                with_text.append(shape)
            for frame in frames:
                for para in frame.paragraphs:
                    if not para.runs:
                        continue
                    text = "".join(r.text for r in para.runs)
                    direction = para._p.pPr.get("rtl") if para._p.pPr is not None else None
                    if HEBREW.search(text) and (direction != "1" or para.alignment != PP_ALIGN.RIGHT):
                        rtl.append(f"{where}: Hebrew text is not right-aligned RTL")
                    if role == "code" and (direction != "0" or para.alignment != PP_ALIGN.LEFT):
                        ltr.append(f"{where}: code is not left-aligned LTR")
                    for run in para.runs:
                        if direction == "1" and ENGLISH.search(run.text) and (
                                HEBREW.search(run.text) or run._r.get_or_add_rPr().get("lang") != "en-US"):
                            mixed.append(f"{where}: English must be in its own en-US run: {run.text[:40]!r}")
                        if role == "code" and "source-" not in shape.name and run.font.name != c.CODE_FONT:
                            ltr.append(f"{where}: code is not in {c.CODE_FONT}")
                        minimum = c.MIN_FONT_PT.get(role)
                        if minimum is None:
                            fonts.append(f"{where}: text in a shape with an unknown role")
                        elif run.font.size is None or run.font.size.pt < minimum:
                            size = run.font.size.pt if run.font.size else "inherited"
                            fonts.append(f"{where}: font size {size}, minimum {minimum}")
            if shape.has_text_frame and shape.text_frame.text.strip():
                frame = shape.text_frame
                width = Emu(shape.width - frame.margin_left - frame.margin_right).inches
                room = Emu(shape.height - frame.margin_top - frame.margin_bottom).inches
                need = text_height(frame, width)
                if need > room + 0.05:
                    fit.append(f"{where}: text needs about {need:.2f} inches, the box has {room:.2f}; shorten it")
            elif getattr(shape, "has_table", False) and shape.has_table:
                widths = [Emu(col.width).inches - 0.2 for col in shape.table.columns]
                need = sum(max(max(text_height(cell.text_frame, widths[i]) + 0.1 for i, cell in enumerate(row.cells)),
                               Emu(row.height).inches) for row in shape.table.rows)
                if Emu(shape.top).inches + need > 6.85:
                    fit.append(f"{where}: the table needs about {need:.2f} inches; shorten the cells")
        collide += [f"{sid}: '{a.name}' overlaps '{b.name}'" for i, a in enumerate(with_text)
                    for b in with_text[i + 1:] if overlaps(a, b)]
    return [check("in_bounds", "layout", bounds), check("hebrew_rtl", "layout", rtl),
            check("mixed_text_runs", "layout", mixed), check("code_ltr_mono", "layout", ltr),
            check("font_sizes", "layout", fonts), check("text_fits", "layout", fit), check("no_overlap", "layout", collide)]


def failed(checks: list[dict]) -> list[dict]:
    return [item for item in checks if not item["passed"]]
