from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Input(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra='forbid')


class ModelSelection(Input):
    model: str = Field(min_length=1, max_length=512)


class Metadata(Input):
    title: str = Field(min_length=1, max_length=500)
    author: str = Field(max_length=250)
    year: int | None = Field(ge=1000, le=2100)


class Note(Input):
    content: str = Field(min_length=1, max_length=12000)
    paper_id: str | None = None


class Turn(Input):
    role: Literal['user', 'assistant']
    content: str = Field(min_length=1, max_length=4000)


class Question(Input):
    question: str = Field(min_length=1, max_length=2000)
    mode: Literal['auto', 'figure', 'diagram'] = 'auto'
    history: list[Turn] = Field(default_factory=list, max_length=4)


class Column(Input):
    name: str = Field(min_length=1, max_length=60, pattern=r'^[^\x00-\x1f]+$')


class Cell(Input):
    value: str = Field(max_length=4000)


class DraftRequest(Input):
    focus: str = Field(default='', max_length=800)
