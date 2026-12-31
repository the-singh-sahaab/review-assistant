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
    # Readers must not block while indexing workers write.
    connection.execute('PRAGMA journal_mode=WAL')
    connection.execute('PRAGMA busy_timeout=10000')


def initialize() -> None:
    if settings.pilot:
        return
    (settings.data_dir / 'papers').mkdir(exist_ok=True, parents=True)
    SQLModel.metadata.create_all(engine)
    with engine.begin() as connection:
        existing = {col['name'] for col in inspect(connection).get_columns('paper')}
        for name, kind in PAPER_UPGRADES.items():
            if name not in existing:
                connection.exec_driver_sql(f'ALTER TABLE paper ADD COLUMN {name} {kind}')
        connection.exec_driver_sql("""CREATE VIRTUAL TABLE IF NOT EXISTS passages USING fts5(
            body, paper_id UNINDEXED, kind UNINDEXED, idx UNINDEXED, page UNINDEXED,
            tokenize='porter unicode61')""")
        adopt_paper_chats(connection)


# Columns added since the first release, so existing libraries open without a migration tool.
PAPER_UPGRADES = {
    'filename': 'VARCHAR',
    'indexed_at': 'TIMESTAMP',
    'index_version': 'INTEGER NOT NULL DEFAULT 0',
    'index_error': 'VARCHAR',
    'abstract': "VARCHAR NOT NULL DEFAULT ''",
}


def adopt_paper_chats(connection) -> None:
    """Move conversations from the old paper-only table into threads, then retire it."""
    tables = inspect(connection)
    if not tables.has_table('chatexchange'):
        return
    visual = 'visual' if 'visual' in {c['name'] for c in tables.get_columns('chatexchange')} else 'NULL'
    connection.exec_driver_sql(f"""INSERT INTO exchange
        (id, thread, paper_id, question, answer, sources, visual, error, created)
        SELECT id, paper_id, paper_id, question, answer, sources, {visual}, error, created FROM chatexchange""")
    connection.exec_driver_sql('DROP TABLE chatexchange')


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
            conn.execute(text("CREATE INDEX IF NOT EXISTS chunks_words ON chunks USING gin(to_tsvector('english', body))"))
            for name, kind in PAPER_UPGRADES.items():
                conn.exec_driver_sql(f'ALTER TABLE paper ADD COLUMN IF NOT EXISTS {name} {kind}')
            adopt_paper_chats(conn)
            settle_hosted_papers(conn)
        _ready.add(schema)


def settle_hosted_papers(connection) -> None:
    """Give every paper a final state the first time a workspace opens after a restart.

    Small hosts cannot re-index a whole library, so papers from the first release keep their
    passages and borrow page one as an abstract. Anything else still unfinished was
    cut off by the restart, because hosted indexing runs inside this process.
    """
    connection.exec_driver_sql("""UPDATE paper SET index_version = 1,
        abstract = COALESCE((SELECT left(string_agg(body, ' ' ORDER BY idx), 1500) FROM chunks
                             WHERE paper_id = paper.id AND kind = 'text' AND page = 1), '')
        WHERE index_version = 0 AND index_error IS NULL AND abstract = '' AND indexed_at IS NOT NULL
        AND EXISTS (SELECT 1 FROM chunks WHERE paper_id = paper.id AND kind = 'text')""")
    connection.exec_driver_sql("""UPDATE paper SET index_error = 'Indexing was interrupted. Retry to finish it.'
        WHERE index_version = 0 AND index_error IS NULL""")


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
