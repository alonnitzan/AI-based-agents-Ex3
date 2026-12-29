"""Three deliberate failures, run for real. Writes reports/failure_demos.json.

    python -m deckgen.failure_demos
"""

import copy
import json
import tempfile
from pathlib import Path

from . import config as c
from .tool import BuildSession, write_json


def run_demos(good: dict) -> list[dict]:
    """Break a good outline in three ways, show what was detected, then show the fix passing."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        workspace, output = Path(folder) / "workspace", Path(folder) / "output"
        workspace.mkdir()
        output.mkdir()

        def attempt(name, broken, output_name, fix):
            session = BuildSession(name, workspace, output)
            (workspace / "outline.json").write_text(json.dumps(broken, ensure_ascii=False), encoding="utf-8")
            first = session.build("/outline.json", output_name)
            decks = [p.name for p in Path(folder).rglob("*.pptx") if name in p.parts]
            (workspace / "outline.json").write_text(json.dumps(good, ensure_ascii=False), encoding="utf-8")
            second = session.build("/outline.json", "deck.pptx")
            return {"case": name, "status": first["status"],
                    "detected": first.get("error") or first["failed_checks"], "deck_files_created": decks,
                    "handling": fix, "status_after_fix": second["status"], "slides_after_fix": second["slide_count"]}

        missing = copy.deepcopy(good)
        missing["slides"] = [s for s in missing["slides"] if s["level"] != "3"]

        crowded = copy.deepcopy(good)
        slide = next(s for s in crowded["slides"] if s["type"] == "explain")
        # Each bullet is within its own limit. Only the layout check can catch the total.
        slide["content"]["bullets"] = [("מילה " * 22).strip()] * 5
        slide["content"]["api"] = ["x = 1"]

        return [
            attempt("missing-level", missing, "deck.pptx", "No deck was built. The slides of level 3 were restored in the spec."),
            attempt("path-outside-folder", good, "../../evil.pptx", "The path was refused before anything was written. A bare filename was used."),
            attempt("layout-violation", crowded, "deck.pptx", "The deck was marked checks_failed. The text was shortened in the spec, not the font."),
        ]


def main() -> None:
    results = run_demos(json.loads((c.ROOT / "final" / "outline.json").read_text(encoding="utf-8")))
    (c.ROOT / "reports").mkdir(exist_ok=True)
    write_json(c.ROOT / "reports" / "failure_demos.json", results)
    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
