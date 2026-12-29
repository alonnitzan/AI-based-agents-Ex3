"""The Deep Agent, its limits, and the control loop.

    python -m deckgen.agent --yes      runs the full flow (calls an online model)
"""

import argparse
import json
import os
import shutil
import time
from datetime import datetime
from pathlib import Path
from typing import Literal

from deepagents import (
    FilesystemPermission, GeneralPurposeSubagentProfile, HarnessProfile, create_deep_agent, register_harness_profile,
)
from deepagents.backends import FilesystemBackend
from dotenv import load_dotenv
from langchain.agents.middleware import ModelCallLimitMiddleware
from langchain_core.rate_limiters import InMemoryRateLimiter
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import MemorySaver
from pydantic import BaseModel, Field

from . import config as c
from .runlog import RunLog, sanitize
from .tool import BuildSession, write_json

SYSTEM_PROMPT = """You create teaching decks from a brief.
Find the skill that fits the task, read its SKILL.md in full before anything else, and follow it.
Plan with your todo tool. Work only with your file tools, validate_outline, replace_slide and build_deck.
Write files only in the run folder you are given. Report the final status honestly."""

REVIEW_PROMPT = """You review the content of a Hebrew teaching deck about the four LangChain levels.
Report only real problems: a technical error, a claim the reference notes contradict, a code example that
does not match its explanation, a Hebrew spelling or grammar mistake, or a level presented as always better.
Check every line of code, including the short "api" lines, as if you were going to run it. Do not report style preferences, layout, or anything that is already correct.
Use severity "major" only when a student would learn something false or could not follow the slide.
You cannot see the rendered slides, so do not comment on them. An empty list is a good answer."""


class Finding(BaseModel):
    slide_id: str
    severity: Literal["major", "minor"]
    problem: str = Field(description="What is wrong, in one sentence")
    suggestion: str = Field(description="A concrete fix, in one sentence")


class Review(BaseModel):
    findings: list[Finding]


def permissions(run_id: str) -> list[FilesystemPermission]:
    """The agent writes only in its own run folder, and cannot copy an earlier run."""
    mine = [f"/runs/{run_id}", f"/runs/{run_id}/**"]
    return [
        FilesystemPermission(operations=["read", "write"], paths=mine),
        FilesystemPermission(operations=["read", "write"], paths=["/runs/**"], mode="deny"),
        FilesystemPermission(operations=["write"], paths=["/**"], mode="deny"),
    ]


def make_agent(model, session: BuildSession, log: RunLog, run_id: str, max_calls: int = c.MAX_MODEL_CALLS):
    # Turn off the shell tool and the default sub-agent. Its calls would not count towards the limit.
    register_harness_profile("openai", HarnessProfile(
        excluded_tools=frozenset({"execute"}),
        general_purpose_subagent=GeneralPurposeSubagentProfile(enabled=False),
    ))
    return create_deep_agent(
        model=model,
        tools=session.tools(),
        system_prompt=SYSTEM_PROMPT,
        backend=FilesystemBackend(root_dir=session.workspace, virtual_mode=True),
        skills=["/skills/"],
        permissions=permissions(run_id),
        middleware=[ModelCallLimitMiddleware(thread_limit=max_calls, exit_behavior="end"), log],
        checkpointer=MemorySaver(),
    )


def review(model, outline: dict, log: RunLog) -> list[dict]:
    """Get content feedback from a separate model call. It does not affect the pass or fail status."""
    notes = (c.SKILL_FILE.parent / "references" / "api-notes.md").read_text(encoding="utf-8")
    begin = time.monotonic()
    answer = log.patiently(lambda: model.with_structured_output(Review, include_raw=True).invoke([
        {"role": "system", "content": REVIEW_PROMPT},
        {"role": "user", "content": f"Reference notes:\n{notes}\n\nDeck outline:\n{json.dumps(outline, ensure_ascii=False)}"},
    ]))
    log.count("evaluator", answer["raw"], time.monotonic() - begin)
    if answer["parsed"] is None:
        raise ValueError("the reviewer returned an unreadable answer")
    return [f.model_dump() for f in answer["parsed"].findings]


