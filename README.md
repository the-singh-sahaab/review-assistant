# LitFlow — AI Literature Review Workspace

LitFlow is an **assistive tool for research discovery**. It does not replace the researcher — it eases down the slow, repetitive parts of a literature review (finding, re-reading, comparing, and organizing papers) so you can spend your time reading, judging, and writing. In practice, you upload a collection of PDFs once, and LitFlow becomes your working memory across all of them: instead of switching between PDFs, a spreadsheet, and a half-written document — and re-reading the same papers just to find one result or figure — everything you need to discover, compare, and synthesize your sources sits in one place, with every claim traceable back to its page.

In daily use, that means:

- **Discover** — chat across your whole corpus in the main chat, or open a per-paper chat to interrogate one PDF closely. Answers include page-level citations (`[Author, Year, p. X]`) so you can verify every claim in seconds.
- **See** — ask for a figure or diagram and LitFlow retrieves the actual figure from inside the PDFs (across multiple papers when you ask globally), or sketches a new diagram from the text when no matching figure exists.
- **Orient** — the Timeline lays your corpus out year by year, so you can see how the field evolved and where each paper fits before you start writing.
- **Synthesize** — fill a comparison table of methods, datasets, and findings, pin the insights you trust, and generate a rough review draft from that curated evidence. You stay in control throughout: pins, table cells, and the draft are all editable, and the AI only suggests — it never silently writes from raw chat logs.

The repository contains two runtime modes of the same application:

| Mode | Branch / flag | Storage | Inference |
| --- | --- | --- | --- |
| **Local edition** | `main`, or `lightflow-2.0` with `PILOT=false` | SQLite, ChromaDB and local files under `data/` | Ollama or llama.cpp on loopback |
| **Hosted 2.0 edition** | `lightflow-2.0`, `PILOT=true` | Supabase Auth, Postgres + pgvector, private Supabase Storage | Containerized Ollama on a persistent volume, or browser WebGPU |

