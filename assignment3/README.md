# Assignment 3: a Deep Agent that generates a Hebrew deck

One Deep Agent reads a short brief and a Skill, writes `outline.json`, and calls `build_deck` to produce a 22-slide Hebrew PowerPoint deck about the four LangChain abstraction levels. Deterministic checks, not the model, decide whether the result passed.

Team: Alon Nitzan, Alon Keren, Yael Turgeman.

**The submitted deck:** [final/four-levels-he.pptx](final/four-levels-he.pptx) and [final/four-levels-he.pdf](final/four-levels-he.pdf). You can open and check them without an API key.

## Install

You need [uv](https://docs.astral.sh/uv/). It installs Python 3.12 and the exact versions in `uv.lock`.

```
cd assignment3
uv sync
```

## Run B: build and check locally, with no LLM and no API key

```
uv run python -m deckgen.rebuild            # rebuild the deck from final/outline.json and check it
uv run python -m deckgen.rebuild --pdf      # the same, plus a PDF (Windows with PowerPoint)
uv run python -m deckgen.failure_demos      # the three deliberate failures
uv run pytest -n 4                          # all tests
```

The rebuilt files go to a new `output/rebuild-.../` folder. Nothing in `final/` is overwritten, unless you add `--update-final`.
The notebook `assignment_03.ipynb` also runs without a key: by default it shows the recorded run and repeats the checks.

## Run A: the full agent flow (calls an online model)

1. Copy `.env.example` to `.env`.
2. Fill in one key and choose the model:

| Variable | Meaning |
|---|---|
| `OPENROUTER_API_KEY` | Used when the model name contains `/`, such as `deepseek/deepseek-v4.1-flash-1214` |
| `OPENAI_API_KEY` | Used for a plain name, such as `gpt-5.4-mini` |
| `DECK_MODEL` | The model that runs the agent and the reviewer |
| `RUN_AGENT` | Set to `1` to make the notebook start a new run instead of showing the recorded one |

3. Run:

```
uv run python -m deckgen.agent --yes
```

Each run gets its own folder, `output/<run id>/`. A new run writes a new outline, so its deck will differ from the submitted one.

**The recorded run** is `run-08`, with `deepseek/deepseek-v4.1-flash-1214` through OpenRouter. It took 6.4 minutes, 18 agent calls and 2 reviewer calls, and cost about $0.05, measured from the key's usage before and after the run.

- Round 0 failed the `text_fits` check, because the source lines on three slides were too long.
- Round 1 fixed them and passed every check.
- Round 2 applied the reviewer's two comments and passed again. The second review had no comments.

After the run, one field name in the code of slide 14 was corrected in `final/outline.json`, and the deck was rebuilt without a model. `changes.md` explains why.

## How it works

```
brief.md -> agent reads SKILL.md -> outline.json -> validate_outline -> build_deck -> checks
                                         ^                                              |
                                         +------ report, at most 2 repair rounds -------+
```

| Part | File |
|---|---|
| Brief, sources and course catalog | `workspace/brief.md`, `workspace/sources.json`, `workspace/catalog.json` |
| The Skill | `workspace/skills/four-levels-he-deck/SKILL.md` and `references/` |
| Outline contract | `deckgen/schema.py` |
| Builder: one `Presentation`, saved once | `deckgen/builder.py` |
| Tools, path rules and round counting | `deckgen/tool.py` |
| Checks | `deckgen/checks.py`, with every threshold in `deckgen/config.py` |
| Agent, control loop and reviewer | `deckgen/agent.py` |
| Sanitized log | `deckgen/runlog.py`, written to `output/<run id>/run_log.jsonl` |

**Limits:** 2 repair rounds after the first build, 40 agent model calls per run, and 2 reviewer calls counted separately. When a limit is reached, the run ends with an explicit status and a list of the remaining problems.

**What the agent can touch:** it can write only in its own `workspace/runs/<run id>/` folder and cannot read earlier runs. It has no shell tool. `build_deck` checks its own paths, because `FilesystemBackend` does not restrict custom tools.

**The reviewer:** a separate model call comments on the content. It can lead to a repair, but it cannot approve a deck that failed a check.

## Evidence

| What | Where |
|---|---|
| The agent read the whole `SKILL.md` | `run_log.jsonl`: `matches_whole_file_on_disk` compares the received text with the file |
| Outline written, `build_deck` called, results, repairs | the same `run_log.jsonl`, and `round_N/report.json` |
| Summary of each run, failed runs included | `output/<run id>/summary.json` |
| Three deliberate failures | `reports/failure_demos.json` |
| Inspection of every rendered slide | `reports/visual_review.md` |
| Changes made between runs, and the correction to the final outline | `changes.md` |

## PDF export

`python -m deckgen.export <file.pptx>` opens the deck read-only in PowerPoint and saves it as PDF, with no edits. In PowerPoint itself, File > Export > PDF gives the same result.

## Known limitations

- PDF export needs Windows with PowerPoint. Everything else runs without it.
- The deck uses Arial and Consolas. On a computer without them, line breaks can change.
- `text_fits` estimates text size. It cannot prove that text looks right, so every slide was also inspected as an image.
- Generated example code is screened and runs in a separate process with a time limit and no keys. This limits accidents, but it is not a security sandbox.
- Examples for levels 3 and 4 need a model, so their output is illustrative and labelled that way on the slide. The checks run this code only up to its first model call.
- Model output varies. A new run can end with a failed status.

## Sources and licence

All sources are in `workspace/sources.json`. Code adapted from the course repository (MIT) is listed in `THIRD_PARTY_NOTICES.md`.
