import re
from pathlib import Path
from threading import Lock

import pymupdf

from backend.config import settings
from backend.schemas import Metadata
from backend.pilot import identity, storage

# PyMuPDF cannot safely access documents from multiple threads at once.
pdf_lock = Lock()


def path_for(paper_id: str, *, fetch: bool = True) -> Path:
    if settings.pilot:
        path = identity.get().folder / f'{paper_id}.pdf'
        if fetch and not path.exists():
            path.write_bytes(storage('GET', paper_id))
        return path
    return settings.data_dir / 'papers' / f'{paper_id}.pdf'


def heading(page: pymupdf.Page) -> str:
    """Look for a multi-line heading above the abstract, excluding image bytes and running text."""
    blocks = page.get_text('dict', flags=pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES)['blocks']
    lines = []
    for block in blocks:
        for line in block.get('lines', []):
            if line['bbox'][1] > page.rect.height * 0.55 or not line['spans']:
                continue
            text = ''.join(span['text'] for span in line['spans']).strip()
            if any(c.isalpha() for c in text):
                lines.append((max(span['size'] for span in line['spans']), text, line['bbox']))
    if not lines:
        return ''
    start = max(range(len(lines)), key=lambda i: lines[i][0])
    size, title, box = lines[start]
    for next_size, text, next_box in lines[start + 1:]:
        if abs(next_size - size) > 0.5 or next_box[1] - box[3] > size or size <= 12:
            break
        title += ' ' + text
        box = next_box
    return title[:500]


def first_page_heading(paper_id: str) -> str:
    try:
        with pdf_lock, pymupdf.open(path_for(paper_id)) as doc:
            return heading(doc[0])
    except (OSError, RuntimeError, pymupdf.FileDataError):
        return ''


def parse_pdf(data: bytes, filename: str) -> tuple[Metadata, list[str]]:
    if b'%PDF-' not in data[:1024]:
        raise ValueError('Please choose a valid PDF.')
    with pdf_lock, pymupdf.open(stream=data, filetype='pdf') as doc:
        if doc.needs_pass or not doc.is_pdf or not 1 <= len(doc) <= 500:
            raise ValueError('Use an unlocked PDF with 1–500 pages.')
        pages = [page.get_text(sort=True).strip() for page in doc]
        if not any(pages):
            raise ValueError('No readable text. Run OCR on scanned pages before uploading.')
        info = doc.metadata
        title = info.get('title', '').strip()
        if title.casefold() in {'', 'untitled', 'untitled document'}:
            title = heading(doc[0]) or Path(filename).stem or 'Untitled'
        author = info.get('author', '').strip()
        year = re.search(r'(?<!\d)(?:19|20)\d{2}(?!\d)', pages[0][:1200])
        if not year:
            year = re.search(r'(?:19|20)\d{2}', info.get('creationDate', ''))
        return Metadata(title=title[:500], author=author[:250], year=int(year[0]) if year else None), pages


def chunk_page(number: int, page: str):
    """Yield one page's overlapping windows; overlaps stay on the same page so a
    citation always points to one page."""
    words = page.split()
    for start in range(0, len(words), 120):
        yield (number, ' '.join(words[start:start + 145]))
        if start + 145 >= len(words):
            break


def chunks(pages: list[str]) -> list[tuple[int, str]]:
    return [part for number, page in enumerate(pages, start=1) for part in chunk_page(number, page)]


def iter_page_texts(paper_id: str):
    """Yield (page_number, text) one page at a time for background indexing."""
    with pdf_lock, pymupdf.open(path_for(paper_id)) as doc:
        for number, page in enumerate(doc, start=1):
            yield (number, page.get_text(sort=True).strip())


def evidence(paper_id: str, fields: list[str]) -> str:
    """Sample the original text directly, reserving space for methods and results."""
    with pdf_lock, pymupdf.open(path_for(paper_id)) as doc:
        text = '\n'.join(page.get_text(sort=True) for page in doc)
    if len(text) <= 7000:
        return text
    terms = set(re.findall(r'\w{3,}', ' '.join(fields).lower())) | {'method', 'result', 'conclusion'}
    middle = [text[i:i + 800] for i in range(1800, len(text) - 1200, 800)]
    middle.sort(key=lambda block: sum(block.lower().count(term) for term in terms), reverse=True)
    return '\n…\n'.join([text[:1800], *middle[:5], text[-1200:]])
