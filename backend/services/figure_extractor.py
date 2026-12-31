"""Locate illustrations in PDF coordinates so exports always use the source page."""
import re
from pathlib import Path

import pymupdf as pdf

from backend.services.pdf_processor import path_for, pdf_lock

CAPTION = re.compile(r'^\s*(?:fig(?:ure)?\.?|scheme|plate)\s*([A-Z]?\d+[a-z]?)\b', re.I)


def _overlap(a: pdf.Rect, b: pdf.Rect) -> float:
    return max(0, min(a.x1, b.x1) - max(a.x0, b.x0)) / max(1, min(a.width, b.width))


def _page_items(page: pdf.Page) -> list[dict]:
    lines = []
    for block in page.get_text('dict', flags=pdf.TEXTFLAGS_DICT & ~pdf.TEXT_PRESERVE_IMAGES)['blocks']:
        for line in block.get('lines', []):
            text = ''.join(span['text'] for span in line['spans']).strip()
            if text:
                lines.append((pdf.Rect(line['bbox']), text))
    captions = [(rect, text) for rect, text in lines if CAPTION.match(text)
                and not re.search(r'\d+\s+(shows|presents|illustrates|depicts|is)\b', text, re.I)]
    regions = []
    for image in page.get_image_info(xrefs=True):
        box = pdf.Rect(image['bbox']) & (page.rect * page.derotation_matrix)
        if box.width >= 42 and box.height >= 28 and box.get_area() < page.rect.get_area() * .91:
            regions.append((box, image['xref']))
    # Vector diagrams are frequently many paths, arrows and text spans, with no image object.
    # Dense scatter plots can hold 100k paths; a sample is enough to find their outline.
    drawings = page.get_drawings()
    drawings = drawings[::len(drawings) // 4000 + 1]
    for box in page.cluster_drawings(drawings=drawings, x_tolerance=14, y_tolerance=14):
        if box.width >= 45 and box.height >= 24 and box.get_area() < page.rect.get_area() * .88:
            regions.append((box, 0))

    groups = {}
    for i, (box, xref) in enumerate(regions):
        candidates = []
        for j, (cap, _) in enumerate(captions):
            if _overlap(box, cap) < .24:
                continue
            gap = cap.y0 - box.y1
            if -3 <= gap <= 150:
                candidates.append((gap, j))
            elif 0 <= box.y0 - cap.y1 <= 32:
                candidates.append((box.y0 - cap.y1 + 35, j))
        key = min(candidates)[1] if candidates else -1 - i
        groups.setdefault(key, []).append((box, xref))

    items = []
    for key, parts in groups.items():
        box = pdf.Rect(parts[0][0])
        for part, _ in parts[1:]:
            box |= part
        caption = ''
        if key >= 0:
            cap, caption = captions[key]
            bottom = cap.y1
            for rect, text in sorted(lines, key=lambda pair: pair[0].y0):
                if 0 <= rect.y0 - bottom <= 3 and abs(rect.x0 - cap.x0) < 15 and len(caption) < 300:
                    caption += ' ' + text
                    bottom = rect.y1
        elif box.width < 80 or box.height < 45:
            continue
        labels = []
        for rect, text in lines:
            if CAPTION.match(text) or len(text) > 85:
                continue
            if (box + (-5, -5, 5, 5)).contains(rect.tl) and rect.x1 < box.x1 + 12:
                labels.append(text)
                box |= rect
        xref = parts[0][1] if len(parts) == 1 and not labels else 0
        items.append({'page': page.number + 1, 'rect': list(box), 'xref': xref,
                      'caption': caption[:500], 'labels': ' '.join(labels)[:1200],
                      'raster': any(ref for _, ref in parts)})
    return items


def _crop(page: pdf.Page, item: dict, longest: int, scale: float) -> bytes:
    box = pdf.Rect(item['rect'])
    if not item['xref']:
        box += (-3, -3, 3, 3)
    box = box * page.rotation_matrix & page.rect
    scale = min(scale, longest / max(1, box.width, box.height))
    return page.get_pixmap(matrix=pdf.Matrix(scale, scale), clip=box, annots=False).tobytes('png')


def scan(path: Path, previews_wanted: bool = True) -> tuple[list[dict], list[bytes]]:
    """Return every figure and, for the image encoder, a small preview of each."""
    items, previews = [], []
    with pdf.open(path) as doc:
        for page in doc:
            for item in _page_items(page):
                items.append(item)
                if previews_wanted:
                    previews.append(_crop(page, item, 448, 1.5))
    # MuPDF otherwise keeps up to 256 MB of decoded fonts and images after the file is closed.
    pdf.TOOLS.store_shrink(100)
    return items, previews


def preview(paper_id: str, item: dict, longest: int) -> bytes:
    with pdf_lock, pdf.open(path_for(paper_id)) as doc:
        return _crop(doc[item['page'] - 1], item, longest, 2)


def export(paper_id: str, item: dict, original: bool) -> tuple[bytes, str, str]:
    with pdf_lock, pdf.open(path_for(paper_id)) as doc:
        if original and item['xref']:
            image = doc.extract_image(item['xref'])
            ext = image['ext']
            if ext in {'png', 'jpeg', 'jpg', 'jpx', 'tiff', 'bmp', 'webp'}:
                return image['image'], f'image/{ext}', ext
        page = doc[item['page'] - 1]
        return _crop(page, item, 3600, 4), 'image/png', 'png'