> **Current status:** the hosted edition is implemented and pushed to the `lightflow-2.0` branch, but it has **not been deployed live yet**. See [Current upgrades](#5-current-upgrades) and [Deployment problems we are facing](#6-deployment-problems-we-are-facing) for exactly what is verified and what is still pending.

## Contents

1. [Setup](#1-setup)
2. [Abilities](#2-abilities)
3. [Advantages](#3-advantages)
4. [Architecture](#4-architecture)
5. [Current upgrades](#5-current-upgrades)
6. [Deployment problems we are facing](#6-deployment-problems-we-are-facing)
7. [Future advancements](#7-future-advancements)

---

## 1. Setup

### Prerequisites

- **Python 3.11–3.13** (the local virtual environment used during development is Python 3.13; the Docker image uses Python 3.12)
- **Node.js 22+** with npm
- **Ollama** (or a llama.cpp server exposing an OpenAI-compatible `/v1` API) and enough RAM for the model you choose
- Internet access for the first package installation and model/embedding downloads
- For hosted mode only: a **Supabase** project plus Docker with the Compose plugin

All commands below run from the repository root unless stated otherwise.

### 1.1 Local edition

1. Start Ollama (`ollama serve` or the desktop app) and check installed models:

   ```sh
   ollama list
   ollama pull llama3.2:3b
   ```

2. Create the Python environment and configuration:

   **Windows PowerShell**

   ```powershell
   py -3.13 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   Copy-Item .env.example .env
   ```

   **macOS / Linux**

   ```sh
   python3 -m venv .venv
   source .venv/bin/activate
   cp .env.example .env
   ```

3. Edit `.env`. For local mode, keep `PILOT=false` and set `LOCAL_LLM_MODEL` to an installed model tag:

   ```dotenv
   LOCAL_LLM_BASE_URL=http://localhost:11434/v1
   LOCAL_LLM_MODEL=llama3.2:3b
   LOCAL_LLM_TIMEOUT=300
   DATA_DIR=data
   PILOT=false
   ```

   - `LOCAL_LLM_BASE_URL` is validated to stay on a loopback host (`localhost`, `127.0.0.1`, `::1`). For llama.cpp use `http://localhost:8000/v1` and the served model ID. Use a server that supports streaming chat and JSON-object responses; 8K+ context is recommended.
   - The `.env.example` template default is `inkling-2-mini`; change it to a model actually installed on your machine.

4. Install dependencies, cache the local embedding model, build the frontend and start the server:

   ```sh
   python -m pip install -r backend/requirements.txt
   python -m backend.services.vector_store
   npm --prefix frontend ci
   npm --prefix frontend run build
   python -m uvicorn backend.main:app --host 127.0.0.1 --port 8080 --workers 1
   ```

   On Windows PowerShell, use `npm.cmd` if script execution policy blocks `npm.ps1`. With the virtual environment active, `.\.venv\Scripts\python.exe` works too.

5. Open **http://127.0.0.1:8080**.

For subsequent runs, start Ollama and run only the Uvicorn command. Restart Uvicorn after changing `.env`. For frontend development, run `npm --prefix frontend run dev` in a second terminal and open `http://localhost:5173`; Vite proxies `/api` and `/inference` to port 8080.

### 1.2 Hosted 2.0 edition

The full deployment guide, including Supabase SQL and split-hosting options, is in **[DEPLOYMENT.md](DEPLOYMENT.md)**. The short version:

1. **Create a Supabase project.**
   - Run [`supabase/setup.sql`](supabase/setup.sql) in the SQL Editor. It enables `pgvector` in the `extensions` schema, creates the private `reviews` bucket (50 MB PDF limit), and adds owner-only Storage policies keyed on `auth.uid()`.
   - Add your public origin to **Authentication → URL Configuration → Site URL / Redirect URLs**.
   - Copy the project URL, publishable/anon key, and a Postgres connection string (prefer the transaction pooler for IPv4 hosts).

2. **Configure `.env` on the server.** Compose reads this file for variable substitution and passes only the listed variables into the container:

   ```dotenv
   PILOT=true
   APP_ORIGIN=https://litflow.example.com
   SUPABASE_URL=https://<project>.supabase.co
   SUPABASE_PUBLISHABLE_KEY=sb_publishable_...
   DATABASE_URL='postgresql://postgres.<ref>:<encoded-password>@<region>.pooler.supabase.com:6543/postgres'
   PILOT_EMAILS=owner@example.com,reviewer@example.com
   DAILY_GENERATIONS=40
   LOCAL_LLM_MODEL=llama3.2:3b
   LOCAL_LLM_TIMEOUT=300
   APP_PORT=8080
   ```

   `DATABASE_URL` stays server-side. Wrap it in single quotes if the password contains `$`, which Compose would otherwise try to interpolate.

3. **Start the containers.** The multi-stage `Dockerfile` builds the React frontend, installs Python dependencies, pre-caches the MiniLM ONNX embeddings, and runs one Uvicorn worker as the non-root `litflow` user. `docker-compose.yml` runs the app and a separate Ollama container with a persistent `ollama_models` volume:

   ```sh
   docker compose up -d --build
   docker compose ps
   ```

4. **Pull the models you want into Ollama's persistent volume.** Weights are never baked into the app image or committed to Git:

   ```sh
   docker compose exec ollama ollama pull llama3.2:3b
   docker compose exec ollama ollama pull qwen3:4b
   docker compose exec ollama ollama pull deepseek-r1:1.5b
   docker compose exec ollama ollama pull nemotron-3-nano:4b
   ```

   Or, from the host (Ollama is published only on `127.0.0.1:11434`):

   ```sh
   python scripts/pull_models.py llama3.2:3b qwen3:4b nemotron-3-nano:4b
   ```

   Any Ollama tag can be passed. Custom local tags such as `nls-nemotron:4b` can be imported into the volume with `ollama create` if you have their Modelfile/weights.

5. **Put HTTPS in front of it.** Terminate TLS with a reverse proxy or hosting platform that supports WebSocket upgrades for `/inference`, preserve the public `Host` header, and set `APP_ORIGIN` to the exact browser origin (no trailing slash).

6. **Sign in and choose a model.** Only confirmed Supabase emails present in `PILOT_EMAILS` can access the API. On first sign-in the user chooses either an installed hosted Ollama model or **Browser · Qwen 2.5 1.5B**, which downloads and runs in the browser through WebGPU.

### Configuration reference

| Variable | Default | Used by | Meaning |
| --- | --- | --- | --- |
| `LOCAL_LLM_BASE_URL` | `http://localhost:11434/v1` | Local | Loopback-only Ollama or llama.cpp base URL; validated at startup |
| `LOCAL_LLM_MODEL` | `inkling-2-mini` | Both | Default initial model probe; each workspace stores its own selection |
| `LOCAL_LLM_TIMEOUT` | `120` | Both | Per-request inference timeout in seconds |
| `DATA_DIR` | `data` | Local | SQLite database, PDF copies and Chroma store |
| `PILOT` | `false` | Hosted | Enables auth, quotas, pgvector, Supabase Storage and the `/inference` relay |
| `APP_ORIGIN` | `http://localhost:8080` | Hosted | Exact public origin; controls allowed `Host` values, WebSocket `Origin` and cookie security |
| `SUPABASE_URL` | empty | Hosted | HTTPS Supabase project URL; validated |
| `SUPABASE_PUBLISHABLE_KEY` | empty | Hosted | Public Supabase client key sent to the browser; never a service-role key |
| `DATABASE_URL` | empty | Hosted | Postgres/pgvector connection string; secret, server-only |
| `PILOT_EMAILS` | empty | Hosted | Comma-separated allowlist of verified user emails |
| `DAILY_GENERATIONS` | `40` | Hosted | Per-user daily limit for chat, table extraction and draft POSTs |
| `CONTAINER_OLLAMA` | `false` | Compose | Uses `http://ollama:11434/v1` on the Compose network |
| `OLLAMA_SERVICE_URL` | empty | Split hosting | Explicit Ollama base URL ending in `/v1`; overrides the loopback/Compose host |
| `PORT` | `8080` | Container | Port Uvicorn listens on inside the container |

Hosted configuration fails closed: if pilot mode is missing Supabase or database settings, authenticated routes return 401 and `/api/config` reports `ready: false` without exposing secrets.

### Verification and troubleshooting

Run the local regression suite and hosted boundary tests (the hosted tests mock external services):

```sh
python -m unittest backend.tests.test_workflow
python -m unittest backend.tests.test_pilot
npm --prefix frontend run build
docker compose config --quiet   # with hosted env variables set
```

- **Model not found:** compare `.env` with `ollama list`. In hosted mode, pull the tag into the Ollama volume or choose the browser model.
- **Offline / connection error:** check the inference server URL. In Compose, confirm `docker compose ps` and `docker compose logs ollama`.
- **Missing embeddings:** run `python -m backend.services.vector_store` once. In Docker this is already cached during the image build.
- **Slow responses:** increase `LOCAL_LLM_TIMEOUT`, use a smaller model, or choose the browser option on a WebGPU-capable machine.
- **Sign-in returns 403:** confirm the email is verified in Supabase and listed in `PILOT_EMAILS`.
- **Compose says a required variable is missing:** set `APP_ORIGIN`, `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `DATABASE_URL` and `PILOT_EMAILS` in `.env`.

---

## 2. Abilities

### Review workflow

- **Multi-PDF library and upload** — upload unlocked PDFs up to 50 MB and 500 pages each, with duplicate detection by content hash. LitFlow extracts the title, author, year and filename; metadata can be corrected in **Paper details**. Missing years sort last on the timeline.
- **Global and per-paper chat with citations** — ask a question across the whole library or open a paper drawer to search only that paper. Answers stream over Server-Sent Events (SSE) and carry inline citations in the form `[Author, Year, p. X]`, plus clickable source chips that open the original PDF page.
- **Saved per-paper transcripts** — filtered chats are stored per paper and reopened later. Follow-up questions use the last two completed exchanges for scoped chats; Global Chat is in-memory and can pass its recent turns from the client. **Clear chat** erases one paper's transcript without touching other papers or pins.
- **Pin Insight / notes** — save any AI reply or write a standalone note scoped to a paper or the whole project. Only explicit pins enter the comparison/draft pipeline; raw chat history is never dumped into draft prompts.
- **Chronological timeline** — every paper appears ordered by year (missing years last), so the evolution of the literature is visible without manual sorting.
- **Schema-driven comparison table** — define arbitrary columns (or load presets), then **Fill empty cells** runs structured per-paper extraction. Pydantic builds a schema from the requested columns, the model is asked for strict JSON, and malformed output is retried once. Cells are inline-editable, corrections are preserved, and the table exports to **CSV**, **Markdown** and **LaTeX**.
- **Draft Studio** — generates a rough literature review from the timeline, filled table cells and pinned insights. Every batch is checked for omitted `[P#]` labels and flagged with **Needs synthesis**, and a deterministic source list guarantees every paper is represented. Drafts can be edited, previewed and downloaded as Markdown. Local mode autosaves to browser storage; hosted mode saves to the user's workspace.
- **Model switching** — pick an installed model from the chat composer or **Model settings**. The selection is stored per workspace/runtime and applies to later chat replies, table extractions and drafts. Local Ollama lets the UI trigger optional downloads; hosted mode disables public installs and expects an administrator to pull models into the volume.

### Figures and diagrams

- **Figure search** — ask “Show the proposed architecture diagram”, “Show Figure 2” or force figure mode from the image icon. LitFlow extracts embedded raster images and clustered vector drawings, crops high-resolution source figures, reads captions/labels with RapidOCR's ONNX models, and searches a vector index of figure captions and OCR text alongside paper text.
- **Source image export** — open a preview, copy it or download a PNG. Embedded image objects offer an original download; vector/compound figures are rendered from the PDF page.
- **Draft diagrams** — when a figure does not exist in the papers, LitFlow can ask the model for directed component links, each with a verbatim supporting quote. A link is kept only if the quote appears in the retrieved excerpts. The browser renders the result with Graphviz (`@viz-js/viz`) and labels it as generated.

### Hosted 2.0 abilities

- **Private accounts and isolated workspaces** — Supabase Auth magic links or Google OAuth, gated by a server-side `PILOT_EMAILS` allowlist. Each user UUID gets a separate Postgres schema and private Storage folder.
- **Hosted or browser-local inference without user API keys**
  - Hosted: Ollama in its own container with persistent model volume, reached over the internal Docker network.
  - Browser: Qwen 2.5 1.5B via `@mlc-ai/web-llm` on WebGPU, downloaded once (~1 GB, cached by the browser), with prompts relayed over an authenticated per-tab WebSocket.
- **Quotas** — daily generation quota and per-workspace paper limit enforced at the API boundary.
- **Workspace-persisted draft** — `GET/PUT /api/draft` stores the signed-in user's draft in their schema.
- **Profile controls** — edit display name and sign out from Settings.

---

## 3. Advantages

- **Evidence-first, not chat-first.** Retrieval answers cite page-level passages; the comparison table preserves corrections; the draft generator reads only curated Layer 2 records. This reduces (though cannot eliminate) hallucinated references from small local models.
- **One vector store, filtered scopes.** A single Chroma collection locally (and one `chunks` table per user schema in hosted mode) serves both global search and strict `paper_id`-filtered paper chats. There is no duplicated per-paper index to drift out of sync.
- **No external LLM or embedding APIs.** Local and hosted modes use self-hosted Ollama/llama.cpp, CPU ONNX MiniLM embeddings, or the user's own browser GPU. Users never provide API keys.
- **Human-in-the-loop by design.** Pins, editable cells and editable drafts are first-class artifacts. The app never silently turns raw chat logs into a review.
- **Structured extraction with guardrails.** Dynamic schemas, wrapped-JSON parsing, one validation retry and manual overrides make customizable comparison tables practical even with small models.
- **Private multi-user hosting without a sprawling stack.** One FastAPI process, one Postgres project, one private storage bucket and one Ollama container. Sharp edges like cross-schema foreign keys and Supabase RLS are handled explicitly rather than hand-waved.
- **Portable deployment artifacts.** `Dockerfile`, `docker-compose.yml`, `supabase/setup.sql` and `scripts/pull_models.py` are provider-agnostic. The app is not tied to a single PaaS, and model weights live in a volume rather than Git.
- **Boring, explainable stack.** FastAPI + SQLModel, React 18 + TypeScript + Vite + Tailwind, SQLite/Postgres, ChromaDB/pgvector. Every layer can be walked through in an interview.
- **Graceful, explicit failure modes.** Misconfigured hosted mode fails closed, missing models are separated from offline servers, invalid model JSON triggers a bounded retry, and unverified citations/diagram links are dropped rather than invented.

**Important limitations:** OCR/figure retrieval is text-mediated and can miss unlabeled or complex artwork; small models can omit studies or produce imperfect citations that need review; hosted mode is not end-to-end encrypted (the server operator can see prompts and stored content); browser inference depends on WebGPU and browser cache retention.

---

## 4. Architecture

### 4.1 System overview

```text
Browser (React 18 + TypeScript + Vite + Tailwind)
├── Account.tsx            Supabase session, onboarding, profile
├── App.tsx                Library state, views, model switching
├── ChatPanel.tsx          Shared chat UI (Global Chat + paper drawer)
├── TimelineView / ComparisonTable / DraftStudio
├── api/index.ts           Fetch wrapper, bearer token + X-Tab header, SSE parser
├── api/browserModel.ts    WebLLM engine, WebSocket relay client
└── Chat UI / Graphviz     Markdown rendering, diagrams, exports
                    │ HTTPS JSON / SSE / WebSocket
                    ▼
FastAPI worker (one Uvicorn process, one worker)
├── /api/config            Public runtime mode + readiness
├── WorkspaceMiddleware    Hosted: JWT verify, allowlist, temp PDF dir, provision, quota
├── Routers                papers, chat, pins, table, draft, models
├── Services
│   ├── pdf_processor      PyMuPDF parse/chunk/evidence extraction
│   ├── vector_store       ChromaDB (local) or pg_vectors (hosted)
│   ├── rag                Retrieval, citations, figure/diagram intents
│   ├── table_extractor    Dynamic Pydantic schema + retry + parser
│   ├── comparison         Table grid + CSV / Markdown / LaTeX export
│   ├── synthesizer        3-layer draft generation
│   ├── figure_extractor   Image/vector candidate extraction + crops
│   ├── figure_search      Figure index, captions, OCR labels, ranking
│   ├── diagrams           Quote-verified diagram links
│   ├── llm_client         OpenAI-compatible local/hosted model client
│   └── browser_model      Hosted-only WebSocket relay to requesting tab
└── Persistence
    ├── Local:  SQLite + ChromaDB + PDFs under data/
    └── Hosted: Supabase Auth + Postgres/pgvector schemas + private Storage
                    │
                    ▼
Ollama (local loopback, Compose service `ollama`, or OLLAMA_SERVICE_URL)
or user browser WebGPU engine (relayed per tab)
```

### 4.2 Runtime modes and storage

| Concern | Local edition (`PILOT=false`) | Hosted 2.0 (`PILOT=true`) |
| --- | --- | --- |
| Relational data | SQLite `data/litflow.db` via SQLModel | Postgres, one lazily provisioned schema per user: `review_<uuid-hex>` |
| PDF files | `data/papers/<paper-id>.pdf` | Private Supabase Storage bucket `reviews`, object `<user-uuid>/<paper-id>.pdf` |
| Vectors | ChromaDB persistent collection `paper_chunks` under `data/vectors` | `chunks` table in each user schema, `embedding extensions.vector(384)` |
| Authentication | None; loopback single-user app | Supabase JWT verified server-side + `PILOT_EMAILS` allowlist |
| Model server | Loopback Ollama/llama.cpp | `http://ollama:11434/v1` or `OLLAMA_SERVICE_URL`; browser WebGPU option |
| Draft persistence | Browser `localStorage` | `ReviewDraft` row in the user's schema |
| Quotas | None | `DAILY_GENERATIONS` per user per UTC day |
| Static frontend | Served from `frontend/dist` or Vite dev proxy | Same FastAPI app container |

### 4.3 Three-layer evidence architecture

LitFlow intentionally separates retrieval from writing:

1. **Layer 1 — raw retrieval (`chunks`)**
   - PDFs are parsed page by page with PyMuPDF. `pdf_processor.chunks()` keeps overlapping windows on the same page (roughly 120 words with overlap up to 145) so every citation points to one page.
   - Embeddings come from ChromaDB's local ONNX `all-MiniLM-L6-v2` function (384 dimensions, CPU). Local mode stores them in Chroma with `paper_id` and `page_number` metadata; hosted mode stores the same vectors in the user's pgvector table with `paper_id`, `kind`, `idx`, `page` and `body`.
   - Raw chunks are used for Q&A and citation verification. Figure records share the same vector space using `kind='figure'`.
   - Text search retrieves the top 6 chunks; figure matching fetches up to 30 vector candidates and ranks them with caption/label term coverage and figure-number matching, returning at most 5 figures.
   - Scoped chat passes `where={"paper_id": ...}` (Chroma) or `paper_id=:id` (pgvector); Global Chat omits that filter. Results are filtered against the request's resolved paper set, so an unfiltered search can never cite a paper outside scope.

2. **Layer 2 — structured, human-curated evidence**
   - SQLModel tables store `Paper` metadata, `FigureIndex`, `ChatExchange`, `Pin` (`pinned_insights`), `TableColumn`, `TableCell`, `ModelPreference` and `ReviewDraft`. Deleting a paper cascades to chats, pins, figure index and table cells; project-level notes and drafts remain.
   - **Comparison extraction** (`table_extractor.py`) samples original PDF text (up to ~7,000 characters, reserving space for methods/results), builds a Pydantic model whose field aliases are the requested column names, and asks for one flat JSON object. `parse_response` tolerates prose/fences by locating the first `{` with `JSONDecoder.raw_decode`, coerces non-string values, validates the schema, and retries once with an error reminder before failing with a model error. Existing non-empty cells are never overwritten automatically.
   - **Exports** (`comparison.py`) generate CSV (with formula-injection neutralization for leading `= + - @`), escaped Markdown tables and escaped LaTeX `tabular` blocks.
   - **Pins** are the reviewer's perspective, not model evidence; the UI marks them and the draft prompt explicitly says so.

3. **Layer 3 — synthesis (`synthesizer.py`, `routers/draft.py`)**
   - `outline()` is the only data boundary for drafting: chronological papers mapped to deterministic `[P1]…[Pn]` labels, non-empty comparison cells, paper-scoped pins, project pins and the optional focus string.
   - Studies are processed in chronological batches of four. Notes and cells are compacted per budget (500/700/1,000 characters) so later columns or notes are not silently dropped before prompting.
   - The prompt restricts the model to the supplied records, asks it to mark missing evidence, and treats notes as reviewer perspective. After each batch, any missing `[Pn]` label is appended as **Needs synthesis**, then a deterministic `## Sources` list is appended.
   - The draft is returned as Markdown; persistence is browser-local in local mode and `GET/PUT /api/draft` in hosted mode.

### 4.4 Retrieval, figure search and diagram flow

- **Question intent:** `rag.answer` routes `mode='auto'` through `figure_search.intent()`. Explicit `figure`/`diagram` modes bypass intent detection; title/identity questions on a scoped paper are answered directly with metadata, first-page heading and original filename.
- **Chat prompt:** retrieved excerpts (up to 1,100 characters each) are serialized as JSON evidence with paper metadata, placed after a system prompt that declares the excerpts untrusted data, and streamed token by token. If the model omits all retrieved citation labels, the server appends the retrieved evidence labels. Scoped chat saves the exchange, sources, error state and optional visual payload in `ChatExchange`.
- **Figure indexing:** `figure_extractor` scans a PDF lazily the first time figure search touches it, stores candidates (page, bbox/crop info, native image flag, caption, OCR labels) in `FigureIndex`, and indexes captions/labels into the vector store. Rendering loads the original PDF (local file or temporary copy fetched from Supabase Storage) to produce PNG crops or original embedded images.
- **Draft diagrams:** `diagrams.generate` requests strict JSON (`links[]` with `start`, `end`, `quote`), validates with Pydantic, normalizes quotes and excerpts to lowercase word sequences, and keeps only links whose quote appears in an excerpt. The client renders validated links with Graphviz; no model-generated SVG/HTML/code is executed.
- **Images/PDFs in hosted mode:** Storage downloads happen inside the request's `TemporaryDirectory` created by `WorkspaceMiddleware`, which stays alive through `FileResponse`/streaming responses and is removed afterward. The Supabase token authorizes object access through RLS.

### 4.5 Hosted request lifecycle and isolation

```text
Request → TrustedHostMiddleware (APP_ORIGIN hostname + loopback health names)
        → WorkspaceMiddleware
            ├─ /api/config: public, no auth
            ├─ bearer token from Authorization header, or review_files cookie for GET only
            ├─ verify(): Supabase /auth/v1/user, UUID extract, confirmed email ∈ PILOT_EMAILS
            ├─ TemporaryDirectory for this request
            ├─ database.provision(): CREATE SCHEMA IF NOT EXISTS review_<uuid>,
            │     SET LOCAL search_path, create SQLModel tables, chunks and usage
            ├─ quota for POST /api/chat*, /api/table/extract*, /api/draft
            └─ route → SQLModel Session bound to Postgres
```

- **Why `SET LOCAL search_path`:** every SQLModel transaction runs `SET LOCAL search_path TO review_<uuid>` via a `Session` `after_begin` event. SQLAlchemy's `schema_translate_map` was tested and found not to qualify foreign-key targets (`REFERENCES paper` would point outside the user schema), so transaction-scoped `search_path` keeps tables, indexes, constraints and FKs inside the correct schema. The schema name is built only from the authenticated UUID hex, never request input.
- **Provisioning:** `provision()` is protected by a process lock and an in-memory `_ready` cache. It creates the schema, runs `SQLModel.metadata.create_all`, then creates `chunks` (pgvector) and `usage` tables. The first request for a new user pays this one-time cost.
- **Quota:** `reserve()` performs an atomic upsert on `usage` for the UTC date and returns no row once the daily limit is reached; the middleware then responds `429`.
- **Authentication details:** the browser receives a Supabase session from `@supabase/supabase-js`; every API call attaches `Authorization: Bearer <access_token>` plus a random per-tab `X-Tab` UUID. Native PDF/figure/export links cannot attach headers, so `POST /api/session` sets a short-lived `review_files` cookie (`HttpOnly`, `SameSite=Strict`, `Secure` on HTTPS, `Path=/api/`, max age 1 hour). Writes and deletes always require the bearer header; cookies are accepted only for `GET`.
- **API guards:** `TrustedHostMiddleware` restricts hosts to the `APP_ORIGIN` hostname plus `localhost`/`127.0.0.1` for the container health check. The `/inference` WebSocket requires the exact `APP_ORIGIN` `Origin` and a valid Supabase token in its first message.
- **Public exposure:** only `/api/config`, Supabase Auth/Storage (called directly by the browser with the publishable key), the built SPA assets and the authenticated API/WebSocket are reachable. The service-role key is never used or stored by the app.

### 4.6 Model execution paths

- **Local / hosted Ollama or llama.cpp (`llm_client.py`):** uses the `openai` async SDK with a placeholder API key against an OpenAI-compatible `/v1` base URL. Environment proxies are disabled. `handle_errors` checks installed Ollama models, wraps timeouts/connection/status errors into user-facing `ModelError`s and, in hosted mode, acquires a process-wide `generation_lock` semaphore to serialize local model use. Chunk streaming uses SSE; structured calls request `json_schema` and fall back to `json_object` on older servers returning 400/422. Local model installs are streamed from Ollama `/api/pull`; they are rejected in hosted mode.
- **Browser WebGPU (`browser_model.py` + `frontend/src/api/browserModel.ts`):** after token verification, the server stores a channel keyed by `(user_uuid, X-Tab)` containing the socket, a pending-job map and a per-channel lock. The browser creates a WebLLM `MLCEngine` with `Qwen2.5-1.5B-Instruct-q4f16_1-MLC` (8K context), requests persistent browser storage, and relays JSON jobs `{id, messages, schema}`. Tokens return as `{id, token}` and completion as `{id, done}`; schema requests use WebLLM's JSON-schema-constrained `response_format`. The relay is per user and per tab, has a 180-second idle timeout and a 32,000-character output cap, and serializes generation per tab. Prompts and outputs do pass through the FastAPI worker.
- **Model preference:** `ModelPreference(server, name)` is stored in the workspace database; `/api/health` reports the selected model, installed models (Ollama tags filtered to local weights, plus the browser option in hosted mode), connection state and embedding readiness. The hosted onboarding screen forces model choice when the user has not onboarded, when their model is missing, or when browser mode needs reconnecting.

### 4.7 Background and container topology

```text
docker compose
├── app (built from Dockerfile)
│   ├── Node 22 build stage → frontend/dist
│   ├── Python 3.12-slim runtime, non-root `litflow`
│   ├── pre-cached Chroma ONNX MiniLM embeddings in image
│   └── uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-8080} --workers 1
└── ollama (ollama/ollama image, persistent volume `ollama_models`)
    ├── OLLAMA_KEEP_ALIVE, MAX_LOADED_MODELS=1, NUM_PARALLEL=1
    └── port 11434 published only on 127.0.0.1 for host-side administration
```

- The app depends on Ollama's health check (`ollama list`).
- `scripts/pull_models.py` calls Ollama's `/api/pull` streaming endpoint; `docker compose exec ollama ollama pull …` is the in-container alternative.
- The Postgres database is external (Supabase). No database service is bundled in Compose.
- Split hosting uses the same app image with `OLLAMA_SERVICE_URL=https://…/v1` and no Ollama sidecar; `OLLAMA_SERVICE_URL` is validated to include `/v1`, and the client uses Ollama's `/api/tags` discovery when it is set.

### 4.8 Directory map

```text
.
├── backend/
│   ├── main.py                  FastAPI app, host/CORS/static serving, routes, WS
│   ├── pilot.py                 Hosted auth, allowlist, middleware, storage, config readiness
│   ├── config.py                Pydantic settings + URL validators
│   ├── schemas.py               Request validation models
│   ├── db/
│   │   ├── database.py          SQLite/Postgres engines, schema provisioning, quotas, Session
│   │   └── models.py            SQLModel tables
│   ├── routers/
│   │   ├── papers.py            Upload/list/edit/delete/PDF/figures
│   │   ├── chat.py              Global + scoped streaming chat, history
│   │   ├── pins.py              Pinned insight CRUD
│   │   ├── table.py             Columns, cells, extraction, exports
│   │   ├── draft.py             Draft generation + saved workspace draft
│   │   └── models.py            Health/model selection/model pull
│   ├── services/
│   │   ├── llm_client.py        OpenAI-compatible inference wrapper + serialization
│   │   ├── browser_model.py     WebSocket relay for browser WebGPU inference
│   │   ├── pdf_processor.py     PyMuPDF parse/chunk/evidence helpers
│   │   ├── vector_store.py      Chroma local / pgvector hosted switch
│   │   ├── pg_vectors.py        Per-user pgvector store/nearest/remove
│   │   ├── rag.py               Retrieval, citations, intent routing
│   │   ├── chat_history.py      Conversation persistence
│   │   ├── table_extractor.py   Dynamic schema extraction + JSON retry
│   │   ├── comparison.py        Table grid + CSV/Markdown/LaTeX exports
│   │   ├── synthesizer.py       Hierarchical draft synthesis
│   │   ├── figure_extractor.py  Candidate extraction, OCR metadata, crops
│   │   ├── figure_search.py     Figure index, matching and ranking
│   │   └── diagrams.py          Quote-verified diagram links
│   └── tests/
│       ├── test_workflow.py     Local end-to-end workflow (SQLite + Chroma)
│       └── test_pilot.py        Hosted boundary/auth/quota tests (external services mocked)
├── frontend/
│   ├── index.html               CSP allowing self, Supabase, Hugging Face, ws/wss
│   ├── vite.config.ts           /api and /inference proxy for dev
│   └── src/
│       ├── main.tsx             Mounts Account gate
│       ├── App.tsx              Workspace state, views, model switching
│       ├── api/index.ts         Auth headers, tab ID, SSE/chat client
│       ├── api/browserModel.ts  WebLLM + WebSocket browser inference
│       ├── components/          Account, Sidebar, ChatPanel, TimelineView,
│       │                        ComparisonTable, DraftStudio, Dialogs,
│       │                        ModelPicker, VisualResult, Backdrop
│       ├── types/               Shared TypeScript interfaces
│       └── styles.css           Dark AI-agent theme
├── supabase/setup.sql           pgvector extension, bucket, owner-only RLS policies
├── scripts/pull_models.py       Host-side Ollama model puller
├── Dockerfile                   Multi-stage frontend + Python runtime image
├── docker-compose.yml           app + Ollama + persistent model volume
├── DEPLOYMENT.md                Hosted deployment, split hosting, privacy notes
├── future.md                    Near-term roadmap ideas
└── .env.example                 Configuration template
```

### 4.9 API reference

Paths are relative to `/api`; JSON is used unless noted. Hosted requests need `Authorization: Bearer <supabase_access_token>` (plus `X-Tab` for WebSocket correlation). A read-only `GET` may authenticate with the short-lived `review_files` cookie instead, which is how native PDF/figure/export links work; writes always require the bearer header.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/config` | Public runtime mode/readiness (`pilot`, `ready`, Supabase URL/key when ready; no secrets) |
| GET | `/health` | Selected/available models, connection state, embedding readiness and hosted flag |
| PUT | `/model` | Select an installed model (`{ "model": "qwen3:4b" }`) |
| POST | `/model/install` | Local-only Ollama download stream for supported tags (rejected in hosted mode) |
| GET / POST | `/papers` | List papers or upload one multipart PDF `file` |
| GET | `/papers/timeline` | Papers in chronological order |
| PUT / DELETE | `/papers/{id}` | Edit title/author/year or delete paper and cascaded data |
| GET | `/papers/{id}/pdf` | Inline original PDF |
| GET | `/papers/{id}/figures/{index}` | Render indexed figure as PNG; `?original=true` downloads original embedded image when available |
| POST | `/chat`, `/chat/{id}` | Ask a question globally or for one paper; SSE yields `status`, `sources`, `visual`, `token`, `done` or `error` |
| GET / DELETE | `/chat/{id}/history` | Read or clear one paper's transcript |
| GET / POST | `/pins` | List or create pinned insights / notes |
| PUT / DELETE | `/pins/{id}` | Edit or remove an insight |
| GET | `/table` | Columns and values by paper and column ID |
| POST | `/table/columns` | Add columns from `[{ "name": "…" }]` |
| DELETE | `/table/columns/{id}` | Remove a column and its cells |
| PUT | `/table/cells/{paper_id}/{column_id}` | Save an edited cell |
| POST | `/table/extract/{paper_id}` | Extract missing cells for one paper with the selected model |
| GET | `/table/export/{fmt}` | Export `csv`, `md` or `tex` |
| POST | `/draft` | Generate a literature review draft (`{ "focus": "…" }`) |
| GET / PUT | `/draft` | Read/save the signed-in user's draft (hosted workspace persistence) |
| POST / DELETE | `/session` | Hosted: set/clear the short-lived file-download cookie |
| WS | `/inference` | Hosted: authenticated browser WebGPU model relay |

Additional limits: PDFs 50 MB/500 pages, questions 2,000 characters, notes 12,000 characters, table columns 16 per workspace (60 characters per name), cell values 4,000 characters, draft focus 800 characters, saved draft 250,000 characters, and four recent chat turns per scoped request. Model generation requests use a 1,200-token output cap.

### 4.10 Key engineering decisions and trade-offs

- **Single worker by design.** Quota locks, schema-provisioning caches and browser WebSocket channels are process-local. Running one worker keeps hosted mode correct without Redis; horizontal scaling would require moving that state first.
- **SQLModel + explicit schema isolation** instead of an ORM multi-tenant plugin. The schema name is derived from the authenticated user UUID and applied via transaction-local `search_path`, which preserves foreign keys inside the tenant schema.
- **Supabase Auth and Storage without the service-role key.** The browser holds the publishable key and the backend forwards the user's JWT to Storage, so RLS enforces owner-only object paths. `PILOT_EMAILS` adds a second, server-side gate.
- **Browser-native tokens as memory, not permanent pages.** Retrieved excerpts are bounded before prompting to fit small local models and keep latency predictable; this trades recall for responsiveness. Sources and citations are always returned so the reviewer can verify.
- **No model-generated code/SVG.** Diagrams are JSON links whose quotes are verified against excerpts before client-side Graphviz renders them.
- **Persistent vector/index separation.** Layer 1 can be rebuilt from PDFs, while Layer 2 (pins, edits, metadata) remains the authoritative curated record and Layer 3 never sees raw chunks directly.

---

## 5. Current upgrades

The hosted 2.0 work is implemented on branch `lightflow-2.0`; `main` remains the single-user local edition. The upgrade is committed and pushed, but live operation is still pending.

### Completed in code (committed and pushed)

- Supabase Auth sign-in screen, allowlisted-email verification, onboarding model choice, profile name editing and sign-out.
- Per-user Postgres schema provisioning (`review_<uuid>`) with SQLModel tables, pgvector `chunks` and daily `usage`; transaction-scoped `SET LOCAL search_path`.
- Hosted vector search (`pg_vectors.py`) using the same MiniLM ONNX embeddings as local mode; `vector_store.py` switches between ChromaDB and pgvector.
- Private Supabase Storage for PDFs with owner-only RLS policies and RLS-backed download/delete; native file links handled by the short-lived cookie flow.
- Hosted Ollama orchestration (`CONTAINER_OLLAMA` / `OLLAMA_SERVICE_URL`), process-wide generation serialization, disablement of public model installs, and model health reporting.
- Browser inference option: WebLLM Qwen 2.5 1.5B with WebGPU, persistent browser cache request, authenticated per-tab WebSocket relay, per-channel locking and progress/error messaging.
- Workspace-saved drafts (`ReviewDraft`, `GET/PUT /api/draft`) with debounced editor saves; local mode keeps `localStorage`.
- Deployment artifacts: multi-stage non-root `Dockerfile` with pre-cached embeddings, `docker-compose.yml` with persistent Ollama volume, `supabase/setup.sql`, `scripts/pull_models.py`, `.dockerignore`, `DEPLOYMENT.md`.
- Frontend CSP/proxy updates for Supabase, Hugging Face/WebLLM assets, WebSocket and Vite dev proxy.
- Hosted boundary/auth/quota tests (`backend/tests/test_pilot.py`) and updated local workflow tests.

### Verified locally

- `backend.tests.test_workflow`: 4 tests pass (isolated SQLite + Chroma, deterministic model mocks).
- `backend.tests.test_pilot`: 8 tests pass (mocked Supabase verification, middleware, quota, storage-outage, allowlist behavior).
- `npm --prefix frontend run build`: TypeScript check and Vite production build pass.
- `docker compose config --quiet`: Compose YAML/interpolation validates when hosted variables are supplied.

### Still pending / intentionally held

- **Live Supabase/Postgres verification.** No Supabase project credentials were available, so the SQL setup, RLS policies, pgvector queries, schema provisioning and real auth flow have not been exercised against a live project. The hosted tests mock those boundaries by design.
- **Live Docker image build and run.** The local Docker Desktop daemon was unavailable (`npipe` connection failure), so the image/Compose stack could not be built or smoke-tested here.
- **Live deployment URL.** No provider currently hosts the hosted edition; see the next section.
- **Browser WebGPU runtime test.** The frontend compiles and the relay code is in place, but an actual browser WebGPU model download/stream has not been run in this environment.
- **Single worker only.** Do not run `--workers > 1` yet; browser channels, provisioning locks and quotas assume one process.
- **One draft per user.** `ReviewDraft` uses a fixed single row per workspace; there is no draft history or multiple named drafts.
- **Invite-only access.** There is no self-service signup/admin console; access is controlled by `PILOT_EMAILS` and Supabase SMTP/OAuth setup.
- **Single browser model option.** Qwen 2.5 1.5B q4f16 is the only WebGPU model currently offered; hosted models are pulled administratively from the Ollama volume.
- **Future roadmap items in `future.md`** (diagram editing polish, latency instrumentation, animated progress states) are not yet implemented.

---

## 6. Deployment problems we are facing

1. **Hugging Face rejected free Docker Space hosting.** Creating a Docker Space returned `PaymentRequired`: *"Static Spaces are free for everyone, but hosting Gradio and Docker Spaces on free cpu-basic requires a PRO subscription."* Hugging Face is therefore not a free hosting path for this account; no paid plan has been authorized or started.
2. **Vercel is a poor fit for the full backend.** The app needs a long-running single Uvicorn worker, WebSocket upgrades (`/inference`), persistent process state for browser channels/quotas, and an Ollama container with a persistent volume. Vercel's serverless model does not provide these directly. (An authenticated Vercel CLI session exists, but it has not been used to deploy this backend.)
3. **Docker daemon unavailable on the development machine.** Docker CLI is installed, but connecting to `npipe:////./pipe/dockerDesktopLinuxEngine` failed while the daemon was not running. As a result the `Dockerfile` and Compose stack are written and statically validated but not yet built/run here.
4. **No Supabase project configured.** `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `DATABASE_URL` and `PILOT_EMAILS` are empty locally. Hosted mode fails closed until they are supplied, and live schema/RLS/auth isolation remains unverified.
5. **Split hosting needs a reachable model host.** Running the app on a web PaaS while Ollama lives elsewhere requires a private, reachable `OLLAMA_SERVICE_URL` ending in `/v1`. Free PaaS instances often sleep, have low RAM/disk, and may not provide persistent volumes for multi-gigabyte model weights. Ollama must not be exposed publicly without authentication.
6. **RAM and disk requirements for local models.** A 3B–4B Ollama model needs several gigabytes of RAM in addition to the Python/embedding worker; the Ollama volume holds model weights persistently. Small free compute tiers may be too small to load a model and the app together.
7. **TLS, proxy and WebSocket configuration are external.** Production needs HTTPS, WebSocket upgrade forwarding for `/inference`, preserved `Host` headers, no caching of `/api`, and matching `APP_ORIGIN`. Misconfigured proxies cause sign-in redirect, cookie or WebSocket failures that look like app bugs.
8. **Supabase email and pooler setup friction.** Built-in Supabase SMTP has low rate limits (custom SMTP or Google OAuth is recommended for real invites). IPv6-only direct database hosts may not work from IPv4-only container platforms, so the transaction pooler is recommended; passwords with special characters must be URL-encoded and `$` guarded in Compose `.env`.
9. **Browser inference is hardware- and browser-dependent.** WebGPU support varies; the first model download is roughly 1 GB and depends on Hugging Face connectivity; browser cache eviction triggers re-download; prompts still transit the server relay. This option cannot replace hosted models for all users.
10. **Scaling is blocked on process-local state.** A multi-instance or multi-worker deployment would currently split WebSocket channels, quota/provisioning locks and health/state. Adding a shared coordinator is a prerequisite for horizontal scaling.
11. **No container registry or CI deployment pipeline yet.** There is no automated image build, Postgres integration test, release tagging or host provisioning script in the repository.

**Practical next deployment path (not yet performed):** create a Supabase project, run `supabase/setup.sql`, configure `.env`, then run `docker compose up -d --build` on a Docker-capable always-on host (VPS, home server or workstation with ~8 GB+ RAM and persistent disk), pull desired Ollama tags into the volume, put TLS/reverse proxy in front, and execute the smoke-test checklist in `DEPLOYMENT.md`. Only after that should the branch be treated as a live hosted service.

---

## 7. Future advancements

### Near term

- **Live deployment and CI:** GitHub Actions to build the Docker image, run `backend.tests.test_workflow`, run hosted integration tests against a disposable Postgres + pgvector service, and publish a tagged image.
- **Complete live smoke tests:** verify Supabase Auth magic link/Google, Storage RLS with two users, pgvector recall/filtering, quota exhaustion, document deletion cleanup, and browser WebGPU inference on real hardware.
- **Reverse-proxy example:** ship an example Caddy/Nginx config (WebSocket upgrade, TLS, no-cache `/api`) and a one-command VPS bootstrap script.
- **Backup/restore tooling:** scripts to export a user's schema and Storage objects, restore workspaces, and vacuum orphaned Storage objects; document Supabase backups.
- **Admin model management:** an allowlisted admin view/API to pull, remove and list Ollama models in the persistent volume, show disk usage, and set the default hosted model without shell access.
- **Health and observability:** structured logs (without document contents), request latency/queue metrics, generation lock wait time, quota counters and alerts when Ollama or Storage is unavailable.

### Medium term

- **More browser models and hardware awareness:** offer smaller Llama/Qwen/Nemotron WebGPU variants, detect adapter memory/WebGPU support, show accurate download progress and cache status, and allow cancel/resume of model downloads.
- **Background ingestion and figure indexing:** move PDF chunking, embedding and RapidOCR figure indexing into a job queue so uploads return quickly and interactive queries take priority; cache OCR results and expose indexing progress per paper.
- **Multi-worker-ready shared state:** move quota counters, provisioning locks and browser WebSocket rendezvous into Postgres/Redis (or an internal pub/sub) so the API can scale horizontally and survive restarts without dropping active browser sessions.
- **Citation and claim verification UI:** highlight cited passages in the PDF viewer, flag uncited claims from drafts, allow "verify citation" checks against source chunks, and show per-paper evidence coverage in Draft Studio.
- **Draft versioning and exports:** keep multiple named drafts or history snapshots per user; add BibTeX/Word (`.docx`)/PDF-oriented exports and citation-style formatting.
- **Collaborative workspaces:** shared libraries with roles (owner/editor/viewer), comments on pins/cells, and per-workspace RLS; invite management for admins.
- **Table extraction refinement:** allow per-column extraction hints, incremental fill by column, structured source quotes per cell, and conflict highlighting when the model returns low-confidence or missing values.
- **Diagram editing:** per `future.md`, let reviewers edit node labels, edge direction/grouping and layout before export, show the supporting passage when a connection is selected, distinguish inferred vs explicit steps, and test publication-size legibility.
- **Animated, accessible progress states:** drive status UI from real backend events (uploading, parsing, embedding, OCR, retrieving, generating), add cancel/retry controls, and announce stage changes to screen readers without reading every streamed token.
- **Performance measurement:** track time to first token, retrieval/figure-index time and cold/warm model latency separately; benchmark retrieval accuracy on a local fixture set without logging document text.

### Longer term

- **Stronger privacy modes:** workspace-level encryption strategy, configurable retention/deletion, audit exports, and clear data-flow controls for browser vs hosted inference.
- **Offline/PWA mode for the hosted UI:** installable client with cached assets and explicit sync state when the network or model host is unavailable.
- **Richer literature tooling:** Zotero/DOI metadata lookup, BibTeX import, multi-language OCR/captioning, automated related-work clustering, and a research-gap matrix.
- **Model evaluation harness:** a small gold-standard set of citation and extraction tasks to compare local/hosted/browser models before changing defaults.
- **Plugin/extensibility boundary:** optional template packs for review outlines, custom export formats and alternate local inference backends without coupling them into the core FastAPI service.
