import re
from threading import Lock

from sqlmodel import Session

from backend.db import database
from backend.db.models import FigureIndex, Paper
from backend.services import figure_extractor, vector_store

_index_lock = Lock()
_number = re.compile(r'\b(?:fig(?:ure)?\.?|scheme|plate)\s*([a-z]?\d+[a-z]?)\b', re.I)
_visual = re.compile(r'\b(?:figs?\.?|figures?|illustrations?|diagrams?|graphs?|plots?|charts?|flowcharts?|'
                     r'images?|schematics?|visuals?|pictures?|photographs?)\b', re.I)
_stop = set('''a an the is are was were in of for to from on at that this these it its with as by me i my
               show give get find extract display return retrieve copy fetch download see locate please can
               you could any all exact original pdf article paper study author proposed their our your core
               method demonstrate demonstrates showing describing illustrates about which contains where what
               there does provide illustrating depicting representing represents across papers here specific
               depicts structural overall main overview system model used research
               diagram image chart graph picture figure schematic flowchart illustration visual plot fig'''.split())
_aliases = {'architectural': 'architecture', 'architectures': 'architecture', 'framework': 'architecture',
            'structure': 'architecture', 'pipeline': 'workflow', 'flow': 'workflow', 'flowchart': 'workflow'}


def intent(question: str) -> str:
    has_visual = _visual.search(question)
    if (has_visual or 'architecture' in question.lower()) and re.search(
            r'^\s*(?:(?:can|could|would) you |please )*(?:generate|create|draw|sketch|reconstruct)\b', question, re.I):
        return 'diagram'
    if _number.search(question) or re.search(r'\b(show|give|find|extract|display|retrieve|fetch)\b.*\barchitecture\b', question, re.I):
        return 'figure'
    if has_visual and not re.search(r'\b(explain|describe|discuss|segmentation|classification|neural network)\b', question, re.I):
        return 'figure'
    return 'text'


def _terms(text: str) -> set[str]:
    return {_aliases.get(word, word) for word in re.findall(r'[\w]+', text.casefold())
            if word not in _stop and not word.isnumeric()}


def _catalog(paper_id: str) -> list[dict]:
    # Lazy indexing works for libraries uploaded before figure search existed, including empty results.
    with _index_lock, Session(database.workspace()) as db:
        cached = db.get(FigureIndex, paper_id)
        if cached:
            return cached.items
        db.close()
        items = figure_extractor.scan(paper_id)
        if not db.get(Paper, paper_id):
            return []
        vector_store.index_figures(paper_id, items)
        db.add(FigureIndex(paper_id=paper_id, items=items))
        db.commit()
        return items


def named_papers(papers: dict[str, Paper], question: str) -> dict[str, Paper]:
    named = {key: p for key, p in papers.items() if any(
        name and len(name) > 3 and name.casefold() in question.casefold() for name in (p.title, p.filename))}
    return named or papers


def find(question: str, papers: dict[str, Paper], paper_id: str | None) -> list[dict]:
    catalogs = {key: _catalog(key) for key in papers}
    if not any(catalogs.values()):
        return []
    scores = vector_store.figure_scores(question, paper_id)
    number = _number.search(question)
    ranked = []
    for key, items in catalogs.items():
        paper = papers[key]
        query = question.casefold()
        for name in (paper.title, paper.filename):
            if name and len(name) > 3:
                query = query.replace(name.casefold(), '')
        terms = _terms(_visual.sub(' ', query))
        if not terms and re.search(r'\bflow\s?chart\b', query):
            terms.add('workflow')
        for idx, item in enumerate(items):
            caption = item['caption']
            if number:
                match = _number.search(caption)
                if not match or match[1].casefold() != number[1].casefold():
                    continue
            words = _terms(caption + ' ' + item['labels'])
            if {'encoder', 'decoder'} <= words or {'input', 'output', 'layer'} <= words:
                words.add('architecture')
            similarity = scores.get((key, idx), 0)
            coverage = len(terms & words) / max(1, len(terms))
            # Nearest-neighbor search always returns something. Require independent evidence
            # for topical requests instead of using an unrelated figure as a fallback.
            if not number and terms and (not coverage or (coverage < .5 and similarity < .48)
                                         or ('architecture' in terms and 'architecture' not in words)):
                continue
            score = similarity + coverage + .2 * len(terms & _terms(caption))
            ranked.append((score, {'paper_id': key, 'page': item['page'], 'index': idx,
                                   'title': paper.title, 'caption': caption, 'native': bool(item['xref'])}))
    ranked.sort(key=lambda pair: pair[0], reverse=True)
    return [result for _, result in ranked[:5]]
