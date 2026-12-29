# outline.json contract

Unknown fields are rejected. Hebrew for all text, ASCII only in code fields.

```json
{"deck_title": "up to 80 chars", "language": "he", "slides": []}
```

Every slide has exactly these fields:

| field | rule |
|---|---|
| `id` | unique; lowercase letters, digits and `-` |
| `title` | up to 48 chars |
| `level` | `opening`, `1`, `2`, `3`, `4`, `comparison`, `process`, `closing` (always a string) |
| `type` | one of the types below |
| `content` | depends on `type` |
| `notes` | Hebrew speaker notes, 30-50 words |
| `source_ids` | at least one id from `/sources.json`; a field of the slide, never of `content` |

## content by type

```json
{
  "title":   {"subtitle": "up to 120"},
  "explain": {"bullets": ["3-5 items", "up to 110 chars each", "one idea per item"], "api": ["0-3 lines of code, up to 64 each"]},
  "code":    {"explanation": "up to 140", "code": "x = 1\nprint(x)", "depends_on": [],
              "input": "x = 1", "expected_output": "1",
              "output_kind": "measured", "origin": "new_example"},
  "result":  {"result": "up to 130", "limitation": "up to 130", "use_case": "up to 130",
              "saves": "up to 130", "developer_responsibility": "up to 130"},
  "diagram": {"layout": "stack", "caption": "up to 120",
              "nodes": [{"label": "up to 28", "detail": "up to 70"},
                        {"label": "3 to 6 nodes", "detail": "stack: first node is at the bottom"},
                        {"label": "or layout flow", "detail": "flow: reads right to left; no numbers in labels, the tool adds them"}]},
  "table":   {"headers": ["2-5 columns, up to 30"  , "second"],
              "rows": [["2-6 rows, up to 60 per cell", "x"], ["same number of cells as headers", "y"]]},
  "sources": {"intro": "up to 120; the list itself is built from source_ids"}
}
```

`api` lines must be real Python, not prose. Leave the list empty when there is no code to show.

## Code slides

- `code`: up to 21 lines of 64 chars, blank lines included. Keep long strings in a variable, for example
  one step per line. Count the characters. These patterns fit:

```python
question = "What are the prerequisites of AI201?"
messages = [{"role": "user", "content": question}]
result = agent.invoke({"messages": messages}, config)

args = {"course_id": state["course_id"]}
return {"answer": find_course.invoke(args)}
```

- `input`: only the value itself, such as `AI201` or the question; up to 3 lines of 36 chars. `expected_output`: up to 5 lines of 36 chars.
  Print short results so that they fit.
- `depends_on`: ids of earlier code slides. Their code runs first in the same namespace, so
  imports and names defined there are available. Use `[]` when there is none.
- Allowed imports: json, pathlib, typing, typing_extensions, operator, pydantic, dotenv,
  langchain, langchain_core, langchain_openai, langgraph, deepagents.
- Local examples run in a folder that contains `catalog.json`.
- `measured`: runs without a model; must print exactly `expected_output`.
- `illustrative`: anything that uses ChatOpenAI, bind_tools, create_agent or create_deep_agent.
