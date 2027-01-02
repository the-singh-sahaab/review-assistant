# LitFlow

**A literature review workspace that runs entirely on your own computer.** Your papers, questions and notes never leave it.

**[Install it](#install)** with one command · **[Try the online demo](https://shubhamsingh02-litflow-web.static.hf.space/#demo)** first, no account needed

https://github.com/user-attachments/assets/acc6ac3b-9973-426e-aed0-1ce8e84f5005

<sub>The local edition in two and a half minutes: adding papers, asking all of them or just one, the timeline, finding and explaining figures, flowcharts, and the draft. [Video file and paper credits](docs/walkthrough.md)</sub>

LitFlow is built to be installed. The website only shows what it looks like: it runs on a free server with much smaller models.

| | Online | On your computer |
| --- | --- | --- |
| Purpose | A look around | Your real work |
| Your papers | The demo is read-only, with six sample papers. Adding your own needs an invitation. | As many PDFs as your disk holds, up to 50 MB each |
| Where files are kept | A private cloud account | The `data/` folder inside this project |
| Answers | 1.5B model in your browser | Qwen3-VL, 2B to 30B, chosen to fit your graphics card |
| Finding passages | MiniLM | EmbeddingGemma, clearly more accurate ([measured](#search-quality)) |
| Finding figures | By caption | By what they look like, and by caption |
| Explaining figures | No | Yes, with a model that can see |
| Internet | Always | Only for installing |

## The problem

Reviewing a field means holding dozens of PDFs in your head: which paper said what, which figure showed it, and how the ideas changed over the years. General chatbots lose track of sources, and uploading unpublished work to a cloud service is often not allowed. LitFlow indexes your PDFs locally, answers with citations that open the exact page, and keeps your notes and draft next to the evidence.

## What you can do

- **Ask the whole library.** Answers draw on several papers and cite `[Author, Year, p. X]`. Each citation opens that page of the PDF.
- **Ask one paper.** Every paper opens in its own floating window that you can drag, resize and minimise. Its conversation is kept until you clear it.
- **Ask how the field changed.** The timeline panel sits beside the main chat. Its own chat always reads evidence from every period, oldest first.
- **Find figures by describing them.** "Show me a map of the study area" searches what figures look like as well as their captions. **Explain** sends a figure to a local model that can see.
- **Sketch what is missing.** If no figure matches, LitFlow draws a flowchart from the text. Solid arrows are backed by a quote; dashed arrows are inferred.
- **Write.** Pin useful answers, add notes, and generate a draft from abstracts and pins.

## Install

**1. Install four free programs:** [Git](https://git-scm.com/downloads), [Python 3.12 or 3.13](https://www.python.org/downloads/), [Node.js 22 or newer](https://nodejs.org) and [Ollama](https://ollama.com/download), which runs the AI models.

**2. Get the code.** To keep your own version, press **Fork** on GitHub first and use your fork's address here.

```sh
git clone https://github.com/the-singh-sahaab/litflow.git
cd litflow
```

**3. Start it** from that folder:

```sh
python litflow.py
```

On macOS and Linux the command may be `python3`. On Windows you can double-click `start.cmd` instead.

The first run installs everything, downloads the models (about 4 GB with a 6 GB graphics card) and opens LitFlow in your browser. Use the same command every day: later starts take 15 to 40 seconds and need no internet. Keep the terminal open while you work, and press Ctrl+C to stop.

**To update:** run `git pull`, then `python litflow.py`. **To back up or move your library:** stop LitFlow and copy the `data/` folder. Git ignores that folder, so your papers are never pushed to GitHub.

### Which model you get

The first run reads your GPU memory and picks the largest model that should fit. Change it at any time in **Settings**, or choose at the start with `python litflow.py --model NAME`.

| GPU memory | Answer model | Download |
| --- | --- | --- |
| Under 5.5 GB | `qwen3-vl:2b-instruct` | 1.9 GB |
| 6 to 8 GB, or unknown | `qwen3-vl:4b-instruct` | 3.3 GB |
| 10 to 22 GB | `qwen3-vl:8b-instruct` | 6.2 GB |
| 24 GB or more | `qwen3-vl:30b-a3b-instruct` | 20 GB |

LitFlow was developed and measured with 3B and 4B models on a 6 GB card. The 8B and 30B choices follow from their size and have not been tested here. Without a GPU it still works, but answers are slow.

### If something goes wrong

| Message | What to do |
| --- | --- |
| Ollama is not running | Open the Ollama app, then try again |
| The search model is missing | Run `python litflow.py` again |
| Only N% of this model fits on your GPU | Pick a smaller model in Settings |
| Ports are all in use | Close another local server |

**Upgrading an older library:** back up `data/` first. LitFlow re-indexes every PDF in the background for the new search models, about 3 minutes for 22 papers. You can ask questions meanwhile, but answers may miss papers that are not finished.

**For development**, start the app, then run `npm --prefix frontend run dev` and open <http://localhost:5173>.

## Architecture

`litflow.py` installs and starts everything. The app itself is one Python server and one page:

```text
React interface
   │  JSON and server-sent events
FastAPI
   ├── routers/      HTTP only: papers, chat, pins, draft, models
   └── services/
       ├── ingest              background queue: text first, then figures
       ├── pdf_processor       text, titles, abstracts      (PyMuPDF)
       ├── figure_extractor    images and vector drawings   (PyMuPDF)
       ├── text_encoder        EmbeddingGemma through Ollama; MiniLM when hosted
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
| Text search | EmbeddingGemma 300M (768 dimensions) | GPU, through Ollama |
| Figure search | SigLIP base, 384 px (768 dimensions) | CPU |
| Answers, flowcharts, drafts | Any Ollama chat model; Qwen3-VL by default | GPU |
| Explaining figures | The chat model if it can see, otherwise another installed one that can | GPU |

### Search quality

Replacements were measured on a library of 22 real papers (1,896 passages) before they were chosen. They are not always the newest model.

**Finding the right passage.** 150 questions, each written by a local model from one random passage and then searched across the library. A neighbouring, overlapping passage also counts.

| Search | Ranked first | In the 7 passages the model reads |
| --- | --- | --- |
| MiniLM and keywords (before) | 67% | 91% |
| **EmbeddingGemma and keywords (now)** | **75%** | **95%** |
| Qwen3-Embedding 0.6B and keywords | 74% | 95% |

**Finding the right figure.** 78 figures, searched by their captions using only their pixels.

| Image model | Ranked first | In the 4 shown |
| --- | --- | --- |
| SigLIP, 224 px (before) | 32% | 56% |
| **SigLIP, 384 px (now)** | **49%** | **72%** |
| SigLIP 2, 384 px | 22% | 44% |

These are small tests on one library, and generated questions are easier than real ones. Use them to compare models, not as a promise of accuracy. A MiniLM cross-encoder for reranking was also tried: it gained little and added about half a second to each question.

## Measured performance

On a laptop with an RTX 3060 (6 GB) and a Ryzen 7 5800H, with 22 real papers and Qwen3-VL 4B. These are single runs, so treat them as indicative.

| Step | Time |
| --- | --- |
| Search the library | 50 to 100 ms |
| First words of an answer, model loaded | 1.1 to 2.3 s |
| Find a figure | under 0.2 s |
| Start explaining a figure | 0.5 to 1.9 s |
| Draw a flowchart | about 7 s |
| Index 22 PDFs completely, with figures | about 3 min |

With the earlier MiniLM index, in a synthetic library of 450 papers (22,500 passages), library search took 17 ms and single-paper search 104 ms at the median.

## Key engineering decisions

- **One command, standard library only.** `litflow.py` runs before anything is installed. Each step records a fingerprint of its inputs, so unchanged steps are skipped.
- **One index per search model.** Vectors from different models cannot be compared. Changing the model builds a new index, and the old one is deleted only after every paper has moved. If Ollama stops, search reports it instead of quietly using other vectors.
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

The first run creates `.env`. Later runs never change it. The settings that matter locally:

| Variable | Default | Meaning |
| --- | --- | --- |
| `LOCAL_LLM_BASE_URL` | `http://localhost:11434/v1` | Ollama or llama.cpp; must be a loopback address |
| `TEXT_MODEL` | `embeddinggemma:300m` | Search model; blank uses the built-in MiniLM. Changing it re-indexes the library |
| `LOCAL_LLM_MODEL` | `qwen3-vl:4b-instruct` | First model to use; Settings remembers later choices |
| `LOCAL_VISION_MODEL` | empty | Model for figures when the chat model cannot see |
| `LOCAL_LLM_TIMEOUT` | `120` | Seconds to wait for the model |
| `MODEL_KEEP_ALIVE` | `30m` | How long the model stays loaded |
| `INDEX_WORKERS` | `3` | Papers indexed in parallel |
| `DATA_DIR` | `data` | Database, PDFs and index |

## The online edition

With `PILOT=true`, LitFlow becomes a private, invite-only service on Supabase (sign-in, Postgres with pgvector, file storage) with Ollama or an in-browser model. See [DEPLOYMENT.md](DEPLOYMENT.md).

The live edition is at <https://shubhamsingh02-litflow-web.static.hf.space> (invited emails only). The page is a static Hugging Face Space and the API runs on Render, which redeploys on every push to `lightflow-2.0`. The full local edition is developed on `main`. **Publish both together:** a page from one version can call endpoints that the other no longer has.

With no hosted model attached, the chat opens at once and a small model downloads in the background to run in the visitor's browser. If the page says it can't reach the backend, see the checks in [DEPLOYMENT.md](DEPLOYMENT.md).

Hosted mode has no image encoder, so figure search there uses captions only.

## Limits

- Scanned PDFs need OCR before upload.
- Text drawn inside a bitmap figure is not indexed; such figures are found by appearance and caption.
- Small models make mistakes. Check a citation before relying on it.
- The server must run as one worker process.

## Tests

```sh
python -m backend.setup_models --text-only   # once: the tests use MiniLM
python -m unittest backend.tests.test_local backend.tests.test_services backend.tests.test_workflow backend.tests.test_pilot backend.tests.test_demo
npm --prefix frontend run build
```

Run these with the Python in `.venv`. The tests use a temporary library and need no model server. Planned work is in [future.md](future.md).
