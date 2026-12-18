from sqlmodel import Session, delete, select, update

from backend.db.models import ChatExchange
from backend.schemas import Turn


def messages(db: Session, paper_id: str) -> list[dict]:
    query = select(ChatExchange).where(ChatExchange.paper_id == paper_id).order_by(ChatExchange.created)
    history = []
    for row in db.exec(query):
        history.append({'role': 'user', 'content': row.question})
        reply = {'role': 'assistant', 'content': row.answer, 'sources': row.sources}
        if row.visual:
            reply['visual'] = row.visual
        if row.error:
            reply['error'] = row.error
        history.append(reply)
    return history


def recent(db: Session, paper_id: str) -> list[Turn]:
    """Keep the transcript complete, but only prompt with the last two successful exchanges."""
    query = (select(ChatExchange).where(ChatExchange.paper_id == paper_id, ChatExchange.error.is_(None))
             .order_by(ChatExchange.created.desc()).limit(2))
    turns = []
    for row in reversed(db.exec(query).all()):
        turns.append(Turn(role='user', content=row.question))
        turns.append(Turn(role='assistant', content=row.answer.strip()[:4000]))
    return turns


def begin(db: Session, paper_id: str, question: str) -> ChatExchange:
    # Even if the drawer closes mid-stream, preserve the question for retry.
    row = ChatExchange(paper_id=paper_id, question=question, error='Response interrupted.')
    db.add(row)
    db.commit()
    return row


def finish(db: Session, row: ChatExchange, answer: str, sources: list[dict], error: str | None,
           visual: dict | None = None) -> None:
    # An UPDATE cannot recreate a conversation cleared while the model was running.
    db.exec(update(ChatExchange).where(ChatExchange.id == row.id)
            .values(answer=answer, sources=sources, error=error, visual=visual))
    db.commit()


def clear(db: Session, paper_id: str) -> None:
    db.exec(delete(ChatExchange).where(ChatExchange.paper_id == paper_id))
    db.commit()
