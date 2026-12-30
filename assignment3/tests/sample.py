"""Hand-written TEST data. It is not the submitted outline, which the agent writes."""

import copy

NOTE = ("הערה לבדיקה בלבד: השקופית מסבירה את הקוד ואת המגבלה שלו, ומחברת אותו לשלב הקודם. "
        "הטקסט הזה ארוך מספיק כדי לעמוד בסף המילים שנקבע מראש עבור הערות מרצה.")

TOOL_CODE = '''import json
from pathlib import Path
from langchain_core.tools import tool

@tool
def find_course(course_id: str) -> str:
    """Return one course from the local catalog."""
    data = json.loads(Path("catalog.json").read_text())
    for course in data["courses"]:
        if course["id"] == course_id:
            return json.dumps(course["prerequisites"])
    return "not found"

print(find_course.invoke({"course_id": "AI201"}))'''

GRAPH_CODE = '''from typing import TypedDict
from langgraph.graph import StateGraph, START, END

class State(TypedDict):
    course_id: str
    answer: str

def lookup(state: State) -> dict:
    args = {"course_id": state["course_id"]}
    return {"answer": find_course.invoke(args)}

builder = StateGraph(State)
builder.add_node("lookup", lookup)
builder.add_edge(START, "lookup")
builder.add_conditional_edges("lookup", lambda s: END)
result = builder.compile().invoke({"course_id": "AI201"})
print(result["answer"])'''

AGENT_CODE = '''from langchain.agents import create_agent

agent = create_agent(
    model="openai:gpt-5.4-mini",
    tools=[find_course],
    system_prompt="Answer from the catalog only.",
)
question = "What are the prerequisites of AI201?"
messages = [{"role": "user", "content": question}]
result = agent.invoke({"messages": messages})
print(result["messages"][-1].content)'''


def slide(id, type, level, title, content, sources=("lab1",)):
    return dict(id=id, type=type, level=level, title=title, content=content, notes=NOTE, source_ids=list(sources))


def explain(level):
    return slide(f"l{level}-explain", "explain", level, "הכלי @tool והמתודה bind_tools()", {
        "bullets": ["המודל מחזיר הודעה מסוג AIMessage, ולא מריץ שום פונקציה בעצמו",
                    "הדקורטור @tool הופך פונקציה לכלי עם שם, תיאור וסכימה (לפי type hints)",
                    "הקוד שלנו קורא את tool_calls, מריץ את find_course() ומחזיר ToolMessage",
                    "בקטלוג יש 3 קורסים, ובקורס AI201 יש 4 נקודות זכות (כולל תרגול)"],
        "api": ["llm = ChatOpenAI(model=\"gpt-5.4-mini\")", "llm_with_tools = llm.bind_tools([find_course])"]})


def code(level, source, output, kind, depends=(), given='{"course_id": "AI201"}'):
    return slide(f"l{level}-code", "code", level, "קריאת הקטלוג עם find_course", {
        "explanation": "הכלי קורא את catalog.json ומחזיר את דרישות הקדם של הקורס AI201.",
        "code": source, "depends_on": list(depends), "input": given, "expected_output": output,
        "output_kind": kind, "origin": "new_example"})


def result(level):
    return slide(f"l{level}-result", "result", level, "מה קיבלנו ומה נשאר עלינו", {
        "result": "רשימת דרישות הקדם של AI201, כפי שהיא מופיעה בקובץ catalog.json.",
        "limitation": "המודל רק מבקש להפעיל כלי. בלי לולאה בקוד שלנו לא תתקבל תשובה סופית.",
        "use_case": "קריאה אחת או שתיים למודל, כשרוצים שליטה מלאה בכל שלב.",
        "saves": "כתיבת סכימת JSON ידנית לכל כלי, והמרת הודעות בין ספקים (למשל OpenAI).",
        "developer_responsibility": "הלולאה, הטיפול בשגיאות, הזיכרון, ההרשאות והבדיקות."})


COVER = slide("cover", "title", "opening", "ארבע רמות ההפשטה של LangChain", {"subtitle": "מאבני בניין ועד Deep Agents, עם עוזר קורס אחד"})
STACK = slide("stack", "diagram", "opening", "ארכיטקטורה: כל רמה נשענת על קודמתה", {"layout": "stack", "caption": "עולים ברמה כשהמשימה דורשת זאת, ולא כמטרה בפני עצמה.", "nodes": [
    {"label": "אבני בניין", "detail": "ChatOpenAI, הודעות ו-@tool"}, {"label": "תזמור", "detail": "StateGraph: מצב, צמתים, קשתות וניתוב"},
    {"label": "סוכן", "detail": "create_agent: לולאת מודל וכלים מוכנה"}, {"label": "מסגרת עבודה", "detail": "create_deep_agent: תכנון, קבצים, Skills והאצלה"}]})
