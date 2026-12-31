# LitFlow

A literature review workspace that runs on your own computer.

**[Try the demo](https://shubhamsingh02-litflow-web.static.hf.space/#demo)** (no account needed) · **[Open the live app](https://shubhamsingh02-litflow-web.static.hf.space)** (sign-in is by invitation)

The demo is read-only: six open-access papers with answers the app gave earlier. To ask your own questions, follow the [Quickstart](#quickstart).

## The problem

Reviewing a field means holding dozens of PDFs in your head: which paper said what, which figure showed it, and how the ideas changed over the years. General chatbots lose track of sources, and uploading unpublished work to a cloud service is often not allowed. LitFlow indexes your PDFs locally, answers with citations that open the exact page, and keeps your notes and draft next to the evidence.

## What you can do

- **Ask the whole library.** Answers draw on several papers and cite `[Author, Year, p. X]`. Each citation opens that page of the PDF.
- **Ask one paper.** Every paper opens in its own floating window that you can drag, resize and minimise. Its conversation is kept until you clear it.
- **Ask how the field changed.** The timeline panel sits beside the main chat. Its own chat always reads evidence from every period, oldest first.
- **Find figures by describing them.** "Show me a map of the study area" searches what figures look like as well as their captions. **Explain** sends a figure to a local model that can see.
- **Sketch what is missing.** If no figure matches, LitFlow draws a flowchart from the text. Solid arrows are backed by a quote; dashed arrows are inferred.
- **Write.** Pin useful answers, add notes, and generate a draft from abstracts and pins.

## Quickstart

You need Python 3.12 or 3.13, Node.js 22+, and [Ollama](https://ollama.com). A GPU with 6 GB of memory is comfortable; without one, answers are slow.

```sh
ollama pull qwen3-vl:4b-instruct   # answers and figure explanations, 3.3 GB
ollama pull all-minilm:l6-v2       # optional: faster indexing on the GPU, 46 MB

python -m venv .venv
source .venv/bin/activate          # Windows: .\.venv\Scripts\Activate.ps1
cp .env.example .env

python -m pip install -r backend/requirements.txt
python -m backend.setup_models     # search models, about 300 MB, once
npm --prefix frontend ci
npm --prefix frontend run build
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8080
```

Open <http://127.0.0.1:8080>. The page works only while that command is running. Later runs need only the last command; on Windows, double-click `start.cmd` instead.

For frontend work, run `npm --prefix frontend run dev` and open <http://localhost:5173>.

**Upgrading from the first version?** Back up `data/` first. On first start LitFlow moves your paper chats into the new format and re-indexes every PDF in the background.

## Architecture

```text
React interface
   │  JSON and server-sent events
FastAPI
   ├── routers/      HTTP only: papers, chat, pins, draft, models
   └── services/
       ├── ingest              background queue: text first, then figures
       ├── pdf_processor       text, titles, abstracts      (PyMuPDF)
       ├── figure_extractor    images and vector drawings   (PyMuPDF)
       ├── text_encoder        MiniLM, on GPU or CPU
       ├── image_encoder       SigLIP, matches words to pictures
       ├── vector_store        ChromaDB, or pgvector when hosted
       ├── keyword_index       BM25 in SQLite FTS5
       ├── retrieval           merges both rankings; timeline sampling
       ├── rag                 question → events
       ├── citations           [1] → [Author, Year, p. X] while streaming
       ├── diagrams            quote-checked flowcharts
       ├── synthesizer         draft from abstracts and pins
       └── llm_client          Ollama or llama.cpp
```

```text
frontend/src/
├── App.tsx       layout: activity bar, side panel, main view, timeline, windows
├── state/        conversations, library and window layout, outside the component tree
├── api/          typed requests and event streams; demo.ts replays recorded answers
└── components/   one file per panel
```

**A question** is searched by meaning and by keyword at once, the rankings are merged, and about seven passages go to the model. Only one language model call is made.

**An upload** is stored and acknowledged at once. Workers then parse text in separate processes and embed it. Figures follow only after all waiting text is done, so a large batch becomes searchable early.

**A draft** never sees raw passages or chat logs. It is written from abstracts and the insights you pinned, four papers at a time.

### Design system

It lives in `frontend/tailwind.config.ts` and `frontend/src/styles.css`.

- **Spacing** sits on an 8-point grid, with 4 px as the one half-step inside components. The config replaces Tailwind's scale, so an off-grid class produces nothing.
- **Type** has eight sizes named by role, from `micro` (11 px) to `display` (32 px), and three text levels: `ink`, `dim` and `faint`.
- **Glass** has three layers: `glass` for docked panels, `glass-raised` for controls, `glass-float` for windows and dialogs. Only the floating layer blurs what is behind it, which keeps the GPU free for the model.
- **Ambient light** is two static glows on near-black. Yellow is kept for evidence, such as citations.

### Which model does what

| Job | Model | Runs on |
| --- | --- | --- |
| Text search | MiniLM L6 (384 dimensions) | CPU per question, GPU for bulk indexing |
| Figure search | SigLIP base (768 dimensions) | CPU |
| Answers, flowcharts, drafts | Any Ollama chat model; Qwen3-VL 4B suggested | GPU |
| Explaining figures | The chat model if it can see, otherwise another installed one that can | GPU |

## Measured performance

On a laptop with an RTX 3060 (6 GB) and a Ryzen 7 5800H, with 22 real papers and Qwen3-VL 4B. These are single runs, so treat them as indicative.

| Step | Time |
| --- | --- |
| Search the library | 25 to 60 ms |
| First words of an answer, model loaded | 1.1 to 2.3 s |
| Find a figure | under 0.2 s |
| Start explaining a figure | 0.5 to 1.9 s |
| Draw a flowchart | about 7 s |
| 22 PDFs uploaded until all are searchable | 34 s |
| 22 PDFs uploaded until all figures are ready | 78 s |

In a synthetic library of 450 papers (22,500 passages), library search took 17 ms and single-paper search 104 ms at the median.

## Key engineering decisions

- **Small specialists and one language model.** Several chat models that take turns must swap in and out of a 6 GB GPU, which costs seconds each time. Small encoders do the searching instead, and one multimodal model does the writing.
- **Two searches, merged by rank.** Embeddings blur names and acronyms; keywords miss paraphrases. Reciprocal Rank Fusion needs only positions, so the two scores never have to be calibrated against each other.
- **At most two passages per paper in library answers.** Otherwise one long paper fills the context and the answer stops comparing.
- **The timeline samples by era.** Plain similarity search favours years with many papers. Taking turns between periods keeps early work visible.
- **The server writes citations.** A 4B model copies `[2]` reliably but garbles long author strings, so it only writes numbers. Numbers with no matching source are removed.
- **PDF text is read in document order.** Sorting by position mixes the lines of two-column pages. On ten sample papers it left only 9% of 20-word spans intact.
- **One text collection, filtered by paper.** Figures use a second collection only because SigLIP vectors have a different size and meaning.
- **Diagrams are data.** The model returns links, never SVG or code, and each quote is checked against the source text.
- **Hosted indexing takes turns.** The free server has 512 MB, and four papers at once ended the process. One at a time stays under 300 MB, with the text of every waiting paper indexed before any figures.
- **Conversations live outside the interface tree.** Closing a window does not cancel its answer.

## Configuration

Copy `.env.example` to `.env`. The settings that matter locally:

| Variable | Default | Meaning |
| --- | --- | --- |
| `LOCAL_LLM_BASE_URL` | `http://localhost:11434/v1` | Ollama or llama.cpp; must be a loopback address |
| `LOCAL_LLM_MODEL` | `qwen3-vl:4b-instruct` | First model to use; Settings remembers later choices |
| `LOCAL_VISION_MODEL` | empty | Model for figures when the chat model cannot see |
| `LOCAL_LLM_TIMEOUT` | `120` | Seconds to wait for the model |
| `MODEL_KEEP_ALIVE` | `30m` | How long the model stays loaded |
| `INDEX_WORKERS` | `3` | Papers indexed in parallel |
| `DATA_DIR` | `data` | Database, PDFs and index |

## Hosting

With `PILOT=true`, LitFlow becomes a private, invite-only service on Supabase (sign-in, Postgres with pgvector, file storage) with Ollama or an in-browser model. See [DEPLOYMENT.md](DEPLOYMENT.md).

The live edition is at <https://shubhamsingh02-litflow-web.static.hf.space> (invited emails only). The page is a static Hugging Face Space and the API runs on Render, which redeploys on every push to `lightflow-2.0`. **Publish both together:** a page from one version can call endpoints that the other no longer has.

With no hosted model attached, the chat opens at once and a small model downloads in the background to run in the visitor's browser. If the page says it can't reach the backend, see the checks in [DEPLOYMENT.md](DEPLOYMENT.md).

Hosted mode has no image encoder, so figure search there uses captions only.

## Limits

- Scanned PDFs need OCR before upload.
- Text drawn inside a bitmap figure is not indexed; such figures are found by appearance and caption.
- Small models make mistakes. Check a citation before relying on it.
- The server must run as one worker process.

## Tests

```sh
python -m unittest backend.tests.test_services backend.tests.test_workflow backend.tests.test_pilot backend.tests.test_demo
npm --prefix frontend run build
```

The tests use a temporary library and need no model server. Planned work is in [future.md](future.md).
