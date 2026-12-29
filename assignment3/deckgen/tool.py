"""The agent's three custom tools, with their path rules and round limits."""

import json
import re
import threading
from datetime import datetime, timezone
from pathlib import Path

from langchain_core.tools import tool
from pydantic import TypeAdapter, ValidationError

from . import config as c
from .builder import build_presentation
from .checks import check, failed, file_checks, layout_checks, outline_checks
from .schema import Slide, parse_outline

OUTPUT_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,60}\.pptx")
RUN_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,60}")
MAX_SPEC_BYTES = 1_000_000


class PathRejected(ValueError):
    """The requested path is not allowed."""


def contained(path: Path, folder: Path) -> Path:
    """Resolve links and '..' first, and only then check the location."""
    resolved, root = path.resolve(), folder.resolve()
    if not resolved.is_relative_to(root):
        raise PathRejected(f"path is outside the allowed folder '{folder.name}'")
    return resolved


def resolve_spec(spec_path: str, workspace: Path) -> Path:
    """Map the agent's virtual path ('/runs/x/outline.json') into the workspace."""
    if "\\" in spec_path or ":" in spec_path or spec_path.startswith("//"):
        raise PathRejected("spec_path must be a workspace path such as /runs/<run>/outline.json")
    if ".." in spec_path.split("/"):
        raise PathRejected("spec_path must not contain '..'")
    resolved = contained(workspace / spec_path.lstrip("/"), workspace)
    if resolved.suffix != ".json" or not resolved.is_file():
        raise PathRejected(f"no JSON file at {spec_path}")
    if resolved.stat().st_size > MAX_SPEC_BYTES:
        raise PathRejected("the spec file is too large")
    return resolved


def resolve_output(output_name: str, folder: Path) -> Path:
    if not OUTPUT_NAME.fullmatch(output_name):
        raise PathRejected("output_name must be a bare filename such as deck.pptx, with no folders and no '..'")
    return contained(folder / output_name, folder)


def load_sources(path: Path = c.SOURCES) -> dict:
    return {s["id"]: s for s in json.loads(path.read_text(encoding="utf-8"))["sources"]}


def describe_changes(before: dict | None, after: dict) -> list[str]:
    """List what changed between two specs, slide by slide."""
    if before is None:
        return ["first build"]
    old = {s["id"]: s for s in before["slides"]}
    new = {s["id"]: s for s in after["slides"]}
    changes = [f"removed slide {i}" for i in old if i not in new] + [f"added slide {i}" for i in new if i not in old]
    for i in new:
        if i in old and old[i] != new[i]:
            fields = [k for k in new[i] if old[i].get(k) != new[i][k]]
            if "content" in fields:
                a, b = old[i]["content"], new[i]["content"]
                fields[fields.index("content")] = "content." + "/".join(k for k in {**a, **b} if a.get(k) != b.get(k))
            changes.append(f"{i}: changed {', '.join(fields)}")
    return changes or ["no change in the spec"]


def write_json(path: Path, data: object) -> None:
    """Write to a temporary file first, so that a reader never sees half a file."""
    draft = path.with_name(path.name + ".tmp")
    draft.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    draft.replace(path)


