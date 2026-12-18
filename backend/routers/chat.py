import json
import logging

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from backend.db.database import DB, chronological, require_paper
from backend.schemas import Question
from backend.services import chat_history, llm_client, rag, vector_store

router = APIRouter(prefix='/chat')


@router.get('/{paper_id}/history')
def history(paper_id: str, db: DB):
    require_paper(db, paper_id)
    return chat_history.messages(db, paper_id)


@router.delete('/{paper_id}/history', status_code=204)
def clear_history(paper_id: str, db: DB):
    require_paper(db, paper_id)
    chat_history.clear(db, paper_id)


@router.post('')
@router.post('/{paper_id}')
async def chat(body: Question, db: DB, paper_id: str | None = None):
    scope = [require_paper(db, paper_id)] if paper_id else chronological(db)
    if not scope:
        raise HTTPException(422, 'Upload a paper before asking a question.')
    if not (paper_id and rag.asks_for_title(body.question)) and not vector_store.ready():
        raise HTTPException(503, 'Install embeddings first: python -m backend.services.vector_store')
    model = llm_client.selected(db)
    exchange = None
    if paper_id:
        body.history = chat_history.recent(db, paper_id)
        exchange = chat_history.begin(db, paper_id, body.question)
    db.close()

    async def events():
        tokens = []
        sources = []
        visual = None
        error = 'Response interrupted.'
        try:
            async for event in rag.answer(body, {p.id: p for p in scope}, paper_id, model):
                if 'token' in event:
                    tokens.append(event['token'])
                if 'sources' in event:
                    sources = event['sources']
                if 'visual' in event:
                    visual = event['visual']
                yield f'data: {json.dumps(event)}\n\n'
            error = None
        except llm_client.ModelError as exc:
            error = str(exc)
        except Exception:
            logging.exception('Chat stream failed')
            error = 'Retrieval failed. Check the local index and server.'
        finally:
            if exchange:
                try:
                    chat_history.finish(db, exchange, ''.join(tokens), sources, error, visual)
                except Exception:
                    logging.exception('Could not save chat reply')
                    error = 'Could not save this response to chat history.'
        result = {'error': error} if error else {'done': True}
        yield f'data: {json.dumps(result)}\n\n'

    return StreamingResponse(events(), media_type='text/event-stream', headers={'Cache-Control': 'no-store'})
