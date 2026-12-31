"""Expand short [1] markers into full citations while tokens stream.

Asking a 3–4B model to copy "[Author et al., 2024, p. 12]" exactly is unreliable and slow. It
only has to write a number; the server, which knows the source, writes the citation.
"""
import re

# "[1]" and "[1, 3]" as instructed, plus "(Excerpt 1)", which small models drift into.
_NUMBERS = r'(\d{1,2}(?:\s*(?:[,;]|and)\s*\[?(?:excerpts?\s*)?\d{1,2}\]?)*)'
MARKER = re.compile(rf'\[\s*(?:excerpts?\s*)?{_NUMBERS}\s*\]|\(\s*(?:see\s+)?excerpts?\s*\[?{_NUMBERS}\]?\s*\)', re.I)
LONGEST = 40


class CitationStream:
    def __init__(self, sources: list[dict]):
        self.sources = sources
        self.used: list[dict] = []
        self._held = ''
        self._run: list[str] = []  # labels already shown since the last word of prose

    def _expand(self, match: re.Match) -> str:
        labels = []
        for number in re.findall(r'\d+', match[1] or match[2]):
            if 1 <= int(number) <= len(self.sources):
                source = self.sources[int(number) - 1]
                if source not in self.used:
                    self.used.append(source)
                # Several excerpts can share a page: "[1][3]" should not print one citation twice.
                if source['label'] not in self._run:
                    self._run.append(source['label'])
                    labels.append(source['label'])
        return ' '.join(labels)  # numbers that match no source are dropped, not shown as evidence

    def _render(self, text: str) -> str:
        shown, position = [], 0
        for match in MARKER.finditer(text):
            shown += [self._prose(text[position:match.start()]), self._expand(match)]
            position = match.end()
        return ''.join([*shown, self._prose(text[position:])])

    def _prose(self, text: str) -> str:
        if text.strip():
            self._run = []
        return text

    def feed(self, token: str) -> str:
        """Return text that is safe to show, holding back a marker that may still be incomplete."""
        text = self._held + token
        opened = max(text.rfind('('), text.rfind('['))
        if opened > 0 and text[opened] == '[' and text[:opened].rstrip().lower().endswith(('(excerpt', '(excerpts')):
            opened = text.rfind('(', 0, opened)
        incomplete = opened >= 0 and not re.search(r'[\])]', text[opened:]) and len(text) - opened < LONGEST
        self._held = text[opened:] if incomplete else ''
        return self._render(text[:opened] if incomplete else text)

    def finish(self) -> str:
        rest, self._held = self._held, ''
        return self._render(rest)