class BuildSession:
    """One run: counts rounds, keeps each round in its own folder, writes reports."""

    def __init__(self, run_id: str, workspace: Path = c.WORKSPACE, output: Path = c.OUTPUT, sources: dict | None = None):
        if not RUN_ID.fullmatch(run_id):
            raise PathRejected("run_id may contain only letters, digits, '-' and '_'")
        self.workspace = workspace
        self.folder = contained(output / run_id, output)
        self.sources = sources if sources is not None else load_sources()
        self.rounds: list[dict] = []
        self.last_spec: dict | None = None
        self.run_id = run_id
        self.last_failed: list[dict] = []
        self.lock = threading.RLock()  # the agent can call several tools in parallel

    def _read(self, spec_path: str):
        """Return (raw data, outline, checks). The spec is read exactly once."""
        path = resolve_spec(spec_path, self.workspace)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (ValueError, UnicodeDecodeError) as error:
            return None, None, [check("schema", "schema", [f"invalid JSON: {error}"])]
        outline, problems = parse_outline(data)
        checks = [check("schema", "schema", problems)]
        if outline is not None:
            checks += outline_checks(outline, self.sources)[0]
        return data, outline, checks

    def validate(self, spec_path: str) -> dict:
        """Check the spec without building anything."""
        try:
            with self.lock:
                _, outline, checks = self._read(spec_path)
        except PathRejected as error:
            return {"status": "rejected_path", "error": str(error)}
        bad = self.last_failed = failed(checks)
        return {"status": "invalid" if bad else "valid", "slide_count": len(outline.slides) if outline else 0,
                "checks_run": len(checks), "failed_checks": bad}

    def replace(self, spec_path: str, slide: dict) -> dict:
        """Replace one slide, matched by id, in this run's own outline."""
        with self.lock:
            return self._replace(spec_path, slide)

    def _replace(self, spec_path: str, slide: dict) -> dict:
        try:
            path = contained(resolve_spec(spec_path, self.workspace), self.workspace / "runs" / self.run_id)
        except PathRejected as error:
            return {"status": "rejected_path", "error": str(error)}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            ids = [s["id"] for s in data["slides"]]
            position = ids.index(slide.get("id"))
        except (ValueError, KeyError, TypeError) as error:
            return {"status": "not_replaced", "error": f"invalid JSON or no slide with this id: {error}"}
        try:
            TypeAdapter(Slide).validate_python(slide)
        except ValidationError as error:
            return {"status": "not_replaced", "error": "; ".join(
                ".".join(str(p) for p in e["loc"][1:]) + ": " + e["msg"] for e in error.errors(include_url=False, include_input=False))}
        data["slides"][position] = slide
        write_json(path, data)
        return {"status": "replaced", "slide_id": slide["id"]}

    def build(self, spec_path: str, output_name: str) -> dict:
        """Validate, build one deck, save once, reopen and check it."""
        with self.lock:
            return self._build(spec_path, output_name)

    def _build(self, spec_path: str, output_name: str) -> dict:
        if len(self.rounds) > c.MAX_REPAIR_ROUNDS:
            last = self.rounds[-1]
            return {"status": "repair_limit_reached", "path": None, "slide_count": 0,
                    "remaining_problems": last["failed_checks"]}
        round_no = len(self.rounds)
        folder = self.folder / f"round_{round_no}"
        try:
            target = resolve_output(output_name, folder)
            data, outline, checks = self._read(spec_path)
        except PathRejected as error:
            return {"status": "rejected_path", "path": None, "slide_count": 0, "error": str(error)}

        folder.mkdir(parents=True, exist_ok=False)
        if data is not None:
            write_json(folder / "outline.json", data)
        path, count = None, 0
        if outline is not None and not failed(checks):
            path = target.relative_to(self.folder.parent.parent).as_posix()
            try:
                build_presentation(outline, self.sources, target)
            except Exception as error:
                checks.append(check("build", "file", [f"{type(error).__name__}: {error}"]))
            else:
                checks += file_checks(target, outline)
                if checks[-1]["id"] != "reopens":
                    checks += layout_checks(target, [s.id for s in outline.slides])
                    count = 0 if any(k["id"] == "file_slide_count" for k in failed(checks)) else len(outline.slides)
        bad = failed(checks)
        status = "ok" if not bad else ("invalid_spec" if path is None else "checks_failed")
        report = {
            "round": round_no, "kind": "first build" if round_no == 0 else f"repair {round_no}",
            "time_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "status": status, "path": path, "slide_count": count,
            "changes_since_previous_round": describe_changes(self.last_spec, data) if outline is not None else ["spec could not be parsed"],
            "previously_failed": [k["id"] for k in self.rounds[-1]["failed_checks"]] if self.rounds else [],
            "failed_checks": bad, "all_checks": checks,
        }
        write_json(folder / "report.json", report)
        self.rounds.append(report)
        if outline is not None:
            self.last_spec = data
        return {"status": status, "path": path, "slide_count": count, "round": round_no,
                "repairs_left": c.MAX_REPAIR_ROUNDS - round_no, "checks_run": len(checks), "failed_checks": bad}

    def tools(self) -> list:
        @tool
        def validate_outline(spec_path: str) -> dict:
            """Check an outline JSON file before building: schema, coverage, sources, notes and code.

            Runs the examples marked "measured" and reports their real output. Builds nothing.
            spec_path is a workspace path such as /runs/<run>/outline.json.
            """
            return self.validate(spec_path)

        @tool
        def build_deck(spec_path: str, output_name: str) -> dict:
            """Build one complete deck from a JSON spec, then reopen the file and check it.

            spec_path is a workspace path such as /runs/<run>/outline.json.
            output_name is a bare filename such as deck.pptx.
            Returns status, path, slide_count and the failed checks. Only status "ok" means success.
            """
            return self.build(spec_path, output_name)

        @tool
        def replace_slide(spec_path: str, slide: dict) -> dict:
            """Replace one whole slide in the outline of this run. Use it for every correction.

            slide is the complete corrected slide: id, title, level, type, content, notes, source_ids.
            The slide with the same id is replaced. It is refused if it breaks the contract.
            """
            return self.replace(spec_path, slide)

        return [validate_outline, replace_slide, build_deck]
