"""Saved conversations. A thread is 'library', 'timeline' or a paper id."""
from sqlmodel import Session, delete, select, update

from backend.db.models import Exchange

SHARED = {'library', 'timeline'}


def messages(db: Session, thread: str) -> list[dict]:
    history = []
    for row in db.exec(select(Exchange).where(Exchange.thread == thread).order_by(Exchange.created)):
        history.append({'role': 'user', 'content': row.question})
        reply = {'role': 'assistant', 'content': row.answer, 'sources': row.sources}
        if row.visual:
            reply['visual'] = row.visual
        if row.error:
            reply['error'] = row.error
        history.append(reply)
    return history


def recent(db: Session, thread: str) -> list[dict]:
    """The transcript is kept in full, but only the last two good exchanges fit a small context."""
    rows = db.exec(select(Exchange).where(Exchange.thread == thread, Exchange.error.is_(None))
                   .order_by(Exchange.created.desc()).limit(2)).all()
    return [turn for row in reversed(rows) for turn in (
        {'role': 'user', 'content': row.question[:750]},
        {'role': 'assistant', 'content': row.answer.strip()[:750] or '(no answer)'})]


def threads(db: Session) -> list[str]:
    return list(db.exec(select(Exchange.thread).distinct()))


def begin(db: Session, thread: str, question: str) -> Exchange:
    # Save the question first: closing the window mid-answer must not lose it.
    row = Exchange(thread=thread, paper_id=None if thread in SHARED else thread, question=question,
                   error='Response interrupted.')
    db.add(row)
    db.commit()
    return row


def finish(db: Session, row: Exchange, answer: str, sources: list[dict], error: str | None,
           visual: dict | None = None) -> None:
    # An UPDATE cannot recreate a conversation cleared while the model was running.
    db.exec(update(Exchange).where(Exchange.id == row.id)
            .values(answer=answer, sources=sources, error=error, visual=visual))
    db.commit()


def clear(db: Session, thread: str) -> None:
    db.exec(delete(Exchange).where(Exchange.thread == thread))
    db.commit()
