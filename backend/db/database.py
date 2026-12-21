from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, HTTPException
from functools import lru_cache
from threading import Lock

from sqlalchemy import event, inspect, text
from sqlalchemy.schema import CreateSchema
from sqlmodel import Session, SQLModel, create_engine, select

from backend.config import settings
from backend.db.models import Paper
from backend.pilot import identity

engine = create_engine(f'sqlite:///{settings.data_dir / "litflow.db"}',
                       connect_args={'check_same_thread': False})


@event.listens_for(engine, 'connect')
def enable_cascades(connection, _record):
    connection.execute('PRAGMA foreign_keys=ON')


def initialize() -> None:
    if settings.pilot:
        return
    (settings.data_dir / 'papers').mkdir(exist_ok=True, parents=True)
    SQLModel.metadata.create_all(engine)
    # Existing libraries stored a UUID on disk and never recorded the upload name.
    with engine.begin() as connection:
        if 'filename' not in {col['name'] for col in inspect(connection).get_columns('paper')}:
            connection.exec_driver_sql('ALTER TABLE paper ADD COLUMN filename VARCHAR')
        if 'visual' not in {col['name'] for col in inspect(connection).get_columns('chatexchange')}:
            connection.exec_driver_sql('ALTER TABLE chatexchange ADD COLUMN visual JSON')
        if 'indexed_at' not in {col['name'] for col in inspect(connection).get_columns('paper')}:
            connection.exec_driver_sql('ALTER TABLE paper ADD COLUMN indexed_at DATETIME')


@event.listens_for(Session, 'after_begin')
def use_workspace_schema(_session, _transaction, connection) -> None:
    # Foreign keys stay unqualified in SQLModel metadata, so scope search_path for
    # each transaction instead of rewriting table names. Every object resolves inside
    # the caller's schema; the schema name comes only from an authenticated UUID.
    if settings.pilot and connection.dialect.name == 'postgresql':
        connection.exec_driver_sql(f'SET LOCAL search_path TO {identity.get().schema}')


@lru_cache(maxsize=1)
def postgres():
    url = settings.database_url.get_secret_value().replace('postgresql://', 'postgresql+psycopg://', 1)
    return create_engine(url, pool_size=4, max_overflow=2, pool_pre_ping=True,
                         connect_args={'prepare_threshold': None})


def workspace():
    return postgres() if settings.pilot else engine


_provision_lock = Lock()
_ready = set()


def provision():
    schema = identity.get().schema
    with _provision_lock:
        if schema in _ready:
            return
        with postgres().begin() as conn:
            conn.execute(CreateSchema(schema, if_not_exists=True))
            conn.exec_driver_sql(f'SET LOCAL search_path TO {schema}')
            SQLModel.metadata.create_all(conn)
            conn.execute(text('''CREATE TABLE IF NOT EXISTS chunks (
                paper_id text, kind text, idx integer, page integer, body text,
                embedding extensions.vector(384), PRIMARY KEY(paper_id,kind,idx))'''))
            conn.execute(text('CREATE TABLE IF NOT EXISTS usage (day date PRIMARY KEY, requests int)'))
            conn.execute(text('ALTER TABLE paper ADD COLUMN IF NOT EXISTS indexed_at TIMESTAMP'))
        _ready.add(schema)


def reserve() -> bool:
    schema = identity.get().schema
    with postgres().begin() as conn:
        return conn.execute(text(f'''INSERT INTO {schema}.usage AS u VALUES ((now() AT TIME ZONE 'UTC')::date, 1)
            ON CONFLICT(day) DO UPDATE SET requests=u.requests+1
            WHERE u.requests < :limit RETURNING requests'''), {'limit': settings.daily_generations}).first() is not None


def session() -> Iterator[Session]:
    with Session(workspace(), expire_on_commit=False) as db:
        yield db


DB = Annotated[Session, Depends(session)]


def require_paper(db: Session, paper_id: str) -> Paper:
    paper = db.get(Paper, paper_id)
    if paper is None:
        raise HTTPException(404, 'Paper not found.')
    return paper


def chronological(db: Session) -> list[Paper]:
    return list(db.exec(select(Paper).order_by(Paper.year.asc().nulls_last(), Paper.title)))
