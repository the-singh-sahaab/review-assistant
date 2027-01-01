import json
import logging

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from starlette.concurrency import run_in_threadpool

from backend.db.database import DB, chronological, require_paper
from backend.schemas import Question
from backend.services import chat_history, llm_client, rag, vector_store

router = APIRouter(prefix='/chat')


def require_thread(db: DB, thread: str) -> None:
    if thread not in chat_history.SHARED:
        require_paper(db, thread)


@router.get('/threads')
def threads(db: DB):
    """Which conversations have saved messages, so the library can mark them."""
    return chat_history.threads(db)


@router.get('/{thread}/history')
def history(thread: str, db: DB):
    require_thread(db, thread)
    return chat_history.messages(db, thread)


@router.delete('/{thread}/history', status_code=204)
def clear_history(thread: str, db: DB):
    require_thread(db, thread)
    chat_history.clear(db, thread)


@router.post('/{thread}')
async def chat(thread: str, body: Question, db: DB):
    """Stream one reply. `thread` is 'library', 'timeline' or a paper id."""
    require_thread(db, thread)
    papers = {p.id: p for p in ([require_paper(db, thread)] if thread not in chat_history.SHARED else chronological(db))}
    if not papers:
        raise HTTPException(422, 'Upload a paper before asking a question.')
    if thread in papers and not papers[thread].searchable and not rag.asks_for_title(body.question):
        raise HTTPException(409, papers[thread].index_error or 'This paper is still being read. Try again in a few seconds.')
    if not (thread in papers and rag.asks_for_title(body.question)):
        if problem := await run_in_threadpool(vector_store.problem):
            raise HTTPException(503, problem)
    model = llm_client.selected(db)
    past = chat_history.recent(db, thread)
    exchange = chat_history.begin(db, thread, body.question)
    db.close()  # Don't hold a connection open during inference.

    async def events():
        tokens = []
        sources = []
        visual = None
        error = 'Response interrupted.'
        try:
            async for event in rag.answer(body, papers, thread, model, past):
                if 'token' in event:
                    tokens.append(event['token'])
                sources = event.get('sources', sources)
                visual = event.get('visual', visual)
                yield f'data: {json.dumps(event)}\n\n'
            error = None
        except llm_client.ModelError as exc:
            error = str(exc)
        except Exception:
            logging.exception('Chat stream failed')
            error = 'Search failed. Check the server log.'
        finally:
            # Also runs when the reader disconnects, so a partial reply is still saved.
            try:
                chat_history.finish(db, exchange, ''.join(tokens), sources, error, visual)
            except Exception:
                logging.exception('Could not save chat reply')
                error = 'Could not save this response to chat history.'
        result = {'error': error} if error else {'done': True}
        yield f'data: {json.dumps(result)}\n\n'

    return StreamingResponse(events(), media_type='text/event-stream', headers={'Cache-Control': 'no-store'})
