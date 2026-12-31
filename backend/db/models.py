import re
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
    # Text is searchable from this moment; figures follow in a second pass.
    indexed_at: datetime | None = None
    # Pipeline version that last finished. Older rows are re-indexed at startup.
    index_version: int = 0
    index_error: str | None = None
    abstract: str = ''

    @property
    def searchable(self) -> bool:
        return self.indexed_at is not None

    @property
    def status(self) -> str:
        if self.index_error:
            return 'failed'
        if self.index_version:
            return 'ready'
        return 'figures' if self.indexed_at else 'queued'

    @property
    def citation(self) -> str:
        """Short author label: long author lists waste context and are easy to garble."""
        lead = re.split(r'[;,&]|\band\b', self.author)[0].strip()
        several = ';' in self.author or self.author.count(',') > 1 or ' and ' in self.author
        name = (lead + ' et al.' if several else lead) if lead else ' '.join(self.title.split()[:6])
        return f'{name}, {self.year or "n.d."}'


class FigureIndex(SQLModel, table=True):
    paper_id: str = Field(primary_key=True, foreign_key='paper.id', ondelete='CASCADE')
    items: list[dict] = Field(sa_type=JSON)


class Exchange(SQLModel, table=True):
    """One question and its reply. `thread` is 'library', 'timeline' or a paper id."""
    id: str = Field(default_factory=identifier, primary_key=True)
    thread: str = Field(index=True)
    # Set for paper threads only, so deleting a paper also deletes its conversation.
    paper_id: str | None = Field(default=None, foreign_key='paper.id', ondelete='CASCADE')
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
