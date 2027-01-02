"""Turn one question into a stream of events: status, sources, visual, token, stats."""
import base64
import re
import time
from collections.abc import AsyncIterator

from starlette.concurrency import run_in_threadpool

from backend.config import settings
from backend.db.models import Paper
from backend.schemas import Question
from backend.services import (diagrams, figure_extractor, figure_search, llm_client, pdf_processor, prompts,
                              retrieval)
from backend.services.citations import CitationStream


def asks_for_title(question: str) -> bool:
    """Answer simple identity requests directly; leave compound/content questions to retrieval."""
    words = set(re.findall(r'\w+', question.casefold()))
    if not words.intersection({'name', 'filename', 'title', 'called', 'titled', 'named'}):
        return False
    return words.issubset(set(
        'a an the its s of for from out in on and or this that my your i me it here is was does are '
        'what whats how which do can could you would please just only give tell show find get extract '
        'read retrieve identify provide list print full exact original actual uploaded attached current '
        'selected given above following research paper pdf document file article study report publication '
        'name filename title called titled named'.split()))


async def identity(paper: Paper) -> str:
    heading = await run_in_threadpool(pdf_processor.first_page_heading, paper.id)
    lines = [f'**Paper title:** {paper.title}']
    if heading and heading.casefold() != paper.title.casefold():
        lines.append(f'**First-page heading:** {heading}')
    lines.append('**PDF filename:** ' + (paper.filename or 'Not recorded for this upload.'))
    return '\n\n'.join(lines)


def cite(hits: list[retrieval.Hit], papers: dict[str, Paper], size: int) -> tuple[list[dict], list[dict]]:
    """Pair each excerpt with its source. Both lists share an order: excerpt N is source N."""
    excerpts, sources = [], []
    for paper_id, _, page, text in hits:
        if paper_id not in papers:
            continue
        label = f'[{papers[paper_id].citation}, p. {page}]'
        excerpts.append({'n': len(excerpts) + 1, 'year': papers[paper_id].year, 'citation': label, 'text': text[:size]})
        sources.append({'paper_id': paper_id, 'page': page, 'label': label})
    return excerpts, sources


def unique(items: list[dict]) -> list[dict]:
    return [item for i, item in enumerate(items) if item not in items[:i]]


async def show_figures(body: Question, papers: dict[str, Paper], paper_id: str | None,
                       model: str | None = None) -> AsyncIterator[dict]:
    """Show matching figures. Given a model, draw a flowchart when nothing matches instead of only offering one."""
    yield {'status': 'Looking through figures'}
    matches = await run_in_threadpool(figure_search.find, body.question, papers, paper_id)
    if matches:
        yield {'visual': {'kind': 'figures', 'items': matches}}
        count = 'Here is the closest figure' if len(matches) == 1 else f'Here are the {len(matches)} closest figures'
        yield {'token': f'{count} in {"this paper" if paper_id else "your library"}.'}
        return
    pending = sum(paper.status in {'queued', 'figures'} for paper in papers.values())
    nothing = f'No figure in {"this paper" if paper_id else "your library"} matches that closely enough.'
    # An unread paper may still hold the right figure, so only draw once every paper has been searched.
    if model and not pending and figure_search.describes_an_idea(body.question):
        async for event in draw(body, papers, paper_id, model, nothing + ' '):
            yield event
        return
    yield {'visual': {'kind': 'missing'}}  # the reply then offers a button to draw it
    note = f' {pending} papers are still having their figures indexed.' if pending else ''
    yield {'token': f'{nothing}{note} '
                    'I can sketch the idea as a flowchart based on the text instead.'}


async def explain_figure(body: Question, papers: dict[str, Paper], model: str) -> AsyncIterator[dict]:
    if body.figure:
        catalog = await run_in_threadpool(figure_search.catalogs, {body.figure.paper_id})
        items = catalog.get(body.figure.paper_id, [])
        if body.figure.paper_id not in papers or body.figure.index >= len(items):
            raise llm_client.ModelError('That figure is no longer available.')
        match = figure_search.result(papers[body.figure.paper_id], body.figure.index, items[body.figure.index])
    else:
        only = next(iter(papers)) if len(papers) == 1 else None
        found = await run_in_threadpool(figure_search.find, body.question, papers, only)
        if not found:
            async for event in show_figures(body, papers, only):
                yield event
            return
        match = found[0]
        items = (await run_in_threadpool(figure_search.catalogs, {match['paper_id']}))[match['paper_id']]
    yield {'visual': {'kind': 'figures', 'items': [match]}}
    paper = papers[match['paper_id']]
    label = f"[{paper.citation}, p. {match['page']}]"
    yield {'sources': [{'paper_id': paper.id, 'page': match['page'], 'label': label}]}
    seeing = await llm_client.vision_model(model)
    if not seeing:
        raise llm_client.ModelError('No installed model can read images. Add Qwen3-VL in Settings to explain figures.')
    yield {'status': 'Reading the figure'}
    image = await run_in_threadpool(figure_extractor.preview, paper.id, items[match['index']], 768)
    request = f'Paper: {paper.title}\nCaption: {match["caption"] or "none"}\nQuestion: {body.question}'
    content = [{'type': 'image_url', 'image_url': {'url': 'data:image/png;base64,' + base64.b64encode(image).decode()}},
               {'type': 'text', 'text': request}]
    async for token in llm_client.stream([{'role': 'system', 'content': prompts.FIGURE},
                                          {'role': 'user', 'content': content}], model=seeing):
        yield {'token': token}
    yield {'token': f'\n\n{label}'}


