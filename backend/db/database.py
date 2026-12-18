from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, HTTPException
from sqlalchemy import event, inspect
from sqlmodel import Session, SQLModel, create_engine, select

from backend.config import settings
from backend.db.models import Paper

engine = create_engine(f'sqlite:///{settings.data_dir / "litflow.db"}',
                       connect_args={'check_same_thread': False})


@event.listens_for(engine, 'connect')
def enable_cascades(connection, _record):
    connection.execute('PRAGMA foreign_keys=ON')


def initialize() -> None:
    (settings.data_dir / 'papers').mkdir(exist_ok=True, parents=True)
    SQLModel.metadata.create_all(engine)
    # Existing libraries stored a UUID on disk and never recorded the upload name.
    with engine.begin() as connection:
        if 'filename' not in {col['name'] for col in inspect(connection).get_columns('paper')}:
            connection.exec_driver_sql('ALTER TABLE paper ADD COLUMN filename VARCHAR')
        if 'visual' not in {col['name'] for col in inspect(connection).get_columns('chatexchange')}:
            connection.exec_driver_sql('ALTER TABLE chatexchange ADD COLUMN visual JSON')


def session() -> Iterator[Session]:
    with Session(engine, expire_on_commit=False) as db:
        yield db


DB = Annotated[Session, Depends(session)]


def require_paper(db: Session, paper_id: str) -> Paper:
    paper = db.get(Paper, paper_id)
    if paper is None:
        raise HTTPException(404, 'Paper not found.')
    return paper


def chronological(db: Session) -> list[Paper]:
    return list(db.exec(select(Paper).order_by(Paper.year.asc().nulls_last(), Paper.title)))
