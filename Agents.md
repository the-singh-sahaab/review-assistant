# Agent Instructions: MLH Fellowship Code Sample Standards

## Objective

Maintain this repository as a clean, deployable, interview-ready code sample for the **Major League Hacking (MLH) Fellowship** application. Every architectural choice, refactor, and file addition must prioritize clarity, modularity, and real-world usability over boilerplate or exploratory scripting.

---

## Hard Constraints (Non-Negotiable)

1. **No Jupyter Notebooks:** Do NOT create, commit, or rely on `.ipynb` files for application logic. All executable code must be in standard source files (`.py`, `.js`, `.ts`, `.rs`).
2. **Preferred Languages Only:** Keep primary logic in **Python**, **JavaScript**, **TypeScript**, or **Rust**.
3. **No Heavy Boilerplate Frameworks:** Use lightweight, transparent frameworks (e.g., **FastAPI**, **Flask**, **Express**, **Streamlit**). Avoid dense, boilerplate-heavy frameworks (e.g., Django, Laravel) or sprawling multi-service mono-repos.
4. **No Toy / Academic Code:** Do not include standalone algorithm exercises, competitive programming scripts, or generic tutorial clones. Every module must serve a concrete, end-user-facing feature.
5. **Public Repo Hygiene:** Never commit API keys, credentials, `.env` files, large raw datasets, or model weights directly to Git. Always maintain a clean `.gitignore` and provide a `.env.example` if environment variables are needed.

---

## Architecture & Code Quality Rules

* **Multi-File Modularity:** Organize code logically across multiple files (e.g., `api/`, `core/`, `models/`, `services/`, `utils/`). Avoid dumping all logic into a single monolithic script.
* **Decoupled Logic:** Keep business logic and ML/data processing strictly separated from API routing or UI rendering so each layer is easy to explain in a technical interview.
* **Deployable by Default:** Ensure the project can be installed and run locally with minimal friction:
  * Include pinned dependencies (`requirements.txt`, `pyproject.toml`, or `package.json`).
  * Include a clear entry point (e.g., `main.py`, `app.py`, or `index.ts`).
* **Readable & Self-Documenting:**
  * Use clear, descriptive naming for functions, classes, and variables.
  * Add concise docstrings explaining *why* non-obvious design decisions were made (not just *what* the code does).
  * Include basic error handling and input validation at system boundaries (e.g., API endpoints, file uploads, CLI args).
* **Scope Discipline:** Keep the repository focused and digestible. If a feature adds unnecessary complexity without improving the core user workflow, flag it before implementing.

---

## Documentation Standards (`README.md`)

Whenever features, endpoints, or setup steps change, update `README.md` to include:

1. **Problem Statement:** What real-world problem this solves in 2–3 sentences.
2. **Architecture Overview:** Brief breakdown of the folder structure and how data flows through the app.
3. **Tech Stack:** Core languages, frameworks, and libraries used.
4. **Quickstart:** Exact commands to install dependencies and run the project locally.
5. **Key Engineering Decisions:** Short notes on trade-offs or challenges solved (useful for technical interview walkthroughs).

---

## Pre-Submission Audit Checklist

When asked to review or audit the repository for MLH readiness, verify and report on the following:

- [ ] Zero `.ipynb` files in the repo (or explicitly excluded/removed).
- [ ] Repository has multiple well-organized source files with clear separation of concerns.
- [ ] No hardcoded secrets, local absolute paths, or uncommitted dependencies.
- [ ] `README.md` is accurate, complete, and tested against a fresh run.
- [ ] Core code is clean enough to walk an interviewer through line-by-line in 10–15 minutes.






# Agent Instructions: LitFlow — AI Literature Review Assistant

## Project Overview

Build a modern, interactive, dark-themed, **100% local** web application that streamlines academic literature reviews without relying on any external cloud APIs. Users upload multiple research papers (PDFs) and can:

1. Chat across **all uploaded papers** (Global RAG) or open a **per-paper chat** (filtered RAG).
2. **Pin insights** from any chat (or write personal notes) into a curated synthesis layer.
3. View an automatic **chronological timeline** of the papers.
4. Build an **editable, schema-driven comparison table** (exportable to CSV, Markdown, and LaTeX).
5. Generate a **rough literature review draft** via 3-layer Hierarchical Synthesis.

---

## Hard Guardrails (MLH Fellowship Code Sample Standards)

Every architectural decision and commit must adhere to these non-negotiable rules:

1. **No External APIs:** Do NOT integrate paid or cloud LLM/embedding APIs (no OpenAI, Anthropic, Gemini, or hosted inference endpoints). All inference and embeddings must run locally.
2. **No Jupyter Notebooks:** Zero `.ipynb` files in the repository. All logic must live in clean `.py` and `.ts`/`.tsx` source files.
3. **Lightweight & Transparent Stack:** Use **FastAPI** (Python) and **React + TypeScript (Vite)**. Avoid heavy boilerplate frameworks (e.g., Django, Next.js monoliths) or microservice sprawl.
4. **Multi-File Modularity:** Maintain strict separation of concerns across routers, services, schemas, and UI components. No monolithic scripts.
5. **Public Repo Hygiene:** Never commit `.env` files, local absolute paths, raw PDFs, downloaded model weights (`.gguf`, `.safetensors`), or vector DB binaries. Maintain a strict `.gitignore` and an up-to-date `.env.example`.
6. **Interview-Ready Clarity:** Prioritize readable, well-typed code with concise docstrings explaining *why* key architectural choices were made. Keep error handling explicit at API boundaries (including graceful errors if the local LLM server is offline).

---

## Tech Stack & Configuration

