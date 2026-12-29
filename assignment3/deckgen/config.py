"""Paths, limits and thresholds."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKSPACE = ROOT / "workspace"
OUTPUT = ROOT / "output"
SOURCES = WORKSPACE / "sources.json"
CATALOG = WORKSPACE / "catalog.json"

# Deck size and coverage
MIN_SLIDES, MAX_SLIDES = 20, 24
LEVELS = ("1", "2", "3", "4")
MIN_CONTENT_SLIDES_PER_LEVEL = 3
MIN_MEASURED_EXAMPLES = 2

# The code example of each level must contain at least one name from every group.
LEVEL_CODE = {
    "1": [("@tool",)],
    "2": [("StateGraph(",), ("add_conditional_edges(",)],
    "3": [("create_agent(",), ("checkpointer=", "middleware=")],
    "4": [("create_deep_agent(",), ("skills=",), ("backend=",)],
}

# Speaker notes: "about 20-60 words", with a small tolerance
NOTES_MIN_WORDS, NOTES_MAX_WORDS = 18, 66

# Repair policy
MAX_REPAIR_ROUNDS = 2

# Fonts. Arial and Consolas ship with Windows and Office.
HEBREW_FONT = "Arial"
CODE_FONT = "Consolas"
MIN_FONT_PT = {"title": 28, "body": 16, "code": 14, "table": 14, "label": 12, "footer": 10}

# Slide size, in inches
SLIDE_W, SLIDE_H = 13.333, 7.5

# Text limits, based on the font sizes and box widths
MAX_TITLE_CHARS = 48
CODE_MAX_LINES, CODE_MAX_COLS = 21, 64
IO_MAX_COLS = 36
INPUT_MAX_LINES, OUTPUT_MAX_LINES = 3, 5

# Generated example code runs in a separate process with these limits
EXAMPLE_TIMEOUT_S = 40
ALLOWED_IMPORTS = {
    "json", "pathlib", "typing", "typing_extensions", "operator", "pydantic", "dotenv",
    "langchain", "langchain_core", "langchain_openai", "langgraph", "deepagents",
}
FORBIDDEN_NAMES = {"eval", "exec", "compile", "__import__", "globals", "getattr", "setattr", "input"}
NEEDS_MODEL_NAMES = {"ChatOpenAI", "init_chat_model", "create_agent", "create_deep_agent", "bind_tools"}

# Agent run limits. The model call limit covers the whole run, including repairs.
SKILL_FILE = WORKSPACE / "skills" / "four-levels-he-deck" / "SKILL.md"
DEFAULT_MODEL = "gpt-5.4-mini"
MAX_MODEL_CALLS = 40
MAX_EVALUATOR_CALLS = 2  # counted separately from the agent's own calls
MODEL_TIMEOUT_S = 300
# USD per million tokens, checked 2026-12-29. Other models are reported without a cost.
PRICES = {
    "gpt-5.4-mini": {"input": 0.75, "cached": 0.075, "output": 4.50},
    "openai/gpt-5.4-mini": {"input": 0.75, "cached": 0.075, "output": 4.50},
    "openai/gpt-5.6-luna": {"input": 0.20, "cached": 0.02, "output": 1.20},
    "z-ai/glm-5.3:free": {"input": 0, "cached": 0, "output": 0},
}

# OpenRouter uses the OpenAI protocol. Free models allow only a few calls per minute.
OPENROUTER_URL = "https://openrouter.ai/api/v1"
FREE_MODEL_CALLS_PER_SECOND = 0.25
# Waiting times when the service is busy. One run uses each of them at most once.
BUSY_WAITS_S = (30, 60, 60, 120, 120, 180, 180, 240)
