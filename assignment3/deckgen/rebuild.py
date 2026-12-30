"""Rebuild and check the deck from final/outline.json. No model, no API key, no cost.

    python -m deckgen.rebuild [--pdf] [--update-final]
"""

import argparse
import json
import shutil
from datetime import datetime

from . import config as c
from .tool import BuildSession, write_json


def rebuild() -> dict:
    run_id = datetime.now().strftime("rebuild-%Y%m%d-%H%M%S-%f")
    session = BuildSession(run_id)
    spec = c.WORKSPACE / "runs" / run_id / "outline.json"
    spec.parent.mkdir(parents=True)
    try:
        shutil.copy(c.ROOT / "final" / "outline.json", spec)
        return session.build(f"/runs/{run_id}/outline.json", "four-levels-he.pptx")
    finally:
        shutil.rmtree(spec.parent)


def update_final(result: dict) -> None:
    """Put the rebuilt deck, its PDF and its report in final/."""
    deck, final = c.ROOT / result["path"], c.ROOT / "final"
    report = json.loads(deck.with_name("report.json").read_text(encoding="utf-8"))
    write_json(final / "report.json", {**report, "kind": "rebuild from final/outline.json", "path": f"final/{deck.name}"})
    for file in (deck, deck.with_suffix(".pdf")):
        shutil.copy(file, final / file.name)


def main() -> None:
    parser = argparse.ArgumentParser(description="Rebuild the deck from the saved outline, without a model.")
    parser.add_argument("--pdf", action="store_true", help="also export a PDF (needs Windows and PowerPoint)")
    parser.add_argument("--update-final", action="store_true", help="also export a PDF, and replace the files in final/")
    args = parser.parse_args()
    result = rebuild()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if result["status"] != "ok":
        raise SystemExit(1)
    if args.pdf or args.update_final:
        from .export import to_pdf
        print("PDF:", to_pdf(c.ROOT / result["path"]).relative_to(c.ROOT))
    if args.update_final:
        update_final(result)


if __name__ == "__main__":
    main()