FLOW = slide("flow", "diagram", "process", "מה-brief ועד לקובץ PPTX", {"layout": "flow", "caption": "לכל היותר 2 סבבי תיקון אחרי הבנייה הראשונה.", "nodes": [
    {"label": "קריאת brief", "detail": "הסוכן קורא את brief.md ואת sources.json"}, {"label": "קריאת Skill", "detail": "הקובץ SKILL.md נטען דרך read_file"},
    {"label": "כתיבת outline", "detail": "הקובץ outline.json נוצר בזמן הריצה"}, {"label": "בדיקת סכימה", "detail": "validate_outline מחזיר רשימת בעיות"},
    {"label": "בניית המצגת", "detail": "build_deck יוצר Presentation אחד"}, {"label": "תיקון מוגבל", "detail": "הדוח חוזר לסוכן (עד 2 סבבים)"}]})
TABLE = slide("table", "table", "comparison", "השוואה בין הרמות", {"headers": ["רמה", "API", "מה מקבלים", "מה נשאר למפתח"], "rows": [
    ["אבני בניין", "ChatOpenAI, @tool", "מודל, הודעות וכלים", "הלולאה כולה"], ["תזמור", "StateGraph", "מצב וניתוב מפורשים", "תכנון הגרף"],
    ["סוכן", "create_agent()", "לולאה מוכנה (ReAct)", "כלים, הנחיות ובדיקות"], ["מסגרת עבודה", "create_deep_agent()", "תכנון, קבצים, Skills והאצלה", "עלות, הרשאות ובקרה"]]})
SOURCES = slide("sources", "sources", "closing", "מקורות", {"intro": "המעבדות של הקורס והתיעוד הרשמי, נבדקו ב-2026-12-29."},
                ["lab1", "lab2", "lab3", "lab4", "slide_kit", "fleet_skill", "lc_models", "lc_messages", "lc_tools", "lc_agents", "lc_memory",
                 "lc_middleware", "lg_graph", "da_overview", "da_skills", "da_backends", "pptx"])


def small() -> dict:
    """One slide per template."""
    return copy.deepcopy({"deck_title": "דוגמה קטנה לבדיקה", "language": "he", "slides": [
        COVER, STACK, explain("1"), code("1", TOOL_CODE, '["AI101"]', "measured"), result("1"), TABLE, FLOW, SOURCES]})


def full() -> dict:
    """20 slides that pass every check. Repeated text, for tests only."""
    levels = []
    for level in "1234":
        if level == "1":
            example = code("1", TOOL_CODE, '["AI101"]', "measured")
        elif level == "2":
            example = code("2", GRAPH_CODE, '["AI101"]', "measured", ["l1-code"])
        else:
            source = AGENT_CODE
            if level == "3":
                source = "from langgraph.checkpoint.memory import MemorySaver\n" + source
                source = source.replace("\n)\n", "\n    checkpointer=MemorySaver(),\n)\nconfig = {'configurable': {'thread_id': 'test'}}\n")
                source = source.replace("messages})", "messages}, config)")
            else:
                source = source.replace("langchain.agents", "deepagents").replace("create_agent", "create_deep_agent")
                source = "from deepagents.backends import FilesystemBackend\n" + source
                source = source.replace("\n)\n", '\n    backend=FilesystemBackend(root_dir=".", virtual_mode=True),\n    skills=["/skills/"],\n)\n')
            example = code(level, source, "AI201 requires AI101.", "illustrative", ["l1-code"], "What are the prerequisites\nof AI201?")
        levels += [explain(level), example, result(level)]
    goals = {**explain("1"), "id": "goals", "level": "opening"}
    choice = {**explain("1"), "id": "choice", "level": "comparison"}
    summary = {**explain("1"), "id": "summary", "level": "closing"}
    return copy.deepcopy({"deck_title": "מצגת לבדיקה", "language": "he", "slides": [
        COVER, goals, STACK, *levels, TABLE, choice, FLOW, summary, SOURCES]})
