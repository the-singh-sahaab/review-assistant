# LitFlow

Reading a collection of papers often means switching between PDFs, a spreadsheet and a half-written review. LitFlow keeps source pages, study comparisons and personal notes together on your computer. Ask a question with page references, correct extracted findings, then use the curated evidence to draft a review.

## Two editions

| Edition | Where it runs | Who it is for |
| --- | --- | --- |
| **Local (`main`)** | One trusted machine: FastAPI + SQLite + ChromaDB + loopback Ollama/llama.cpp | Single user; all data stays in `data/` |
| **Hosted 2.0 (`lightflow-2.0`)** | Containerized FastAPI + Ollama, with Supabase Auth, Postgres/pgvector and private Storage | Invited users with separate workspaces and optional browser WebGPU inference |

See [DEPLOYMENT.md](DEPLOYMENT.md) for the hosted setup: Supabase SQL, Docker Compose, model volumes, optional split hosting (`OLLAMA_SERVICE_URL`), browser WebGPU model, quotas and privacy notes. The rest of this README describes the local edition and the shared review workflow; hosted mode replaces SQLite/Chroma with per-user Postgres schemas and private Supabase Storage while keeping the same UI and API shape.

## Quickstart (local edition)

Use **Python 3.11–3.13**, **Node.js 22+** with npm, and **Ollama** or a **llama.cpp server**. Run the following commands from the repository root. Package installation and the first model downloads need internet access; the running app uses local files and a loopback model server.

1. Start Ollama (open its desktop app or run `ollama serve` in another terminal). Run `ollama list` to see installed models. If needed, install a local model with `ollama pull llama3.2:3b`.
2. Set up Python and your configuration. Skip the copy command if you already have a `.env`.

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

3. Edit `.env` and set `LOCAL_LLM_MODEL` to an **installed local** model name, for example `llama3.2:3b`. The template defaults to `inkling-2-mini`. For llama.cpp set `LOCAL_LLM_BASE_URL=http://localhost:8000/v1` and use the served model ID. Use a server supporting streaming chat and JSON object responses. An 8K or larger context window is recommended.
4. With the virtual environment active, install, build and run:

   ```sh
   python -m pip install -r backend/requirements.txt
   python -m backend.services.vector_store
   npm --prefix frontend ci
   npm --prefix frontend run build
   python -m uvicorn backend.main:app --host 127.0.0.1 --port 8080
   ```

   On Windows, `npm.cmd` works if PowerShell blocks `npm.ps1`. You can also use `.\.venv\Scripts\python.exe` instead of activating the environment.

