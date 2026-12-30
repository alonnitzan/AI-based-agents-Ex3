# Visual review of the final deck

- **File:** `final/four-levels-he.pdf`, exported with PowerPoint from `final/four-levels-he.pptx`, 22 pages.
- **Date:** 2026-12-30.
- **Method:** every page was rendered as an image and inspected. Pages with mixed Hebrew and English were also enlarged. The words on every slide were compared with the PDF, and none was missing.

## Found and fixed

| Slide | Problem in the deck of run 8 | Fix |
|---|---|---|
| 9 | The full stop after `thread_id` appeared on the wrong side | Builder |
| 13 | The slash of `/study_guide.md` appeared on the wrong side | Builder |
| 14 | The sub-agent field was called `prompt`, so the code would not run | Outline, with a new check |

After the fixes, the deck was rebuilt and all the pages were inspected again.

## Result by slide

| Slides | What was checked | Result |
|---|---|---|
| 1 | Cover: title and subtitle readable | Good |
| 2, 17, 18, 20, 21 | Bullets: right to left, nothing cut off | Good. The lower part of slides 2, 18 and 20 is empty |
| 3 | Four levels stacked, level 1 at the bottom | Good |
| 4, 7, 10, 13 | English names inside Hebrew text, code panel left to right | Good. Slide 13 has no code panel |
| 5, 8 | Code fits its panel, output marked as measured | Good. Slide 8 is dense: 20 lines of code |
| 11, 14 | Code fits its panel, output marked as illustrative | Good |
| 6, 9, 12, 15 | Five cards: result, limitation, use, savings, responsibility | Good |
| 16 | Table reads from right to left, no cut-off cells | Good |
| 19 | Five numbered steps, arrows from right to left | Good. See the note below |
| 22 | 14 numbered sources with links | Good |

## Known small issues, left as the agent wrote them

- Slide 19: the caption says that every step has a check without a model. Only `validate_outline` and `build_deck` have one.
- Slide 4, speaker notes: "תיזמור" is spelled "תזמור" everywhere else.
