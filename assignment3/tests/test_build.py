"""Build real files and check what was saved."""

import json

import pytest
from pptx import Presentation
from pptx.util import Inches, Pt

from deckgen.builder import build_presentation, split_runs
from deckgen.checks import failed, file_checks, layout_checks
from deckgen.schema import parse_outline
from tests import sample


@pytest.fixture
def small_deck(tmp_path, sources):
    outline, errors = parse_outline(sample.small())
    assert not errors
    path = tmp_path / "small.pptx"
    build_presentation(outline, sources, path)
    return path, outline


def layout_problems(path, outline):
    return {k["id"]: " ".join(k["problems"]) for k in failed(layout_checks(path, [s.id for s in outline.slides]))}


def test_every_template_passes(small_deck):
    path, outline = small_deck
    assert failed(file_checks(path, outline)) == []
    assert layout_problems(path, outline) == {}


@pytest.mark.parametrize("text, expected", [
    ("הכלי @tool כאן", ["@tool"]), ("סוף create_agent().", ["create_agent()"]),
    ("לולאה (ReAct) מוכנה", ["ReAct"]), ("קורס AI201", ["AI201"]), ("רק עברית 20-24", []),
    ("עם Deep Agents, ועוד", ["Deep Agents"]), ("עם thread_id. compile() רגיל", ["thread_id", "compile()"]),
    ("הקובץ /study_guide.md בתיקייה /skills/ כאן", ["/study_guide.md", "/skills/"]), ("קלט/output", ["output"]),
])
def test_english_gets_its_own_run(text, expected):
    parts = split_runs(text)
    assert "".join(p for p, _ in parts) == text
    assert [p for p, english in parts if english] == expected


def edit(path, change):
    prs = Presentation(path)
    change(prs)
    prs.save(path)


def shape(prs, slide, name):
    return next(s for s in prs.slides[slide].shapes if s.name == name)


@pytest.mark.parametrize("check_id, change", [
    ("in_bounds", lambda p: setattr(shape(p, 2, "body|bullets"), "left", Inches(9))),
    ("font_sizes", lambda p: setattr(shape(p, 2, "body|bullets").text_frame.paragraphs[0].runs[0].font, "size", Pt(9))),
    ("hebrew_rtl", lambda p: shape(p, 2, "body|bullets").text_frame.paragraphs[0]._p.pPr.set("rtl", "0")),
    ("code_ltr_mono", lambda p: setattr(shape(p, 3, "code|code").text_frame.paragraphs[0].runs[0].font, "name", "Arial")),
    ("text_fits", lambda p: setattr(shape(p, 4, "body|card-1.75-0"), "height", Inches(0.3))),
    ("no_overlap", lambda p: setattr(shape(p, 3, "body|explanation"), "top", Inches(3.4))),
    ("mixed_text_runs", lambda p: shape(p, 2, "title|title").text_frame.paragraphs[0].runs[0]._r.find(
        "{http://schemas.openxmlformats.org/drawingml/2006/main}t").__setattr__("text", "הכלי @tool")),
])
def test_layout_check_catches_damage(small_deck, check_id, change):
    path, outline = small_deck
    edit(path, change)
    assert check_id in layout_problems(path, outline)


def test_file_checks_catch_damage(small_deck):
    path, outline = small_deck

    def damage(prs):
        prs.slides[1].shapes.title.text_frame.text = "אחר"
        prs.slides[2].notes_slide.notes_text_frame.text = ""
        shape(prs, 3, "code|output").text_frame.text = ""
        ids = prs.slides._sldIdLst
        ids.remove(ids[-1])

    edit(path, damage)
    found = {k["id"] for k in failed(file_checks(path, outline))}
    assert found == {"file_slide_count", "titles_written", "notes_written", "content_written"}


def test_corrupt_file_is_reported(small_deck):
    path, outline = small_deck
    path.write_bytes(b"not a deck")
    assert [k["id"] for k in failed(file_checks(path, outline))] == ["reopens"]


def test_full_build(session, full):
    result = session.build(session.save_spec(full), "deck.pptx")
    assert result["status"] == "ok", result["failed_checks"]
    folder = session.folder / "round_0"
    assert result["slide_count"] == 20 == len(Presentation(folder / "deck.pptx").slides)
    assert json.loads((folder / "outline.json").read_text(encoding="utf-8")) == full
    assert json.loads((folder / "report.json").read_text(encoding="utf-8"))["status"] == "ok"


def test_repair_rounds_are_limited_and_separate(session, full, problems):
    code = next(s for s in full["slides"] if s["id"] == "l1-code")
    code["content"]["code"] += "  # " + "x" * 60
    path = session.save_spec(full)
    results = [session.build(path, "deck.pptx") for _ in range(4)]
    assert [r["status"] for r in results] == ["invalid_spec"] * 3 + ["repair_limit_reached"]
    assert "l1-code" in results[-1]["remaining_problems"][0]["problems"][0]
    assert sorted(p.name for p in session.folder.iterdir()) == ["round_0", "round_1", "round_2"]
    assert not list(session.folder.rglob("*.pptx"))
