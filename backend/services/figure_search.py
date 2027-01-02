"""Decide when a question wants a picture, and find it."""
import re

from sqlmodel import Session, select

from backend.db import database
from backend.db.models import FigureIndex, Paper
from backend.services import retrieval, vector_store

# SigLIP cosine similarities, which are small by design: 0.11 is the model's own 50% match point.
LOOKS_RIGHT, LOOKS_PLAUSIBLE = .09, .06
_number = re.compile(r'\b(?:fig(?:ure)?\.?|scheme|plate)\s*([a-z]?\d+[a-z]?)\b', re.I)
_visual = re.compile(r'\b(?:figs?\.?|figures?|illustrations?|diagrams?|graphs?|plots?|charts?|flowcharts?|'
                     r'images?|schematics?|visuals?|pictures?|photographs?)\b', re.I)
# Everyday words that only mean a picture when the user asks to be shown one.
_asked_to_see = re.compile(r'\b(?:show|find|give|get|display|see|any|there)\b.{0,40}\b(?:maps?|photos?|heat ?maps?|'
                           r'histograms?|micrographs?|screenshots?|scatter ?plots?|drawings?)\b', re.I)
_stop = set('''a an the is are was were in of for to from on at that this these it its with as by me i my
               show give get find extract display return retrieve copy fetch download see locate please can
               you could any all exact original pdf article paper study author proposed their our your core
               method demonstrate demonstrates showing describing illustrates about which contains where what
               there does provide illustrating depicting representing represents across papers here specific
               depicts structural overall main overview system model used research main key
               diagram image chart graph picture figure schematic flowchart illustration visual plot fig'''.split())
_aliases = {'architectural': 'architecture', 'architectures': 'architecture', 'framework': 'architecture',
            'structure': 'architecture', 'pipeline': 'workflow', 'flow': 'workflow', 'flowchart': 'workflow'}


def intent(question: str) -> str:
    has_visual = _visual.search(question)
    if _number.search(question) and re.search(r'\b(explain|describe|interpret|discuss|mean|means|read|understand|what does)\b', question, re.I):
        return 'explain'
    if (has_visual or 'architecture' in question.lower()) and re.search(
            r'^\s*(?:(?:can|could|would) you |please )*(?:generate|create|draw|sketch|reconstruct)\b', question, re.I):
        return 'diagram'
    if _number.search(question) or re.search(r'\b(show|give|find|extract|display|retrieve|fetch)\b.*\barchitecture\b', question, re.I):
        return 'figure'
    if _asked_to_see.search(question):
        return 'figure'
    if has_visual and not re.search(r'\b(explain|describe|discuss|segmentation|classification|neural network)\b', question, re.I):
        return 'figure'
    return 'text'


def _terms(text: str) -> set[str]:
    return {_aliases.get(word, word) for word in re.findall(r'[\w]+', text.casefold())
            if word not in _stop and not word.isnumeric()}


def describes_an_idea(question: str) -> bool:
    """False for "Figure 7" or "the main figure": they ask for an existing picture and name nothing to draw."""
    return not _number.search(question) and bool(_terms(question))


def named_papers(papers: dict[str, Paper], question: str) -> dict[str, Paper]:
    named = {key: p for key, p in papers.items() if any(
        name and len(name) > 3 and name.casefold() in question.casefold() for name in (p.title, p.filename))}
    return named or papers


def _describe(question: str, papers: dict[str, Paper]) -> str:
    """Reduce a request to what should be visible: "show me a map of Kenya" -> "a map of Kenya"."""
    text = question
    for paper in papers.values() if len(papers) == 1 else ():
        for name in (paper.title, paper.filename):
            if name and len(name) > 3:
                text = re.sub(re.escape(name), ' ', text, flags=re.I)
    text = re.sub(r'\b(?:can|could|would) you\b|\bplease\b|\b(?:show|give|find|get|fetch|display|retrieve|extract|'
                  r'locate|search|see|have|want|need)\b(?: me| us| for)?|\b(?:is|are) there\b|\bany\b|\bi\b|\?', ' ', text, flags=re.I)
    return ' '.join(text.split())


def catalogs(paper_ids: set[str]) -> dict[str, list[dict]]:
    with Session(database.workspace()) as db:
        rows = db.exec(select(FigureIndex).where(FigureIndex.paper_id.in_(paper_ids)))
        return {row.paper_id: row.items for row in rows}


def result(paper: Paper, idx: int, item: dict) -> dict:
    return {'paper_id': paper.id, 'page': item['page'], 'index': idx, 'title': paper.title,
            'caption': item['caption'], 'native': bool(item['xref'])}


def numbered(question: str, papers: dict[str, Paper]) -> list[dict]:
    wanted = _number.search(question)[1].casefold()
    found = []
    for paper_id, items in catalogs(set(papers)).items():
        for idx, item in enumerate(items):
            match = _number.search(item['caption'])
            if match and match[1].casefold() == wanted:
                found.append(result(papers[paper_id], idx, item))
    return found


def find(question: str, papers: dict[str, Paper], paper_id: str | None, limit: int = 4) -> list[dict]:
    """Rank figures by what they look like and by what their captions say.

    Nearest-neighbour search always returns something, so a figure is only shown when its
    pixels or its caption independently support the request.
    """
    if _number.search(question):
        return numbered(question, papers)[:limit]
    scope = paper_id or (next(iter(papers)) if len(papers) == 1 else None)
    description = _describe(question, papers)
    seen = vector_store.nearest_figures(description, scope, 40)
    worded = {(hit[0], hit[1]) for hit in retrieval.by_keyword(description, scope, 'figure', 40)}
    keys = {key for key in seen.keys() | worded if key[0] in papers}
    figures = catalogs({key[0] for key in keys})
    wanted = _terms(description)
    ranked = []
    for key in keys:
        items = figures.get(key[0], [])
        if key[1] >= len(items):
            continue
        item = items[key[1]]
        words = _terms(f"{item['caption']} {item['labels']}")
        if {'encoder', 'decoder'} <= words or {'input', 'output', 'layer'} <= words:
            words.add('architecture')
        coverage = len(wanted & words) / max(1, len(wanted))
        likeness = seen.get(key, 0)
        if coverage > .5 or likeness >= LOOKS_RIGHT or (coverage and likeness >= LOOKS_PLAUSIBLE):
            ranked.append((likeness * 10 + coverage, key, item))
    if not ranked and not wanted and scope in papers:
        # "Show the main figure" describes nothing to search for, so offer the paper's captioned figures.
        items = catalogs({scope}).get(scope, [])
        return [result(papers[scope], idx, item) for idx, item in enumerate(items) if item['caption']][:limit]
    ranked.sort(key=lambda entry: entry[0], reverse=True)
    return [result(papers[key[0]], key[1], item) for _, key, item in ranked[:limit]]
