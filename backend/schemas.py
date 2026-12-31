from datetime import datetime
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


class FigureRef(Input):
    paper_id: str
    index: int = Field(ge=0)


class Question(Input):
    question: str = Field(min_length=1, max_length=2000)
    mode: Literal['auto', 'figure', 'diagram', 'explain'] = 'auto'
    figure: FigureRef | None = None


class DraftRequest(Input):
    focus: str = Field(default='', max_length=800)


class PaperOut(Metadata):
    """Library row. The abstract is left out: lists can hold thousands of papers."""
    model_config = ConfigDict(from_attributes=True)

    title: str
    author: str
    year: int | None
    id: str
    filename: str | None
    pages: int
    created: datetime
    status: Literal['queued', 'figures', 'ready', 'failed']
    index_error: str | None
    searchable: bool
