"""Schema, coverage and integrity checks. Nothing is built here."""

import pytest

from deckgen.checks import coverage_checks, failed, integrity_checks
from deckgen.examples import screen
from deckgen.schema import parse_outline


def problems_of(spec, sources):
    outline, errors = parse_outline(spec)
    if errors:
        return {"schema": " ".join(errors)}
    return {k["id"]: " ".join(k["problems"]) for k in failed(coverage_checks(outline) + integrity_checks(outline, sources))}


def by_id(spec, slide_id):
    return next(s for s in spec["slides"] if s["id"] == slide_id)


def test_good_outline_passes(full, sources):
    assert problems_of(full, sources) == {}


def test_missing_level_is_named(full, sources):
    full["slides"] = [s for s in full["slides"] if s["level"] != "3"]
    found = problems_of(full, sources)
    assert "level 3 is missing" in found["levels"]
    assert "17 slides" in found["slide_count"]


def test_too_few_content_slides(full, sources):
    full["slides"] = [s for s in full["slides"] if s["id"] != "l2-result"]
    assert "level 2 has 2 content slides" in problems_of(full, sources)["levels"]


def test_levels_out_of_order(full, sources):
    ones = [s for s in full["slides"] if s["level"] == "1"]
    full["slides"] = [s for s in full["slides"] if s["level"] != "1"] + ones
    assert "order" in problems_of(full, sources)["levels"]


def test_level_2_needs_routing(full, sources):
    content = by_id(full, "l2-code")["content"]
    content["code"] = content["code"].replace("add_conditional_edges", "add_edge")
    assert "add_conditional_edges" in problems_of(full, sources)["level_api"]


def test_api_lines_must_be_code(full, sources):
    by_id(full, "goals")["content"]["api"] = ["a skill is a folder"]
    assert "not Python" in problems_of(full, sources)["code_syntax"]
    by_id(full, "goals")["content"]["api"] = ["@tool", "bound = llm.bind_tools([find_course])"]
    assert "code_syntax" not in problems_of(full, sources)


def test_ignored_bind_tools_result(full, sources):
    by_id(full, "l1-explain")["content"]["api"] = ["llm.bind_tools([find_course])", "llm.invoke(messages)"]
    assert "l1-explain" in problems_of(full, sources)["bind_tools_used"]


def test_numbered_flow_label(full, sources):
    by_id(full, "flow")["content"]["nodes"][0]["label"] = "1 brief.md"
    assert "1 brief.md" in problems_of(full, sources)["step_labels"]


def test_duplicate_id(full, sources):
    by_id(full, "goals")["id"] = "choice"
    assert "choice" in problems_of(full, sources)["unique_ids"]


@pytest.mark.parametrize("notes", ["", "קצר מדי", "מילה " * 80, "word " * 30])
def test_bad_notes(full, sources, notes):
    by_id(full, "goals")["notes"] = notes
    assert "goals" in problems_of(full, sources)["notes"]


@pytest.mark.parametrize("ids", [[], ["made_up"]])
def test_bad_sources(full, sources, ids):
    by_id(full, "goals")["source_ids"] = ids
    assert "goals" in problems_of(full, sources)["sources"]


def test_leftover_placeholder(full, sources):
    by_id(full, "l1-result")["content"]["result"] = "TODO להשלים"
    assert "TODO" in problems_of(full, sources)["no_placeholders"]


def test_syntax_error(full, sources):
    by_id(full, "l3-code")["content"]["code"] = "agent = create_agent("
    assert "syntax error" in problems_of(full, sources)["code_syntax"]


def test_dependency_must_be_earlier(full, sources):
    by_id(full, "l1-code")["content"]["depends_on"] = ["l2-code"]
    assert "l2-code" in problems_of(full, sources)["code_dependencies"]


@pytest.mark.parametrize("field, value", [
    ("code", "x = 1  # " + "a" * 80), ("code", "\n".join(["x = 1"] * 22)), ("code", "x = 'שלום'"),
    ("expected_output", "a" * 60), ("output_kind", "guess"),
])
def test_schema_rejects_bad_code_slide(full, sources, field, value):
    by_id(full, "l1-code")["content"][field] = value
    found = problems_of(full, sources)["schema"]
    assert "l1-code" in found and field in found


def test_schema_rejects_missing_limitation(full, sources):
    del by_id(full, "l4-result")["content"]["limitation"]
    assert "limitation" in problems_of(full, sources)["schema"]


@pytest.mark.parametrize("code", ["import os", "import subprocess", "eval('1')", "__import__('os')", "().__class__", "from . import x"])
def test_unsafe_code_is_screened(code):
    assert screen(code)