### Backend (`/backend`)

* **Framework:** FastAPI + Uvicorn (Python 3.11+)
* **Local LLM Interface:** Connect to a locally running OpenAI-compatible inference server (**Ollama** at `http://localhost:11434/v1` or **`llama.cpp` server** at `http://localhost:8000/v1`) using the `openai` Python SDK with a dummy key (`api_key="local"`). Configure via `.env`:
  * `LOCAL_LLM_BASE_URL=http://localhost:11434/v1`
  * `LOCAL_LLM_MODEL=inkling-2-mini` *(configurable to any local GGUF/Ollama model)*
  * `LOCAL_LLM_TIMEOUT=120` *(generous timeout for local inference)*
* **Local Embeddings:** Use **ChromaDB's default local embedding function** (`all-MiniLM-L6-v2` via ONNX) so embeddings run locally on CPU with zero external calls.
* **PDF Parsing:** `PyMuPDF` (`fitz`) extracting text + page numbers.
* **Vector Store:** `ChromaDB` (local persistent mode). **Use ONE collection**; tag every chunk with `paper_id` and `page_number` in metadata.
* **Relational Store:** `SQLite` via `SQLModel` (or `SQLAlchemy` + `Pydantic v2`) for papers, timeline metadata, dynamic table cells, and pinned insights.

### Frontend (`/frontend`)

* **Framework:** React 18 + TypeScript + Vite
* **Styling:** Tailwind CSS + `lucide-react` icons.
* **Design System (Strict):**
  * **Modern AI Agent Dark Theme** (e.g., deep slate/zinc backgrounds `#09090B` / `#111114`, subtle `1px` borders `#27272A`, crisp high-contrast typography, subtle accent glow for active states).
  * **Layout:** Left sidebar (uploaded papers list + Global Chat toggle + local LLM connection status indicator), main workspace (tabs/views for **Chat**, **Timeline**, **Comparison Table**, and **Draft Studio**), and a slide-over **Per-Paper Chat Drawer** so users can interrogate a single paper without losing their main context.
  * **Streaming:** Support streaming responses (SSE) in chat views so local token generation feels responsive.

---

## Core Architecture Rules

### 1. Unified Vector Store & Scoped RAG

* Never create separate vector databases per paper.
* **Global Chat:** Query ChromaDB with no `paper_id` filter; return answers with inline citations `[Author, Year, p. X]`.
* **Per-Paper Chat:** Reuse the exact same RAG service with `where={"paper_id": paper_id}`.

### 2. "Pin to Draft" (Human-in-the-Loop Layer)

* Every AI message in Global Chat and Per-Paper Chat must have a **"Pin Insight"** action.
* Users can also add standalone personal notes linked to a `paper_id` or to the overall project.
* Pinned insights are stored in SQLite (`pinned_insights` table) — never dump raw chat logs into the draft generator.

### 3. Schema-Driven Comparison Table (Not Raw LLM Markdown)

* Users define custom columns (e.g., *Method*, *Dataset*, *Metrics*, *Limitations*) or load a preset.
* Backend dynamically builds a Pydantic model for the requested columns and runs structured JSON extraction *per paper* (with JSON parsing fallback/retry logic for local models).
* Frontend renders an interactive, inline-editable data grid with one-click export to **CSV**, **Markdown**, and **LaTeX (`\begin{tabular}...`)**.

### 4. 3-Layer Hierarchical Synthesis (Draft Generator)

* **Layer 1 (ChromaDB):** Raw PDF chunks — used *only* for Q&A and optional citation verification.
* **Layer 2 (SQLite):** Compact structured artifacts — Timeline metadata + Comparison Table rows + User Pinned Insights.
* **Layer 3 (Draft):** Synthesize the rough literature review strictly from **Layer 2** so every uploaded paper is represented, the narrative follows a logical arc, and the user's pinned opinions steer the analysis—while keeping prompt sizes fast and manageable for local hardware.

---

## Directory Structure

```text
litflow/
├── AGENTS.md
├── README.md
├── .env.example
├── .gitignore
├── backend/
│   ├── main.py                # FastAPI app entry point, CORS & health check
│   ├── config.py              # Pydantic Settings for local LLM env vars
│   ├── db/
│   │   ├── database.py        # SQLite engine & session
│   │   └── models.py          # SQLModel tables (Paper, Pin, TableCell, etc.)
│   ├── routers/
│   │   ├── papers.py          # Upload, list, delete, timeline endpoint
│   │   ├── chat.py            # Global & per-paper streaming RAG endpoints
│   │   ├── pins.py            # CRUD for pinned insights
│   │   ├── table.py           # Dynamic column extraction & export
│   │   └── draft.py           # Hierarchical draft synthesis
│   └── services/
│       ├── llm_client.py      # Local OpenAI-compatible wrapper (Ollama / llama.cpp)
│       ├── pdf_processor.py   # PyMuPDF chunking + metadata extraction
│       ├── vector_store.py    # ChromaDB wrapper with local embeddings & filtering
│       ├── table_extractor.py # Dynamic Pydantic schema extraction + JSON guard
│       └── synthesizer.py     # Layer 2 -> Layer 3 draft generation
└── frontend/
    ├── package.json
    ├── tailwind.config.ts
    └── src/
        ├── api/               # Typed fetch/SSE client functions
        ├── types/             # Shared TypeScript interfaces
        ├── components/
        │   ├── Sidebar.tsx
        │   ├── ChatPanel.tsx          # Reused for Global & Per-Paper Drawer
        │   ├── TimelineView.tsx
        │   ├── ComparisonTable.tsx
        │   └── DraftStudio.tsx
        └── App.tsx
```
