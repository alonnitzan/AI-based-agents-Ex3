"""Export a deck to PDF with PowerPoint (Windows only) and render the PDF pages.

Usage: python -m deckgen.export <deck.pptx> [image folder]
"""

import sys
from pathlib import Path

PP_SAVE_AS_PDF = 32


def to_pdf(pptx: Path) -> Path:
    """Save the deck as PDF through PowerPoint, without editing it."""
    import pythoncom
    import win32com.client

    pptx = pptx.resolve()
    pdf = pptx.with_suffix(".pdf")
    pythoncom.CoInitialize()
    app = win32com.client.DispatchEx("PowerPoint.Application")
    already_open = app.Presentations.Count
    deck = None
    try:
        deck = app.Presentations.Open(str(pptx), ReadOnly=True, Untitled=False, WithWindow=False)
        deck.SaveAs(str(pdf), PP_SAVE_AS_PDF)
    finally:
        if deck is not None:
            deck.Close()
        if already_open == 0:  # leave PowerPoint open if it was already in use
            app.Quit()
    return pdf


def render(pdf: Path, folder: Path, dpi: int = 80) -> list[Path]:
    import pymupdf

    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    with pymupdf.open(pdf) as document:
        for number, page in enumerate(document, 1):
            path = folder / f"slide_{number:02d}.png"
            page.get_pixmap(dpi=dpi).save(path)
            paths.append(path)
    return paths


if __name__ == "__main__":
    result = to_pdf(Path(sys.argv[1]))
    print(result)
    if len(sys.argv) > 2:
        print(len(render(result, Path(sys.argv[2]))), "pages rendered")
