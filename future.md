# LitFlow roadmap

## 1. Improve structural and flow diagrams

- Let the reviewer change the direction of a flow, group related components, and edit labels or connections before exporting.
- Show the supporting passage when a reviewer selects a connection. Flag ambiguous directions and distinguish inferred steps from explicit claims.
- Compare layouts on papers with branching, parallel and feedback paths. Check the exported diagram at publication size for overlapping labels, clipped arrows and legibility in grayscale.

## 2. Shorten response times

- Measure time to first token, retrieval time, figure indexing time and total generation time separately. Compare cold and warm runs with the same model, hardware and PDF collection.
- Reuse OCR results across repeated images, index figures in the background when idle, and let an interactive request take priority.
- Track median and slowest 5% of requests alongside retrieval accuracy. Keep benchmarks local and exclude document text from logs.

## 3. Animate work in progress

- Distinguish indexing, searching, checking sources and composing an answer with small, consistent transitions driven by real backend events.
- Show page or paper counts when known. Use an indeterminate indicator for work of unknown duration, and provide cancel and retry actions.
- Test interrupted requests, slow hardware, keyboard navigation and reduced motion. Announce stage changes to screen readers without reading every streamed token.
