from datetime import datetime, timezone
from uuid import uuid4

from sqlmodel import JSON, Field, SQLModel


def identifier() -> str:
    return uuid4().hex


def now() -> datetime:
    return datetime.now(timezone.utc)


class ModelPreference(SQLModel, table=True):
    server: str = Field(primary_key=True)
    name: str


class ReviewDraft(SQLModel, table=True):
    id: int = Field(default=1, primary_key=True)
    content: str


class Paper(SQLModel, table=True):
    id: str = Field(default_factory=identifier, primary_key=True)
    title: str
    filename: str | None = None
    author: str
    year: int | None = None
    pages: int
    digest: str = Field(unique=True)
    created: datetime = Field(default_factory=now)
    indexed_at: datetime | None = None

    @property
    def citation(self) -> str:
        return f'{self.author or self.title[:60]}, {self.year or "n.d."}'


class FigureIndex(SQLModel, table=True):
    paper_id: str = Field(primary_key=True, foreign_key='paper.id', ondelete='CASCADE')
    items: list[dict] = Field(sa_type=JSON)


class ChatExchange(SQLModel, table=True):
    id: str = Field(default_factory=identifier, primary_key=True)
    paper_id: str = Field(index=True, foreign_key='paper.id', ondelete='CASCADE')
    question: str
    answer: str = ''
    sources: list[dict] = Field(default_factory=list, sa_type=JSON)
    visual: dict | None = Field(default=None, sa_type=JSON)
    error: str | None = None
    created: datetime = Field(default_factory=now)


class Pin(SQLModel, table=True):
    __tablename__ = 'pinned_insights'

    id: str = Field(default_factory=identifier, primary_key=True)
    paper_id: str | None = Field(default=None, foreign_key='paper.id', ondelete='CASCADE')
    content: str
    created: datetime = Field(default_factory=now)


class TableColumn(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(unique=True)


class TableCell(SQLModel, table=True):
    paper_id: str = Field(primary_key=True, foreign_key='paper.id', ondelete='CASCADE')
    column_id: int = Field(primary_key=True, foreign_key='tablecolumn.id', ondelete='CASCADE')
    value: str
