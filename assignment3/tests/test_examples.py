"""Run the local examples for real and compare their output."""

from deckgen.checks import example_checks
from deckgen.examples import run
from deckgen.schema import parse_outline


def outcome(spec):
    outline, errors = parse_outline(spec)
    assert not errors
    return {k["id"]: " ".join(k["problems"]) for k in example_checks(outline)[0]}


def content(spec, slide_id):
    return next(s for s in spec["slides"] if s["id"] == slide_id)["content"]


def test_measured_examples_really_run(full):
    assert outcome(full) == {"output_labels": "", "examples_run": "", "model_examples_start": ""}


def test_wrong_output_is_caught_and_real_output_reported(full):
    content(full, "l1-code")["expected_output"] = "[]"
    assert '["AI101"]' in outcome(full)["examples_run"]


def test_local_example_may_not_be_called_illustrative(full):
    content(full, "l1-code")["output_kind"] = "illustrative"
    assert "l1-code" in outcome(full)["output_labels"]


def test_model_example_may_not_be_called_measured(full):
    content(full, "l3-code")["output_kind"] = "measured"
    assert "l3-code" in outcome(full)["output_labels"]


def test_broken_model_example_is_caught(full):
    code = content(full, "l3-code")
    code["code"] = code["code"].replace("system_prompt=", "sytem_prompt=")
    assert "sytem_prompt" in outcome(full)["model_examples_start"]


def test_model_example_stops_at_the_first_model_call():
    code = "from langchain_openai import ChatOpenAI\nprint('before')\nChatOpenAI(model='m').invoke('hi')\nprint('after')"
    assert run(code, stop_at_model=True) == {"ok": True, "output": "before", "error": ""}


def test_api_keys_do_not_reach_examples(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-value")
    result = run("import os\nprint('OPENAI_API_KEY' in os.environ)")
    assert result["output"] == "False"


def test_crash_is_reported():
    result = run("raise ValueError('boom')")
    assert not result["ok"] and "boom" in result["error"]