def cost(usage: dict, model_name: str) -> float | None:
    """Estimated cost in USD, or None when the price of this model is unknown."""
    price = c.PRICES.get(model_name)
    if price is None:
        return None
    rows = usage.values()
    return round(sum((u["input"] - u["cached"]) * price["input"] + u["cached"] * price["cached"]
                     + u["output"] * price["output"] for u in rows) / 1e6, 4)


def run_flow(run_id: str, model, reviewer=None, *, workspace: Path = c.WORKSPACE, output: Path = c.OUTPUT,
             sources: dict | None = None, max_calls: int = c.MAX_MODEL_CALLS) -> dict:
    """Run brief -> outline -> checks -> build -> limited repair -> review, and return a summary."""
    session = BuildSession(run_id, workspace, output, sources)
    if session.folder.exists() or (workspace / "runs" / run_id).exists():
        raise FileExistsError(f"run '{run_id}' already exists; choose a new run id")
    session.folder.mkdir(parents=True)
    log = RunLog(session.folder / "run_log.jsonl", workspace)
    model_name = str(getattr(model, "model_name", type(model).__name__))
    log.add("run_started", run_id=run_id, model=model_name,
            limits={"model_calls": max_calls, "repair_rounds": c.MAX_REPAIR_ROUNDS, "evaluator_calls": c.MAX_EVALUATOR_CALLS})
    agent = make_agent(model, session, log, run_id, max_calls)
    config = {"configurable": {"thread_id": run_id}, "recursion_limit": 400}
    errors, findings, sent = [], [], False
    review_status = "not run"

    def ask(message: str) -> None:
        try:
            agent.invoke({"messages": [{"role": "user", "content": message}]}, config)
        except Exception as error:
            errors.append(sanitize(f"{type(error).__name__}: {error}"))
            log.add("error", where="agent", message=errors[-1])

    def built_ok() -> bool:
        return bool(session.rounds) and session.rounds[-1]["status"] == "ok"

    def repairs_left() -> int:
        return c.MAX_REPAIR_ROUNDS + 1 - len(session.rounds)

    ask(f"Create the deck described in /brief.md. Your run folder is /runs/{run_id}/ and the spec file "
        f"must be /runs/{run_id}/outline.json. Finish only after build_deck returned a status.")

    # The agent may stop before the deck is ready, so send it back with the report.
    nudges = 0
    while not errors and not built_ok() and repairs_left() > 0 and nudges < c.MAX_REPAIR_ROUNDS + 1:
        nudges += 1
        last = session.rounds[-1]["failed_checks"] if session.rounds else (session.last_failed or "build_deck was never called")
        log.add("control_feedback", reason="deck is not ready", rounds_used=len(session.rounds))
        ask("The deck is not ready. Fix the spec, validate it and call build_deck again. Report:\n"
            + json.dumps(last, ensure_ascii=False)[:6000])

    reviews = 0
    while reviewer is not None and built_ok() and not errors and reviews < c.MAX_EVALUATOR_CALLS:
        reviews += 1
        try:
            findings = review(reviewer, session.last_spec, log)
        except Exception as error:
            findings = []
            review_status = "failed"
            log.add("error", where="evaluator", message=sanitize(f"{type(error).__name__}: {error}"))
            break
        review_status = "completed"
        write_json(session.folder / f"review_{reviews}.json", {"advisory_only": True, "findings": findings})
        major = sum(f["severity"] == "major" for f in findings)
        log.add("evaluator_feedback", major=major, minor=len(findings) - major)
        sent = False
        if not findings or repairs_left() <= 0:
            break
        before = len(session.rounds)
        ask("The deck passed the file checks. A content reviewer reported the problems below. Check each one "
            "against the skill's api-notes. Fix the real ones in the spec, ignore wrong ones, then validate and "
            "call build_deck once.\n" + json.dumps(findings, ensure_ascii=False))
        if len(session.rounds) == before:
            break
        sent = built_ok()

    good = [r for r in session.rounds if r["status"] == "ok"]
    # Use the newest round that passed every check.
    chosen = good[-1] if good else None
    skill_read = log.read_fully(workspace / c.SKILL_FILE.relative_to(c.WORKSPACE))
    problems = list(errors)
    if chosen is None:
        problems += [f"{k['id']}: {p}" for k in (session.rounds[-1]["failed_checks"] if session.rounds else session.last_failed)
                     for p in k["problems"]] or ["no deck was built"]
    if not skill_read:
        problems.append("the log does not show a full read of SKILL.md")
    if log.usage["agent"]["calls"] >= max_calls:
        problems.append(f"the limit of {max_calls} model calls was reached")
    summary = {
        "run_id": run_id, "model": model_name, "status": "ok" if chosen and not problems else ("ok_with_warnings" if chosen else "failed"),
        "chosen_round": chosen["round"] if chosen else None, "deck": chosen["path"] if chosen else None,
        "slide_count": chosen["slide_count"] if chosen else 0, "skill_file_read_in_full": skill_read,
        "remaining_problems": problems, "review_status": review_status,
        "last_review_findings": findings, "last_review_was_repaired": sent,
        "rounds": [{k: r[k] for k in ("round", "kind", "status", "changes_since_previous_round")}
                   | {"failed": [f["id"] for f in r["failed_checks"]]} for r in session.rounds],
        "usage": log.usage, "estimated_cost_usd": cost(log.usage, model_name),
        "elapsed_s": round(time.monotonic() - log.start, 1),
    }
    log.add("run_finished", status=summary["status"], chosen_round=summary["chosen_round"], problems=len(problems))
    write_json(session.folder / "summary.json", summary)
    return summary


