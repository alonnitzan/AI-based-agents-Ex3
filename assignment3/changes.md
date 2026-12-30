# Manual changes

No slide was edited by hand. This file lists the changes made between runs to the inputs, the Skill, the builder and the checks, and one correction to the final outline.

| Date | What changed | Why |
|---|---|---|
| 2026-12-29 | Builder: each English span is written as its own `en-US` run | In the first sample render, `@tool` appeared as `loot@` and `AI201` as `201AI`, although all checks passed |
| 2026-12-29 | New check: `mixed_text_runs` | Catches the cause of that rendering problem |
| 2026-12-29 | `output_name` must match the pattern in full | A test showed that a name ending in a line break was accepted |
| 2026-12-29 | Builder: larger text in cards, tables and code explanations | The boxes had spare room |
| 2026-12-29 | New tool: `replace_slide` | Run 1 failed: the agent used up its 40 calls on `edit_file`, which did not match escaped quotes in the JSON |
| 2026-12-29 | Code limit raised from 18 to 21 lines, with a taller code box and the same font size | A graph with conditional routing did not fit in 18 lines |
| 2026-12-29 | New checks: required API for each level, and `api` lines must be Python | In run 1, the level 2 example had no routing, and one `api` line was prose |
| 2026-12-29 | Skill: Hebrew glossary, short tool output, clearer length rules | Run 1 mixed too much English into the Hebrew and broke length limits |
| 2026-12-29 | Tools take a lock, and files are replaced in one step | In run 2, simultaneous `replace_slide` calls corrupted `outline.json` |
| 2026-12-29 | Errors about long code lines quote the line; the Skill shows patterns that fit | In run 2, the agent repeated the same overlong lines |
| 2026-12-29 | Support for models through OpenRouter, with a pace limit for free models | The OpenAI account ran out of credit, and this lowers the cost |
| 2026-12-29 | Wait and retry while the service is busy, with a fixed cap | Run 3 ended after 28 seconds because the free model was busy |
| 2026-12-29 | Skill: clearer slide 3 title, exact inputs, both routes in the level 2 example, natural notes, at most 4 sources per slide | Review of run 5: an instruction leaked into a title, and some examples did not match their text |
| 2026-12-29 | Builder: larger bullets on slides without a code panel | The lower half of 5 slides was empty |
| 2026-12-29 | Minor reviewer comments are also sent for repair while rounds remain | Run 5 left 4 small, correct comments unused |
| 2026-12-29 | New checks: the result of `bind_tools` must be used, and flow labels have no numbers | In run 6, slide 4 ignored that result, and slide 19 showed each number twice |
| 2026-12-29 | Skill and reviewer prompt: follow-up question that the tool can answer, spelling, and code in `api` lines | Reading of run 6 |
| 2026-12-29 | Reports now show a failed review and a builder error, and the PPTX has correct file properties | Code review |
| 2026-12-30 | **Correction to the final outline:** in the code of slide 14, the sub-agent field `prompt` was renamed to `system_prompt`, and the deck was rebuilt with `python -m deckgen.rebuild --update-final` | The code that the agent wrote in run 8 would have stopped with `KeyError: 'system_prompt'`. This is the only difference between `output/run-08/round_2/outline.json` and `final/outline.json` |
| 2026-12-30 | New check: examples that need a model run up to their first model call. The Skill now lists the sub-agent fields | The error on slide 14 passed all the earlier checks |
| 2026-12-30 | Builder: a full stop between two English words, and the slash at the start of a path, are placed correctly | On slides 9 and 13 of run 8 they appeared on the wrong side |
| 2026-12-30 | An example that ran without an error is not run again in the same session, and the time limit is 90 seconds | The new check made repeated builds slow |

Failed runs are kept in `output/`: run-01 reached the model call limit, run-02 stopped when the API account ran out of credit, run-03 and run-04 found the free model busy, and run-07 lost its connection when the computer went to sleep.
