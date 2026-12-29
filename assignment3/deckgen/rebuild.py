"""Rebuild and check the deck from final/outline.json. No model, no API key, no cost.

    python -m deckgen.rebuild [--pdf]
"""

import argparse
import json
import shutil
from datetime import datetime

from . import config as c
from .tool import BuildSession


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


def main() -> None:
    parser = argparse.ArgumentParser(description="Rebuild the deck from the saved outline, without a model.")
    parser.add_argument("--pdf", action="store_true", help="also export a PDF (needs Windows and PowerPoint)")
    args = parser.parse_args()
    result = rebuild()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if result["status"] != "ok":
        raise SystemExit(1)
    if args.pdf:
        from .export import to_pdf
        print("PDF:", to_pdf(c.ROOT / result["path"]).relative_to(c.ROOT))


if __name__ == "__main__":
    main()
