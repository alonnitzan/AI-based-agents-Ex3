"""The outline.json contract, enforced with Pydantic."""

from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError, field_validator

from . import config as c


def text(max_len: int, min_len: int = 1):
    return Annotated[str, StringConstraints(strip_whitespace=True, min_length=min_len, max_length=max_len)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


def ascii_block(value: str, max_lines: int, max_cols: int, what: str) -> str:
    """Code, input and output are plain ASCII so that they always read left to right."""
    if not value.isascii():
        raise ValueError(f"{what} must be plain ASCII (English only)")
    if "\t" in value:
        raise ValueError(f"{what} must be indented with spaces, not tabs")
    lines = value.split("\n")
    if len(lines) > max_lines:
        raise ValueError(f"{what} has {len(lines)} lines, the maximum is {max_lines}")
    too_long = [f"line {i} has {len(line)}: {line.strip()[:120]!r}" for i, line in enumerate(lines, 1) if len(line) > max_cols]
    if too_long:
        raise ValueError(f"{what} lines may have at most {max_cols} characters; split these: " + "; ".join(too_long))
    return value


class TitleContent(Strict):
    subtitle: text(120)


class ExplainContent(Strict):
    bullets: list[text(110)] = Field(min_length=3, max_length=5)
    api: list[text(c.CODE_MAX_COLS)] = Field(default_factory=list, max_length=3)

    @field_validator("api")
    @classmethod
    def api_ascii(cls, value):
        return [ascii_block(v, 1, c.CODE_MAX_COLS, "api") for v in value]


class CodeContent(Strict):
    explanation: text(140)
    code: str = Field(min_length=1)
    depends_on: list[str] = Field(description="ids of earlier code slides this code continues; may be empty")
    input: str = Field(min_length=1)
    expected_output: str = Field(min_length=1)
    output_kind: Literal["measured", "illustrative"]
    origin: Literal["course_adapted", "new_example"]

    @field_validator("code")
    @classmethod
    def code_fits(cls, value):
        return ascii_block(value.strip("\n"), c.CODE_MAX_LINES, c.CODE_MAX_COLS, "code")

    @field_validator("input")
    @classmethod
    def input_fits(cls, value):
        return ascii_block(value.strip(), c.INPUT_MAX_LINES, c.IO_MAX_COLS, "input")

    @field_validator("expected_output")
    @classmethod
    def output_fits(cls, value):
        return ascii_block(value.strip(), c.OUTPUT_MAX_LINES, c.IO_MAX_COLS, "expected_output")


class ResultContent(Strict):
    result: text(130)
    limitation: text(130)
    use_case: text(130)
    saves: text(130)
    developer_responsibility: text(130)


class Node(Strict):
    label: text(28)
    detail: text(70)


class DiagramContent(Strict):
    layout: Literal["stack", "flow"]
    nodes: list[Node] = Field(min_length=3, max_length=6)
    caption: text(120)


class TableContent(Strict):
    headers: list[text(30)] = Field(min_length=2, max_length=5)
    rows: list[list[text(60)]] = Field(min_length=2, max_length=6)

    @field_validator("rows")
    @classmethod
    def rectangular(cls, rows, info):
        width = len(info.data.get("headers", []))
        if any(len(row) != width for row in rows):
            raise ValueError(f"every row needs exactly {width} cells")
        return rows


class SourcesContent(Strict):
    intro: text(120)


class SlideBase(Strict):
    id: Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9-]{1,40}$")]
    title: text(c.MAX_TITLE_CHARS)
    level: Literal["opening", "1", "2", "3", "4", "comparison", "process", "closing"]
    notes: str
    source_ids: list[str]


class TitleSlide(SlideBase):
    type: Literal["title"]
    content: TitleContent


class ExplainSlide(SlideBase):
    type: Literal["explain"]
    content: ExplainContent


class CodeSlide(SlideBase):
    type: Literal["code"]
    content: CodeContent


class ResultSlide(SlideBase):
    type: Literal["result"]
    content: ResultContent


class DiagramSlide(SlideBase):
    type: Literal["diagram"]
    content: DiagramContent


class TableSlide(SlideBase):
    type: Literal["table"]
    content: TableContent


class SourcesSlide(SlideBase):
    type: Literal["sources"]
    content: SourcesContent


Slide = Annotated[
    Union[TitleSlide, ExplainSlide, CodeSlide, ResultSlide, DiagramSlide, TableSlide, SourcesSlide],
    Field(discriminator="type"),
]


class Outline(Strict):
    deck_title: text(80)
    language: Literal["he"]
    slides: list[Slide] = Field(min_length=1)


def parse_outline(data: object) -> tuple[Outline | None, list[str]]:
    """Return the parsed outline, or a list of readable problems."""
    try:
        return Outline.model_validate(data), []
    except ValidationError as error:
        slides = data.get("slides") if isinstance(data, dict) else None
        problems = []
        for item in error.errors(include_url=False, include_input=False):
            loc = list(item["loc"])
            where = ".".join(str(p) for p in loc)
            if len(loc) > 1 and loc[0] == "slides" and isinstance(slides, list) and isinstance(loc[1], int):
                slide = slides[loc[1]]
                slide_id = slide.get("id", "?") if isinstance(slide, dict) else "?"
                where = f"slide {loc[1] + 1} ({slide_id}) " + ".".join(str(p) for p in loc[3:] or loc[2:])
            problems.append(f"{where}: {item['msg']}")
        return None, problems
