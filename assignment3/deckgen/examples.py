"""Check example code and run it.

Examples that need no model run to the end. The others run up to their first model call.

The model writes this code, so it is screened and then run in a separate process
with a temporary folder, a time limit and no API keys. This is not a security
sandbox.
"""

import ast
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import config as c
from .schema import CodeSlide, Outline


def screen(code: str) -> list[str]:
    """Return syntax errors and anything the example is not allowed to use."""
    try:
        tree = ast.parse(code)
    except SyntaxError as error:
        return [f"syntax error on line {error.lineno}: {error.msg}"]
    problems = []
    for node in ast.walk(tree):
        modules = []
        if isinstance(node, ast.Import):
            modules = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            modules = [node.module or "(relative import)"]
        problems += [f"import not allowed: {m}" for m in modules if m.split(".")[0] not in c.ALLOWED_IMPORTS]
        if isinstance(node, ast.Name) and node.id in c.FORBIDDEN_NAMES:
            problems.append(f"name not allowed: {node.id}")
        if isinstance(node, ast.Attribute) and node.attr.startswith("__"):
            problems.append(f"attribute not allowed: {node.attr}")
    return problems


def unused_bindings(code: str) -> list[str]:
    """bind_tools returns a new model. Report calls that ignore the returned value."""
    return [f"line {node.lineno}: the result of bind_tools is not used" for node in ast.walk(ast.parse(code))
            if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call)
            and isinstance(node.value.func, ast.Attribute) and node.value.func.attr == "bind_tools"]


def full_chain(outline: Outline, slide: CodeSlide) -> list[str]:
    """Return the code of every earlier slide this one depends on, in deck order."""
    by_id = {s.id: s for s in outline.slides if isinstance(s, CodeSlide)}
    needed, queue = set(), list(slide.content.depends_on)
    while queue:
        current = queue.pop()
        if current in by_id and current not in needed and current != slide.id:
            needed.add(current)
            queue += by_id[current].content.depends_on
    return [s.content.code for s in outline.slides if s.id in needed]


def needs_model(code: str) -> bool:
    names = set()
    for node in ast.walk(ast.parse(code)):
        if isinstance(node, ast.Name):
            names.add(node.id)
        elif isinstance(node, ast.Attribute):
            names.add(node.attr)
    return bool(names & c.NEEDS_MODEL_NAMES)


# Replaces the model call, so that nothing is sent and nothing is paid.
STOP_AT_MODEL = """
from langchain_core.language_models.chat_models import BaseChatModel as _Model
class _ModelCalled(BaseException):
    pass
def _stop(*args, **kwargs):
    raise _ModelCalled
_Model.invoke = _Model.stream = _stop
"""


def run(code: str, earlier: list[str] = (), stop_at_model: bool = False) -> dict:
    """Run code after its earlier parts, and capture only its own output."""
    script = "import contextlib as _c, io as _io\n_ns = {'__name__': '__main__'}\n"
    script += STOP_AT_MODEL if stop_at_model else "class _ModelCalled(BaseException):\n    pass\n"
    for part in earlier:
        script += f"with _c.redirect_stdout(_io.StringIO()), _c.suppress(_ModelCalled):\n    exec({part!r}, _ns)\n"
    script += f"with _c.suppress(_ModelCalled):\n    exec({code!r}, _ns)\n"
    keep = ("SYSTEMROOT", "PATH", "TEMP", "TMP", "HOME", "USERPROFILE")
    env = {k: os.environ[k] for k in keep if k in os.environ}
    env["LANGSMITH_TRACING"] = "false"
    if stop_at_model:
        env["OPENAI_API_KEY"] = "not-a-key"
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        shutil.copy(c.CATALOG, Path(folder) / "catalog.json")
        (Path(folder) / "example_main.py").write_text(script, encoding="utf-8")
        try:
            done = subprocess.run(
                [sys.executable, "-I", "-X", "utf8", "example_main.py"], cwd=folder, env=env,
                capture_output=True, text=True, encoding="utf-8", timeout=c.EXAMPLE_TIMEOUT_S,
            )
        except subprocess.TimeoutExpired:
            return {"ok": False, "output": "", "error": f"timed out after {c.EXAMPLE_TIMEOUT_S}s"}
    error = "" if done.returncode == 0 else (done.stderr.strip().splitlines() or ["failed"])[-1][:300]
    return {"ok": done.returncode == 0, "output": done.stdout.strip(), "error": error}


def normalise(output: str) -> str:
    return "\n".join(line.rstrip() for line in output.strip().splitlines())


# Results of examples that ran without an error. A second build does not repeat them.
finished: dict[tuple, dict] = {}


def run_examples(outline: Outline) -> dict[str, dict]:
    """Run the example of every code slide. Returns the results by slide id."""
    slides = [s for s in outline.slides if isinstance(s, CodeSlide)]

    def one(slide):
        earlier = full_chain(outline, slide)
        problems = [p for part in [*earlier, slide.content.code] for p in screen(part)]
        if problems:
            return {"ok": False, "output": "", "error": "; ".join(problems)}
        stop_at_model = slide.content.output_kind == "illustrative"
        key = (slide.content.code, *earlier, stop_at_model)
        result = finished.get(key) or run(slide.content.code, earlier, stop_at_model)
        if result["ok"]:
            finished[key] = result
        return result

    with ThreadPoolExecutor(max_workers=4) as pool:
        return dict(zip([s.id for s in slides], pool.map(one, slides)))