def promote(summary: dict, final: Path = c.ROOT / "final") -> Path:
    """Copy the chosen round, unchanged, to final/."""
    if summary["chosen_round"] is None:
        raise ValueError("there is no successful round to promote")
    source = c.OUTPUT / summary["run_id"] / f"round_{summary['chosen_round']}"
    final.mkdir(exist_ok=True)
    shutil.copy(source / "outline.json", final / "outline.json")
    shutil.copy(source / "report.json", final / "report.json")
    shutil.copy(source / Path(summary["deck"]).name, final / "four-levels-he.pptx")
    write_json(final / "origin.json", {"run_id": summary["run_id"], "round": summary["chosen_round"]})
    return final


def make_model() -> ChatOpenAI:
    """A name with a provider, such as z-ai/glm-5.3:free, goes to OpenRouter. A plain name goes to OpenAI."""
    load_dotenv(c.ROOT / ".env")
    name = os.getenv("DECK_MODEL") or c.DEFAULT_MODEL
    through_openrouter = "/" in name
    key_name = "OPENROUTER_API_KEY" if through_openrouter else "OPENAI_API_KEY"
    key = os.getenv(key_name)
    if not key:
        raise SystemExit(f"{key_name} is missing. Copy .env.example to .env and fill it in.")
    options = {"base_url": c.OPENROUTER_URL} if through_openrouter else {}
    if name.endswith(":free"):
        options["rate_limiter"] = InMemoryRateLimiter(requests_per_second=c.FREE_MODEL_CALLS_PER_SECOND)
    return ChatOpenAI(model=name, api_key=key, timeout=c.MODEL_TIMEOUT_S, max_retries=4, **options)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the full agent flow. This calls an online model and may cost money.")
    parser.add_argument("--yes", action="store_true", help="confirm that you accept the cost")
    parser.add_argument("--run-id", default=datetime.now().strftime("run-%Y%m%d-%H%M%S"))
    args = parser.parse_args()
    if not args.yes:
        raise SystemExit("This calls an online model and may cost money. Add --yes to confirm.")
    model = make_model()
    print(json.dumps(run_flow(args.run_id, model, model), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
