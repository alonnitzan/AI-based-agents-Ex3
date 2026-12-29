"""The agent wiring, with a scripted stand-in for the model. No API key and no cost."""

import json
import re
import shutil
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from openai import RateLimitError

from deckgen import config as c
from deckgen.agent import cost, make_model, run_flow
from deckgen.failure_demos import run_demos
from deckgen.runlog import RunLog
from deckgen.schema import parse_outline
from deckgen.tool import BuildSession

SKILL = "/skills/four-levels-he-deck/SKILL.md"


class Scripted(BaseChatModel):
    """Plays back a fixed list of tool calls."""

    steps: list
    seen: dict = {}

    @property
    def _llm_type(self):
        return "scripted"

    def _get_ls_params(self, **kwargs):
        return {"ls_provider": "openai", "ls_model_name": "scripted"}

    def bind_tools(self, tools, **kwargs):
        self.seen["tools"] = sorted(t.name if hasattr(t, "name") else t["function"]["name"] for t in tools)
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.seen["system"] = str(messages[0].content)
        self.seen.setdefault("results", []).append(str(messages[-1].content))
        step = self.steps.pop(0) if self.steps else None
        message = AIMessage("done") if step is None else AIMessage("", tool_calls=[
            {"name": step[0], "args": step[1], "id": f"call-{len(self.steps)}"}])
        return ChatResult(generations=[ChatGeneration(message=message)])


@pytest.fixture
def area(tmp_path):
    workspace, output = tmp_path / "workspace", tmp_path / "output"
    shutil.copytree(c.WORKSPACE, workspace, ignore=shutil.ignore_patterns("runs"))
    (workspace / "runs" / "older").mkdir(parents=True)
    (workspace / "runs" / "older" / "outline.json").write_text("OLD OUTLINE")
    output.mkdir()
    return {"workspace": workspace, "output": output}


def write(spec):
    return ("write_file", {"file_path": "/runs/r1/outline.json", "content": json.dumps(spec, ensure_ascii=False)})


BUILD = ("build_deck", {"spec_path": "/runs/r1/outline.json", "output_name": "four-levels-he.pptx"})
READ = ("read_file", {"file_path": SKILL})


