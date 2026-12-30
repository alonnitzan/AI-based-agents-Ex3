# API notes for the four levels

Facts checked against Labs 1-4 and the installed versions: langchain 1.3.4, langgraph 1.2.4,
langchain-openai 1.2.2, deepagents 0.6.8. Prefer these over memory. In brackets: source ids.

## Level 1: building blocks [lab1, lc_models, lc_messages, lc_tools]
- `from langchain_openai import ChatOpenAI`; `llm = ChatOpenAI(model="gpt-5.4-mini")`.
- `llm.invoke(messages)` returns an `AIMessage`. Text is in `.content`, requests to run tools in `.tool_calls`.
- Message types: `SystemMessage`, `HumanMessage`, `AIMessage`, `ToolMessage` (`langchain_core.messages`).
- `@tool` (`from langchain_core.tools import tool`): the docstring becomes the description, the type
  hints become the argument schema. The model sees only these, never the function body.
- `llm_with_tools = llm.bind_tools([find_course])` returns a new model that knows the tools. `llm` itself does
  not change, so call `llm_with_tools.invoke(messages)`. Binding runs nothing.
- Each tool call has `name`, `args`, `id`. Our code runs the tool, appends
  `ToolMessage(content=..., tool_call_id=call["id"])` and invokes the model again.
- A tool can be called directly, without a model: `find_course.invoke({"course_id": "AI201"})`.
- Saves: writing JSON schemas and provider-specific message formats by hand.
- Still ours: the loop, stopping, errors, memory, permissions.

## Level 2: orchestration [lab2, lg_graph]
- `from langgraph.graph import StateGraph, START, END`.
- State is usually a `TypedDict`. A node is a function that gets the state and returns a partial update.
- By default a new value replaces the old one. A reducer, such as
  `Annotated[list, add_messages]`, combines them instead.
- `add_node(name, fn)`, `add_edge(a, b)`, `add_conditional_edges(source, router, mapping)`.
  The router is a function of the state that returns a key; the mapping turns it into a node name.
- `compile()` returns a runnable graph with `invoke`. A graph does not need a model.
- `compile(checkpointer=...)` saves state per `thread_id`.
- Prebuilt parts for tool loops: `ToolNode`, `tools_condition` (`langgraph.prebuilt`).
- Saves: running steps in order and merging state. Explicit, testable routing. State is kept between
  calls only with a checkpointer and a `thread_id`; a plain `compile()` keeps nothing.
- A node may call a model. "Without a model" is an option, not a property of this level.
- Still ours: designing state, nodes and routes; stopping conditions for cycles.

## Level 3: agent [lab3, lc_agents, lc_memory, lc_middleware]
- `from langchain.agents import create_agent`.
- `create_agent(model="openai:gpt-5.4-mini", tools=[...], system_prompt="...")` returns a compiled
  LangGraph graph with a ready loop: model, tools, model, until there are no more tool calls.
- Input: `agent.invoke({"messages": [{"role": "user", "content": "..."}]}, config)`.
  Answer: `result["messages"][-1].content`.
- Memory: `checkpointer=MemorySaver()` (`from langgraph.checkpoint.memory import MemorySaver`) and
  `config = {"configurable": {"thread_id": "student-1"}}`. Without a checkpointer every invoke starts
  fresh. `MemorySaver` lives in RAM and is lost when the process ends.
- Middleware runs our code around the loop: `middleware=[...]`. For example `wrap_tool_call`
  (log or block a tool call) and `ModelCallLimitMiddleware(run_limit=5)`, both from
  `langchain.agents.middleware`.
- Saves: writing the tool loop and message handling.
- Still ours: tool quality, prompt, limits, permissions, evaluation. The model picks the path, so
  runs can differ.

## Level 4: agent harness [lab4, da_overview, da_skills, da_backends]
- `from deepagents import create_deep_agent`; `from deepagents.backends import FilesystemBackend`.
- Built on `create_agent`. Adds a todo tool (`write_todos`), file tools (`ls`, `read_file`,
  `write_file`, `edit_file`, `glob`, `grep`) and delegation to sub-agents through `task`.
- `create_deep_agent(model=..., tools=[...], system_prompt=..., backend=..., skills=["/skills/"], subagents=[...])`.
- `FilesystemBackend(root_dir="workspace", virtual_mode=True)`: the agent sees `workspace` as `/`, so
  `/study_guide.md` is `workspace/study_guide.md` on disk.
- A Skill is a folder with a `SKILL.md` file: YAML `name` and `description`, then instructions. Only
  the name and description are in the prompt at first; the agent reads the full file when relevant
  (progressive disclosure).
- Each sub-agent is a dict: `{"name": "...", "description": "...", "system_prompt": "..."}`.
- A sub-agent works in its own clean context and returns a result. Delegate when it helps, not always.
- The backend does not restrict custom Python tools. A custom tool must check its own paths.
- Saves: planning, working files, loading instructions, delegation plumbing.
- Still ours: cost and call limits, permissions, checking the output. Overkill for a short question.

## How this deck is made [lab4, slide_kit, fleet_skill, da_skills, pptx]
- One Deep Agent reads the brief and this Skill, writes `outline.json`, calls `validate_outline` and
  then `build_deck`. In the lab, `build_slide` made a new one-slide file on every call; here
  `build_deck` creates one `Presentation`, adds all slides and saves once.
- Checks without a model: coverage, integrity, real runs of local examples, saved file, layout.
- At most 2 repair rounds after the first build, and a fixed limit of model calls.
- A separate model reviewer gives content feedback only. It cannot approve the file.
- Three deliberate failures are tested: a missing level, an output path outside the folder, and a
  slide that breaks a layout rule.
- The finished deck is exported to PDF with PowerPoint and every slide is inspected as an image.