Open **[http://127.0.0.1:8080](http://127.0.0.1:8080)**. For subsequent runs, start the model server and run just the Uvicorn command in the environment. Restart Uvicorn after changing `.env`. For frontend development run `npm --prefix frontend run dev` in a second terminal and open `http://localhost:5173`; Vite proxies `/api` to port 8080.

## Switch local models

Use the model list next to **Send** in Global Chat or a paper drawer, or open **Model settings**. The app saves the choice in SQLite per local server. It applies to subsequent chat requests, extractions and drafts without restarting. Existing messages and the embedding index are independent of this choice. `LOCAL_LLM_MODEL` supplies the initial default.

With Ollama on port 11434, **Model settings** also offers optional downloads for DeepSeek R1 1.5B, Qwen 3 4B and NVIDIA Nemotron 3 Nano 4B. Downloading requires internet access and disk space; only a model tag is sent to local Ollama. Choose the installed model in the dropdown when ready. Other local models, including custom `inkling-2-mini` builds, appear via **Refresh models** after installation. For llama.cpp the list uses the server's `/v1/models` endpoint.

## Review workflow

The floating toolbar switches between Chat, Timeline, Comparison Table and Draft Studio. On narrow screens, use the LitFlow icon at the top left to open the library, search papers and access pinned insights. See [future.md](future.md) for planned improvements to diagrams, speed and progress feedback.

1. **Upload papers** or drop multiple PDFs on the workspace. Use unlocked PDFs with selectable text, up to 50 MB and 500 pages each. Run OCR separately for scans. Use **Paper details** to correct the title, author or estimated year; missing dates appear last on the timeline.
2. **Global Chat** searches the library. Select a paper for a separate, filtered drawer. Follow a source chip to the original page. Retrieved pages are evidence candidates; verify model claims and citations against them.
   - Ask “What is the name of this PDF?” for the paper title and original filename. New uploads retain their filenames. Older uploads have a library title, but their original filenames were not recorded. You can check the first page and edit the title in **Paper details**.
   - Each PDF has a separate conversation saved in local SQLite. Reopen it to see previous questions, answers and source links. **Clear chat** in the paper composer erases that conversation after confirmation. Other papers, Global Chat and pins are unaffected. For follow-up questions the model receives the last two completed exchanges. Closing the drawer stops an in-progress reply.
3. **Pin Insight** saves a reply. In **Pinned Insights**, edit it or add your own project or paper note. Only explicitly saved notes enter the review; Global Chat stays in memory.
4. **Comparison Table** → **Load preset** or add custom fields, then **Fill empty cells**. Review the extracted values; long papers are sampled and information may be missing. Select a cell to edit it, press Enter to save or Escape to cancel. Clear it to permit re-extraction. Export to CSV, Markdown or LaTeX.
5. **Draft Studio** uses the timeline, table and notes. Enter a focus, generate a draft, check the `[P…]` references, then edit, preview and download Markdown. A **Needs synthesis** marker identifies a paper omitted from generated prose. In the local edition the draft is autosaved in this browser; in hosted mode it is saved to the signed-in user's workspace. Other hosted differences: each invited user gets an isolated workspace, uploaded PDFs go to private object storage, and native PDF/figure links use a short-lived `HttpOnly` session cookie after bearer-authenticated sign-in.

## Find figures and draft diagrams

In either chat, ask **“Show the proposed architecture diagram”** or **“Show Figure 2”**. The image icon next to the chat box forces a figure search for short queries such as `encoder`. Open a specific paper to restrict results, or search the whole library. The first figure search builds the index for existing PDFs too; OCR may take time on large collections.

- **Source figures:** Select the paper/page link to check the original. Click the preview for full size, copy it or download a PNG. **Embedded image** is available for individual PDF image objects. Diagrams composed of paths, text or multiple images are rendered from a high-resolution crop of the PDF page. Inspect the crop and cite the source before reuse.
- **No reliable match:** LitFlow offers **Generate a draft diagram**. You can also ask “Draw a flowchart of the preprocessing pipeline.” The selected local model proposes connections and supporting passages. A connection is kept only when its quoted text can be located in the retrieved excerpts. The open-source Graphviz renderer runs in the browser and labels the exported image as generated. Review the interpretation using **Check supporting passages**.
- **How search works:** `figure_extractor.py` identifies embedded raster images and clusters of vector drawings, associates nearby captions and uses RapidOCR's packaged ONNX models to read image labels. `figure_search.py` ranks those labels and captions with MiniLM and term matching, using figure records in the same Chroma collection as text. SQLite stores PDF coordinates and chat visuals, so original images can be rendered on demand. This is text-mediated image retrieval: unlabeled artwork, scans, unusual layouts and multi-panel diagrams may be missed or cropped incorrectly. A failed search is not proof the paper contains no such image.

## Architecture and trade-offs

- `frontend/src/`: React 18, TypeScript, Vite, Tailwind and Lucide. `api/` handles JSON and incremental UTF-8 SSE decoding. `components/ChatPanel.tsx` is shared by the library and paper drawer. Fonts and icons are bundled locally.
- `backend/main.py`: FastAPI entry point serving both the built UI and `/api`. `routers/` defines HTTP operations; `schemas.py` validates input. `config.py` reads Pydantic settings. `services/llm_client.py` uses the OpenAI-compatible SDK with a placeholder key, loopback-only URL, disabled environment proxies and a configurable timeout.
- **Layer 1 — retrieval:** PyMuPDF extracts text page by page. Overlapping chunks stay within one page. ChromaDB embeds them on CPU with MiniLM via ONNX. One persistent collection supports both unfiltered search and a strict `paper_id` filter. Only Q&A retrieves vectors; limited top matches keep answers responsive but may not cover the whole library.
- **Layer 2 — structured evidence:** `db/` uses SQLModel and SQLite. `services/table_extractor.py` reads excerpts from the original PDF and builds a Pydantic schema from missing columns. It accepts wrapped JSON, retries invalid output once and preserves corrections. Paper deletion cascades to associated pins and cells; project notes and previously saved draft text remain.
- **Layer 3 — writing:** `services/synthesizer.py` orders all studies chronologically and batches four at a time with bounded note and field lengths. The model sees only the structured records, reviewer notes and focus. A deterministic source list preserves coverage even when a small model misses a study.

`DATA_DIR` defaults to `data/` and contains the SQLite database, PDF copies and vector store. The embedding installer caches model files in the user's Chroma cache. Keep the service on loopback with one worker; it is a single-user workspace without accounts. Stop the server before backing up `data/`. The draft lives separately in browser storage, so download it before clearing site data.

### Hosted 2.0 architecture notes

- `backend/pilot.py`: JWT verification against Supabase, email allowlist, fail-closed configuration, per-request temporary PDF directories and quota gating through `WorkspaceMiddleware`. Public routes are only `/api/config` and Supabase Auth/Storage from the browser.
- `backend/db/database.py`: in `PILOT` mode each authenticated UUID gets schema `review_<uuid>` in Postgres. Provisioning runs lazily per schema; every SQLModel `Session` transaction runs `SET LOCAL search_path` so foreign keys stay inside that schema (SQLAlchemy's `schema_translate_map` does not qualify FK targets). Daily quotas live on the same schema.
- `backend/services/pg_vectors.py`: per-user `chunks` table using pgvector (`vector(384)`) and the same local MiniLM ONNX embeddings as the local edition. `vector_store.py` keeps ChromaDB on the local path and switches to pgvector in `PILOT` mode.
- `backend/services/browser_model.py` and `frontend/src/api/browserModel.ts`: an authenticated per-tab WebSocket relay for `@mlc-ai/web-llm` WebGPU inference (Qwen 2.5 1.5B). Hosted Ollama calls are serialized with one process-wide semaphore.
- `backend/routers/draft.py` and `ReviewDraft`: signed-in users can persist one draft in their workspace; local mode still uses browser storage.
- Hosted model weights live in an Ollama volume (or an external `OLLAMA_SERVICE_URL`), never in Git or the app image. The app image pre-caches MiniLM embeddings at build time.
- Startup command stays one worker (`uvicorn ... --workers 1`) because browser WebSocket channels, quotas and provisioning locks are process-local.

## API reference

Paths below are relative to `/api`. JSON is used except where noted.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/health` | Active and available models, optional downloads, URL, connection and embedding status |
| PUT | `/model` | Select an installed model with `{ "model": "qwen3:4b" }` |
| POST | `/model/install` | Install a supported tag through local Ollama with `{ "model": "qwen3:4b" }`; streams progress over SSE |
| GET / POST | `/papers` | List papers or upload one multipart `file` |
| GET | `/papers/timeline`, `/papers/{id}/pdf` | Chronological list or original PDF |
| PUT / DELETE | `/papers/{id}` | Edit title, author and year or remove paper |
| POST | `/chat`, `/chat/{id}` | Send `question`, optional `history` and `mode` (`auto`, `figure`, `diagram`); SSE yields status, sources, visuals, tokens and done or error |
| GET | `/papers/{id}/figures/{index}` | Render indexed source as PNG. Use `?original=true` to download a supported embedded image when available. |
| GET / DELETE | `/chat/{id}/history` | Read or clear the saved transcript for one PDF. Scoped chat uses this history automatically. |
| GET / POST | `/pins` | List or save `content` with optional `paper_id` |
| PUT / DELETE | `/pins/{id}` | Edit or remove an insight |
| GET | `/table` | Column definitions and values indexed by paper and column ID |
| POST / DELETE | `/table/columns`, `/table/columns/{id}` | Add an array of `{ "name": "…" }` or remove one column |
| PUT | `/table/cells/{paper_id}/{column_id}` | Save a cell's `value` |
| POST | `/table/extract/{paper_id}` | Fill missing fields for one study |
| GET | `/table/export/{fmt}` | Download `csv`, `md` or `tex` |
| POST | `/draft` | Generate a review with optional `focus` |
| GET / PUT | `/draft` | Read or save the signed-in user's draft (`{ "content": "…" }`, hosted edition) |
| GET | `/config` | Public runtime mode/readiness (`{ "pilot": false }` locally; no secrets) |
| POST / DELETE | `/session` | Hosted-only: set the short-lived file-download cookie or clear it |
| WS | `/inference` | Hosted-only: authenticated browser WebGPU model relay |

## Verification

After installing the embedding model, run:

```sh
python -m unittest backend.tests.test_workflow
python -m unittest backend.tests.test_pilot
npm --prefix frontend run build
```

The workflow test generates two PDFs and uses isolated SQLite and Chroma stores. It checks retrieval scope, citations, invalid JSON recovery, manual cell preservation, exports, synthesis inputs and deletion. It substitutes deterministic generation by default. To exercise your configured model, set `$env:LITFLOW_LIVE='1'` in PowerShell or `export LITFLOW_LIVE=1` in a POSIX shell before running the test. The pilot test suite uses mocked Supabase verification, provisioning and quotas to check the hosted request boundary without external services; [DEPLOYMENT.md](DEPLOYMENT.md) includes the live Supabase smoke-test checklist.

If the sidebar reports **Model not found**, compare `.env` with `ollama list`. For **Offline**, check the inference server and its `/v1` URL. Increase `LOCAL_LLM_TIMEOUT` for slow local hardware. Missing embeddings can be installed with `python -m backend.services.vector_store` before going offline.