async def draw(body: Question, papers: dict[str, Paper], paper_id: str | None, model: str,
               intro: str = '') -> AsyncIterator[dict]:
    yield {'status': 'Reading the relevant passages'}
    scope = paper_id or (next(iter(papers)) if len(papers) == 1 else None)
    hits = await run_in_threadpool(retrieval.search, body.question, scope)
    excerpts, sources = cite(hits, papers, 1000)
    yield {'status': 'Sketching the flowchart'}
    title, links = await diagrams.generate(body.question, excerpts, model)
    if not links:
        yield {'token': f'{intro}The text does not cover this idea well enough to draw it. Try naming the components you '
                        'have in mind, or ask inside a specific paper.'}
        return
    cited = {link['citation'] for link in links if link['citation']}
    yield {'sources': unique([source for source in sources if source['label'] in cited])}
    yield {'visual': {'kind': 'diagram', 'title': title, 'links': links}}
    yield {'token': f'{intro}**{title}.** This is a generated sketch, not a figure from a paper. '
                    f'{sum(bool(link["citation"]) for link in links)} of {len(links)} steps are quoted from the text; '
                    'dashed arrows are inferred.'}


async def answer(body: Question, papers: dict[str, Paper], thread: str, model: str,
                 history: list[dict]) -> AsyncIterator[dict]:
    started = time.perf_counter()
    paper_id = thread if thread in papers else None
    mode = figure_search.intent(body.question) if body.mode == 'auto' else body.mode
    if mode != 'text':
        papers = figure_search.named_papers(papers, body.question)
        events = {'figure': lambda: show_figures(body, papers, paper_id, None if settings.pilot else model),
                  'explain': lambda: explain_figure(body, papers, model),
                  'diagram': lambda: draw(body, papers, paper_id, model)}[mode]
        async for event in events():
            yield event
        return
    if paper_id and asks_for_title(body.question):
        yield {'sources': [{'paper_id': paper_id, 'page': 1, 'label': 'Open first page'}]}
        yield {'token': await identity(papers[paper_id])}
        return

    previous = next((turn['content'] for turn in reversed(history) if turn['role'] == 'user'), None)
    query = retrieval.with_context(body.question, previous)
    if thread == 'timeline':
        hits = await run_in_threadpool(retrieval.across_time, query, papers)
        excerpts, sources = cite(hits, papers, 650)
    else:
        hits = await run_in_threadpool(retrieval.search, query, paper_id)
        excerpts, sources = cite(hits, papers, 950)
    if not sources:
        raise llm_client.ModelError('No matching passages found. Papers may still be indexing, or need a year for the timeline.')
    searched = time.perf_counter()
    yield {'sources': unique(sources)}
    yield {'status': f'Reading {len(excerpts)} passages from {len({s["paper_id"] for s in sources})} papers'}

    # Plain numbered text costs fewer tokens than JSON and shows the exact marker to repeat.
    # The full citation stays on the server.
    if paper_id:
        paper = papers[paper_id]
        header = f'Paper: {paper.title} ({paper.author or "author unknown"}, {paper.year or "undated"})'
        evidence = [header, *(f"[{e['n']}] {e['text']}" for e in excerpts)]
    else:
        evidence = [f"[{e['n']}] ({papers[source['paper_id']].title[:90]}, {e['year'] or 'undated'}) {e['text']}"
                    for e, source in zip(excerpts, sources)]
    system = prompts.PAPER if paper_id else prompts.TIMELINE if thread == 'timeline' else prompts.LIBRARY
    messages = [{'role': 'system', 'content': system}, *history,
                {'role': 'user', 'content': '\n\n'.join(evidence) + '\n\nQuestion: ' + body.question}]
    citations = CitationStream(sources)
    first = None
    text = ''
    async for token in llm_client.stream(messages, model=model):
        first = first or time.perf_counter()
        if shown := citations.feed(token):
            text += shown
            yield {'token': shown}
    if shown := citations.finish():
        text += shown
        yield {'token': shown}
    if not text.strip():
        raise llm_client.ModelError('The model returned an empty answer. Try again or choose another model.')
    used = [source for source in unique(sources) if source['label'] in text]
    if used:
        yield {'sources': used}
    else:
        yield {'token': '\n\nThis answer cites no passage. Check it against the sources below.'}
    yield {'stats': {'search_ms': round((searched - started) * 1000), 'first_token_ms': round((first - started) * 1000),
                     'total_ms': round((time.perf_counter() - started) * 1000), 'model': model}}