def test_full_flow(area, full):
    model = Scripted(steps=[READ, write(full), BUILD])
    summary = run_flow("r1", model, **area)
    assert summary["status"] == "ok", summary["remaining_problems"]
    assert summary["skill_file_read_in_full"] and summary["slide_count"] == 20
    log = [json.loads(x) for x in (area["output"] / "r1" / "run_log.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [e["tool"] for e in log if e["event"] == "tool_call"] == ["read_file", "write_file", "build_deck"]


def test_agent_has_no_shell_and_no_helper_agent(area):
    model = Scripted(steps=[])
    run_flow("r1", model, **area)
    assert not {"execute", "task"} & set(model.seen["tools"])
    assert {"read_file", "write_file", "edit_file", "write_todos", "validate_outline", "build_deck"} <= set(model.seen["tools"])


def test_skill_is_announced_but_not_pasted_into_the_prompt(area):
    model = Scripted(steps=[])
    run_flow("r1", model, **area)
    assert "four-levels-he-deck" in model.seen["system"]
    assert "l1-mechanism" not in model.seen["system"]


def test_skipping_the_skill_is_not_a_clean_success(area, full):
    summary = run_flow("r1", Scripted(steps=[write(full), BUILD]), **area)
    assert summary["status"] == "ok_with_warnings" and not summary["skill_file_read_in_full"]


def test_agent_cannot_write_elsewhere_or_read_older_runs(area):
    model = Scripted(steps=[
        ("write_file", {"file_path": "/sources2.json", "content": "x"}),
        ("edit_file", {"file_path": SKILL, "old_string": "name", "new_string": "x"}),
        ("read_file", {"file_path": "/runs/older/outline.json"}),
        ("write_file", {"file_path": "/../escape.txt", "content": "x"}),
    ])
    run_flow("r1", model, **area)
    assert not (area["workspace"] / "sources2.json").exists()
    assert (area["workspace"] / SKILL.lstrip("/")).read_text(encoding="utf-8") == c.SKILL_FILE.read_text(encoding="utf-8")
    assert not list(area["workspace"].parent.rglob("escape.txt"))
    assert not any("OLD OUTLINE" in r for r in model.seen["results"])


def test_failed_build_is_repaired_and_reported(area, full):
    bad = json.loads(json.dumps(full))
    bad["slides"][1]["notes"] = "קצר"
    good_note = full["slides"][1]["notes"]
    fix = ("replace_slide", {"spec_path": "/runs/r1/outline.json", "slide": {**bad["slides"][1], "notes": good_note}})
    # None means that the model stops, so the control loop has to send it back.
    summary = run_flow("r1", Scripted(steps=[READ, write(bad), BUILD, None, fix, BUILD]), **area)
    assert summary["status"] == "ok" and summary["chosen_round"] == 1
    assert [r["failed"] for r in summary["rounds"]] == [["notes"], []]
    assert summary["rounds"][1]["changes_since_previous_round"] == ["goals: changed notes"]


def test_never_ending_failure_stops_with_the_problems(area, full):
    full["slides"][1]["notes"] = "קצר"
    summary = run_flow("r1", Scripted(steps=[READ, write(full)] + [BUILD] * 10), **area)
    assert summary["status"] == "failed" and len(summary["rounds"]) == 3
    assert any("goals" in p for p in summary["remaining_problems"])


def test_model_call_limit(area):
    summary = run_flow("r1", Scripted(steps=[READ] * 50), max_calls=5, **area)
    assert summary["status"] == "failed" and summary["usage"]["agent"]["calls"] == 5
    assert any("5 model calls" in p for p in summary["remaining_problems"])


def test_three_deliberate_failures(full):
    missing, path, layout = run_demos(full)
    assert missing["status"] == "invalid_spec" and "level 3 is missing" in str(missing["detected"])
    assert path["status"] == "rejected_path" and path["deck_files_created"] == []
    assert layout["status"] == "checks_failed" and "text_fits" in str(layout["detected"])
    assert {d["status_after_fix"] for d in (missing, path, layout)} == {"ok"}


def test_contract_examples_match_the_schema():
    text = (c.SKILL_FILE.parent / "references" / "outline-contract.md").read_text(encoding="utf-8")
    contents = json.loads(re.findall(r"```json\n(.*?)```", text, re.S)[1])
    slides = [dict(id=f"s-{kind}", title="t", level="1", type=kind, notes="n", source_ids=["lab1"], content=content)
              for kind, content in contents.items()]
    outline, problems = parse_outline({"deck_title": "t", "language": "he", "slides": slides})
    assert problems == [] and len(outline.slides) == 7


def test_skill_files_fit_in_one_read():
    for path in c.SKILL_FILE.parent.rglob("*.md"):
        assert len(path.read_text(encoding="utf-8").splitlines()) <= 100, path.name


@pytest.mark.parametrize("name, url", [(c.DEFAULT_MODEL, None), ("z-ai/glm-5.3:free", c.OPENROUTER_URL)])
def test_real_model_class_gets_the_same_tool_limits(area, name, url):
    from langchain_openai import ChatOpenAI

    seen = {}

    class Offline(ChatOpenAI):
        def _generate(self, messages, stop=None, run_manager=None, **kwargs):
            seen["tools"] = {t["function"]["name"] for t in kwargs["tools"]}
            return ChatResult(generations=[ChatGeneration(message=AIMessage("done"))])

    run_flow("r1", Offline(model=name, api_key="not-a-key", base_url=url), **area)
    assert "build_deck" in seen["tools"] and not {"execute", "task"} & seen["tools"]


def test_replace_slide_is_limited(area, full):
    session = BuildSession("r1", **area)
    mine = area["workspace"] / "runs" / "r1" / "outline.json"
    mine.parent.mkdir()
    mine.write_text(json.dumps(full), encoding="utf-8")
    slide = full["slides"][1]
    path = "/runs/r1/outline.json"
    assert session.replace("/runs/older/outline.json", slide)["status"] == "rejected_path"
    assert session.replace("/sources.json", slide)["status"] == "rejected_path"
    assert session.replace(path, {**slide, "id": "unknown"})["status"] == "not_replaced"
    assert "title" in session.replace(path, {**slide, "title": "x" * 90})["error"]
    assert json.loads(mine.read_text(encoding="utf-8")) == full
    assert session.replace(path, {**slide, "title": "חדש"})["status"] == "replaced"
    assert json.loads(mine.read_text(encoding="utf-8"))["slides"][1]["title"] == "חדש"


def test_simultaneous_replacements_keep_the_file_valid(area, full):
    session = BuildSession("r1", **area)
    mine = area["workspace"] / "runs" / "r1" / "outline.json"
    mine.parent.mkdir()
    mine.write_text(json.dumps(full), encoding="utf-8")
    changed = [{**s, "title": f"כותרת {i}"} for i, s in enumerate(full["slides"])]
    with ThreadPoolExecutor(max_workers=10) as pool:
        results = list(pool.map(lambda s: session.replace("/runs/r1/outline.json", s), changed))
    assert {r["status"] for r in results} == {"replaced"}
    assert json.loads(mine.read_text(encoding="utf-8"))["slides"] == changed


def test_long_code_line_is_quoted_in_the_error(area, full):
    slide = next(s for s in full["slides"] if s["id"] == "l1-code")
    slide["content"]["code"] += "\nvalue = 1 + " + "2 + " * 20 + "3"
    _, problems = parse_outline(full)
    assert "value = 1 + 2" in problems[0]


@pytest.mark.parametrize("name, key, host", [
    ("z-ai/glm-5.3:free", "OPENROUTER_API_KEY", "openrouter.ai"), ("gpt-5.4-mini", "OPENAI_API_KEY", "None")])
def test_model_name_selects_the_service_and_its_key(monkeypatch, name, key, host):
    monkeypatch.setattr("deckgen.agent.load_dotenv", lambda path: None)
    for other in ("OPENROUTER_API_KEY", "OPENAI_API_KEY", "OPENAI_API_BASE", "OPENAI_BASE_URL"):
        monkeypatch.delenv(other, raising=False)
    monkeypatch.setenv("DECK_MODEL", name)
    with pytest.raises(SystemExit, match=key):
        make_model()
    monkeypatch.setenv(key, "not-a-key")
    model = make_model()
    assert model.model_name == name and host in str(model.openai_api_base)
    assert (model.rate_limiter is not None) == name.endswith(":free")


def test_cost():
    usage = {"agent": {"input": 1_000_000, "cached": 500_000, "output": 100_000}}
    assert cost(usage, "openai/gpt-5.6-luna") == 0.23
    assert cost(usage, "z-ai/glm-5.3:free") == 0 and cost(usage, "unknown") is None


@pytest.mark.parametrize("message, tries", [("temporarily rate-limited upstream", 9), ("insufficient_quota", 1), ("free-models-per-day", 1)])
def test_waits_only_while_the_service_is_busy(tmp_path, monkeypatch, message, tries):
    monkeypatch.setattr("deckgen.runlog.time.sleep", lambda seconds: None)
    response = httpx.Response(429, request=httpx.Request("POST", "https://example.com"))
    calls = []

    def busy():
        calls.append(1)
        raise RateLimitError(message, response=response, body=None)

    with pytest.raises(RateLimitError):
        RunLog(tmp_path / "log.jsonl", tmp_path).patiently(busy)
    assert len(calls) == tries


def test_reviewer_feedback_uses_a_repair_round(area, full, monkeypatch):
    """The advice reaches the agent, with at most two reviews and three rounds."""
    advice = [{"slide_id": "goals", "severity": "minor", "problem": "p", "suggestion": "s"}]
    seen = []
    monkeypatch.setattr("deckgen.agent.review", lambda model, spec, log: seen.append(spec) or advice)
    fix = ("replace_slide", {"spec_path": "/runs/r1/outline.json", "slide": {**full["slides"][1], "title": "כותרת חדשה"}})
    steps = [READ, write(full), BUILD, None, fix, BUILD, None, BUILD, None]
    summary = run_flow("r1", Scripted(steps=steps), reviewer=object(), **area)
    assert summary["status"] == "ok" and len(seen) == 2 and len(summary["rounds"]) == 3
    assert seen[1]["slides"][1]["title"] == "כותרת חדשה"
    assert summary["last_review_was_repaired"] and summary["review_status"] == "completed"


def test_failed_review_is_reported(area, full, monkeypatch):
    def broken(model, spec, log):
        raise ValueError("unreadable answer")

    monkeypatch.setattr("deckgen.agent.review", broken)
    summary = run_flow("r1", Scripted(steps=[READ, write(full), BUILD]), reviewer=object(), **area)
    assert summary["status"] == "ok" and summary["review_status"] == "failed"


def test_builder_crash_is_a_failed_round(area, full, monkeypatch):
    def crash(outline, sources, path):
        raise RuntimeError("disk full")

    monkeypatch.setattr("deckgen.tool.build_presentation", crash)
    summary = run_flow("r1", Scripted(steps=[READ, write(full), BUILD, BUILD, BUILD]), **area)
    assert summary["status"] == "failed" and len(summary["rounds"]) == 3
    assert any("disk full" in p for p in summary["remaining_problems"])
