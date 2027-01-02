"""Read PDFs. Functions that take a Path are safe to run in a worker process."""
import re
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from threading import Lock

import pymupdf

from backend.config import settings
from backend.pilot import identity, storage
from backend.schemas import Metadata

# PyMuPDF cannot safely access documents from multiple threads at once.
pdf_lock = Lock()
# The document's own order keeps two-column pages readable. Sorting by position would weave the
# columns together line by line and scramble every sentence.
READING_ORDER = pymupdf.TEXTFLAGS_TEXT | pymupdf.TEXT_DEHYPHENATE
WINDOW, STRIDE = 145, 120  # words; fits MiniLM's 256-token limit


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
            # "2 | Short report" is a running header, however large it is set.
            if any(c.isalpha() for c in text) and not re.match(r'\d+\s*\|', text):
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


def usable_title(title: str) -> bool:
    """Reject what publishing tools leave in PDF metadata: "22", "Microsoft Word - v3.docx"."""
    return (sum(c.isalpha() for c in title) > 3
            and not re.match(r'(?:untitled|microsoft word|type of the paper|\S+\.(?:docx?|pdf|indd|tex)$)', title, re.I))


def usable_author(author: str) -> str:
    """Drop publishers and default account names, which would otherwise be cited as people."""
    author = author.strip()
    return '' if re.fullmatch(r'mdpi|ieee|acm|elsevier|springer(?: nature)?|wiley|user|admin|administrator|author|unknown',
                              author, re.I) else author[:250]


def publication_year(first_page: str, created: str) -> int | None:
    latest = date.today().year + 1
    for text in (first_page[:1200], created):
        for match in re.findall(r'(?<!\d)(?:19|20)\d{2}(?!\d)', text):
            if int(match) <= latest:
                return int(match)
    return None


def inspect(data: bytes, filename: str) -> tuple[Metadata, int]:
    """Validate an upload and read its metadata from page one only, so uploads return quickly."""
    if b'%PDF-' not in data[:1024]:
        raise ValueError('Please choose a valid PDF.')
    with pdf_lock, pymupdf.open(stream=data, filetype='pdf') as doc:
        if doc.needs_pass or not doc.is_pdf or not 1 <= len(doc) <= 500:
            raise ValueError('Use an unlocked PDF with 1–500 pages.')
        info = doc.metadata
        title = (info.get('title') or '').strip()
        if not usable_title(title):
            title = heading(doc[0]) or Path(filename).stem or 'Untitled'
        created = re.sub(r'\D', '', info.get('creationDate') or '')[:4]
        return Metadata(title=title[:500], author=usable_author(info.get('author') or ''),
                        year=publication_year(doc[0].get_text(sort=True), created)), len(doc)


def abstract(doc: pymupdf.Document) -> str:
    """Find the abstract, falling back to the longest opening paragraph.

    Abstracts give the timeline and draft one compact, author-written summary per paper
    without spending a model call on each file.
    """
    blocks = [' '.join(block[4].split()) for page in doc.pages(0, min(2, len(doc)))
              for block in page.get_text('blocks', flags=READING_ORDER) if block[6] == 0]
    for i, block in enumerate(blocks):
        found = re.match(r'(?:abstract|a\s?b\s?s\s?t\s?r\s?a\s?c\s?t|summary)\b[\s:.—–-]*(.*)', block, re.I)
        if not found:
            continue
        text = found[1]
        for following in blocks[i + 1:i + 6]:
            if len(text) > 500 or re.match(r'(?:key\s?words|introduction|1\.?\s+introduction)\b', following, re.I):
                break
            text += ' ' + following
        text = re.split(r'\b(?:key\s?words)\b', text, maxsplit=1, flags=re.I)[0].strip()
        if len(text) > 150:
            return text[:1600]
    return max(blocks, key=len, default='')[:1600]


def read_text(path: Path) -> tuple[list[str], str, str]:
    """Return page texts, the abstract and the printed title."""
    with pymupdf.open(path) as doc:
        return [page.get_text(flags=READING_ORDER).strip() for page in doc], abstract(doc), heading(doc[0])


def chunk_page(number: int, page: str) -> Iterator[tuple[int, str]]:
    """Yield one page's overlapping windows; overlaps stay on the same page so a
    citation always points to one page."""
    words = page.split()
    for start in range(0, len(words), STRIDE):
        yield (number, ' '.join(words[start:start + WINDOW]))
        if start + WINDOW >= len(words):
            break


def chunks(pages: list[str]) -> list[tuple[int, str]]:
    return [part for number, page in enumerate(pages, start=1) for part in chunk_page(number, page)]
