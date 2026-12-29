"""Run log: which tool ran, on which path, and with what result.

Prompts, file contents and API keys are not logged. For each file read, the log
records whether the agent received the whole file.
"""

import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path

from langchain.agents.middleware import AgentMiddleware
from openai import RateLimitError

from . import config as c

SECRET = re.compile(r"(sk-[A-Za-z0-9_-]{8,}|lsv2_[A-Za-z0-9_]{8,})")
LINE_NUMBER = re.compile(r"^\s*\d+(?:\.\d+)?\t", re.MULTILINE)


def sanitize(text: str, limit: int = 300) -> str:
    home = str(Path.home())
    text = text.replace(home, "~").replace(home.replace("\\", "/"), "~")
    return SECRET.sub("[removed]", text)[:limit]


def squash(text: str) -> str:
    return re.sub(r"\s+", "", text)


class RunLog(AgentMiddleware):
    """Middleware that appends one JSON line per model call and per tool call."""

    def __init__(self, path: Path, workspace: Path):
        super().__init__()
        self.path, self.workspace = path, workspace
        self.start = time.monotonic()
        self.events: list[dict] = []
        self.waits = list(c.BUSY_WAITS_S)
        self.usage = {"agent": self._zero(), "evaluator": self._zero()}
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("", encoding="utf-8")

    @staticmethod
    def _zero():
        return {"calls": 0, "input": 0, "cached": 0, "output": 0}

    def add(self, event: str, **data) -> None:
        entry = {"n": len(self.events) + 1, "time_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                 "elapsed_s": round(time.monotonic() - self.start, 1), "event": event, **data}
        self.events.append(entry)
        with self.path.open("a", encoding="utf-8", newline="\n") as file:
            file.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def count(self, who: str, message, seconds: float) -> None:
        usage = getattr(message, "usage_metadata", None) or {}
        total = self.usage[who]
        row = {"input": usage.get("input_tokens", 0), "output": usage.get("output_tokens", 0),
               "cached": (usage.get("input_token_details") or {}).get("cache_read", 0) or 0}
        total["calls"] += 1
        for key, value in row.items():
            total[key] += value
        self.add(f"{who}_model_call", call=total["calls"], seconds=round(seconds, 1), tokens=row,
                 requested_tools=[call["name"] for call in getattr(message, "tool_calls", None) or []])

    def patiently(self, call):
        """Retry while the service is busy. Do not retry when the credit or the daily limit has run out."""
        while True:
            try:
                return call()
            except RateLimitError as error:
                text = str(error).lower()
                final = any(word in text for word in ("insufficient_quota", "credit", "per-day", "per day"))
                if final or not self.waits:
                    raise
                wait = self.waits.pop(0)
                self.add("service_busy", waiting_s=wait)
                time.sleep(wait)

    def wrap_model_call(self, request, handler):
        begin = time.monotonic()
        response = self.patiently(lambda: handler(request))
        self.count("agent", response.result[-1], time.monotonic() - begin)
        return response

    def wrap_tool_call(self, request, handler):
        call = request.tool_call
        result = handler(request)
        text = result.content if isinstance(getattr(result, "content", None), str) else ""
        self.add("tool_call", tool=call["name"], **self._describe(call["name"], call["args"], text))
        return result

    def _describe(self, name: str, args: dict, text: str) -> dict:
        path = args.get("file_path") or args.get("path") or args.get("spec_path")
        data = {"path": sanitize(str(path))} if path else {}
        if name == "read_file":
            disk = self._disk(str(path))
            got = squash(LINE_NUMBER.sub("", text))
            data["received_chars"] = len(text)
            data["matches_whole_file_on_disk"] = bool(disk) and squash(disk) in got
            if not got or text.startswith("Error"):
                data["result"] = sanitize(text)
        elif name == "write_file":
            data |= {"written_chars": len(args.get("content", "")), "result": sanitize(text)}
        elif name == "edit_file":
            data |= {"replaced_chars": len(args.get("old_string", "")), "new_chars": len(args.get("new_string", "")),
                     "result": sanitize(text)}
        elif name in ("validate_outline", "build_deck", "replace_slide"):
            if "output_name" in args:
                data["output_name"] = sanitize(str(args["output_name"]))
            try:
                result = json.loads(text)
                data |= {k: result[k] for k in ("status", "path", "slide_count", "round", "checks_run", "slide_id") if k in result}
                if "error" in result:
                    data["error"] = sanitize(str(result["error"]))
                if "failed_checks" in result:
                    data["failed_checks"] = [k["id"] for k in result["failed_checks"]]
            except ValueError:
                data["result"] = sanitize(text)
        else:
            data["result"] = sanitize(text, 120)
        return data

    def _disk(self, virtual: str) -> str:
        try:
            path = (self.workspace / virtual.lstrip("/")).resolve()
            return path.read_text(encoding="utf-8") if path.is_relative_to(self.workspace.resolve()) else ""
        except (OSError, UnicodeDecodeError):
            return ""

    def read_fully(self, path: Path) -> bool:
        """True only if a read_file call returned the complete file."""
        virtual = "/" + path.resolve().relative_to(self.workspace.resolve()).as_posix()
        return any(e.get("tool") == "read_file" and e.get("path") == virtual and e["matches_whole_file_on_disk"]
                   for e in self.events)
