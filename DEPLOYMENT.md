# Deploying LitFlow 2.0 (hosted edition)

The hosted edition adds private accounts, cloud persistence and shared model servers while keeping every inference path self-hosted. It is built on the `lightflow-2.0` branch; `main` holds the local edition, which is the full product. Push to `lightflow-2.0` only when the online version should change, because Render redeploys on every push to it.

The deployable unit is one FastAPI container plus one Ollama container. Postgres (with pgvector), private object storage and authentication come from a Supabase project you control. No paid LLM or embedding API is used.

## 1. Create the Supabase project

1. Create a Supabase project and open **Project Settings → API** to copy:
   - Project URL (`SUPABASE_URL`, `https://<project>.supabase.co`)
   - Publishable key (`SUPABASE_PUBLISHABLE_KEY`; the legacy `anon` key also works)
2. Open **SQL Editor** and run [`supabase/setup.sql`](supabase/setup.sql). This enables `pgvector` in the `extensions` schema, creates the private `reviews` bucket, and adds owner-only Storage policies.
3. Open **Project Settings → Database** and copy a Postgres connection string:
   - Prefer the **Transaction pooler** URI (IPv4-compatible, port 6543) for container hosts without IPv6.
   - Replace the password placeholder, URL-encoding special characters. Put the result in `DATABASE_URL` on the server only. If the password contains `$`, wrap the value in single quotes in `.env` so Docker Compose does not interpolate it.
4. Open **Authentication → URL Configuration**:
   - **Site URL**: your public origin, e.g. `https://litflow.example.com`
   - **Redirect URLs**: add the same origin (and the exact local origin `http://localhost:8080` while testing)
5. Choose sign-in providers:
   - **Email magic link** is enabled by default. Supabase's built-in SMTP has low rate limits; configure custom SMTP or Google OAuth for regular use.
   - Sign-in is still gated by the server-side `PILOT_EMAILS` allowlist, so accounts outside the list receive a 403 from the API even if Supabase lets them authenticate.

## 2. Configure

Copy `.env.example` to `.env` on the Docker host and set at least:

```dotenv
APP_ORIGIN=https://litflow.example.com
SUPABASE_URL=https://<project>.supabase.co
SUPABASE_PUBLISHABLE_KEY=sb_publishable_...
DATABASE_URL='postgresql://postgres.<ref>:<encoded-password>@<region>.pooler.supabase.com:6543/postgres'
PILOT_EMAILS=owner@example.com,reviewer@example.com
LOCAL_LLM_MODEL=llama3.2:3b
LOCAL_LLM_TIMEOUT=300
DAILY_GENERATIONS=40
APP_PORT=8080
```

- `APP_ORIGIN` must be the exact browser origin (scheme + host + optional port, no trailing slash). It controls the `Host` allowlist, WebSocket `Origin` checks and the `review_files` cookie.
- `PILOT_EMAILS` accepts comma-separated verified emails in any case.
- `DATABASE_URL` is never exposed to the browser.
- The app refuses requests (fail-closed 401) if the hosted configuration is incomplete. The public `/api/config` endpoint reports `ready: false` without revealing secrets.

## 3. Run with Docker Compose

This is the simplest path when the same machine (a VPS, home server or workstation) can host both containers. Recommended resources: 8 GB RAM minimum, 16 GB comfortable, and enough disk for the models you pull.

```sh
docker compose up -d --build
docker compose ps
```

- The app builds the frontend and serves it from the Python container on port `8080` (mapped from `APP_PORT` / `PORT`).
- Ollama runs with a persistent named volume `ollama_models`. The backend talks to it at `http://ollama:11434/v1`; the port is only published on `127.0.0.1:11434` for administration.
- Model weights are never built into the app image or committed to Git. Pull the models you want into the volume:

  ```sh
  docker compose exec ollama ollama pull llama3.2:3b
  docker compose exec ollama ollama pull qwen3:4b
  docker compose exec ollama ollama pull nemotron-3-nano:4b
  # smaller / reasoning alternatives:
  docker compose exec ollama ollama pull deepseek-r1:1.5b
  ```

  Or use the host helper (uses `OLLAMA_URL`, defaults to `http://127.0.0.1:11434`):

  ```sh
  python scripts/pull_models.py qwen3-vl:4b-instruct
  ```

  Any Ollama tag works. Custom local builds such as `nls-nemotron:4b` can be imported into the container with `ollama create` if you have their Modelfile/weights; don't commit weights.
- To upgrade: `docker compose up -d --build`. Model weights survive because they live in the `ollama_models` volume.

Put TLS and a public domain in front of the app before inviting users. Caddy or any reverse proxy with WebSocket upgrade support works; forward to `127.0.0.1:8080`, set `APP_ORIGIN=https://...`, and do not cache `/api` or `/inference`. If the proxy uses a different public host, the old `Host` header is still checked by `TrustedHostMiddleware` — preserve the original `Host` header (or use `APP_ORIGIN` matching the host the browser sees).

## 4. Split hosting (web on a PaaS, Ollama on its own container)

Hugging Face rejected free Docker Space creation for this account (`PaymentRequired` — Docker Spaces on free CPU require Pro), and Vercel's serverless model is not suitable for a long-running FastAPI + WebSocket worker. You can still split the two containers on any host that gives you persistent runtime and a private network:

1. **Model host:** run the `ollama` service on a machine or container service with a persistent volume and enough RAM. Never expose port 11434 to the public internet without your own authentication/proxy.
2. **Web host:** build the root `Dockerfile` on a container service that runs one always-on process and allows WebSockets. Set:
   - `PILOT=true`, `APP_ORIGIN=https://your-public-origin`
   - Supabase variables, `PILOT_EMAILS`, `DAILY_GENERATIONS`
   - `OLLAMA_SERVICE_URL=https://models.internal.example/v1` (must end in `/v1` and be reachable from the web container)
   - Leave `CONTAINER_OLLAMA` unset/false.
   - Let the platform inject `PORT`; the Dockerfile listens on `${PORT:-8080}`. Health check is `GET /api/config`.
3. **No Ollama yet?** Users go straight to the chat, and the browser model downloads in the background (about 1 GB, first visit only). `LOCAL_LLM_MODEL` is only the initial default probe.

Free PaaS tiers often sleep or cap RAM; for reliable shared inference, use a VPS or an always-on free-tier VM capable of running Docker Compose. Any hosting decision that requires payment should be made explicitly before deploying.

## 4b. No-Docker split hosting (current path)

No containers: the frontend and backend are deployed separately.

- **Frontend — Hugging Face Static Space (free).** Build with the backend URL baked in, then push `frontend/dist` (plus a `README.md` whose frontmatter says `sdk: static`). Publish it in the same sitting as every push to `lightflow-2.0`, because Render redeploys the API on push and an older page may call endpoints that are gone. Static Spaces are served from `https://<user>-<space>.static.hf.space`. Keep imports static (Supabase, WebLLM, viz): HF serves LFS files from a signed CDN, and dynamic-import chunks resolve against that CDN base without a signature and fail to load — this caused a blank/error page in testing. The CSP in `frontend/index.html` therefore also allows `https://*.hf.co` scripts and fonts.

  ```sh
  cd frontend
  # A separate folder, so the local app keeps its own build.
  VITE_API_BASE=https://<backend-url> npx vite build --outDir ../dist-hosted --emptyOutDir
  hf upload <user>/<space> ../dist-hosted . --repo-type space --delete "assets/*" --delete "demo/*"
  ```

- **Backend — Render blueprint (native Python, no Docker).** Dashboard → **New → Blueprint**, select branch `lightflow-2.0`. [`render.yaml`](render.yaml) installs `backend/requirements.txt`, pre-caches embeddings, and starts one Uvicorn worker; health check is `/api/config`. Fill the prompted variables (`APP_ORIGIN` = the frontend's `*.static.hf.space` origin, `ALLOWED_HOSTS` = the backend's own `*.onrender.com` hostname, plus the Supabase values from §1–2). Hugging Face Gradio/Docker Spaces return 402 on free accounts (verified), so HF hosts only the static frontend.
- **Supabase:** create the project, run `supabase/setup.sql`, and set **Authentication → URL Configuration** Site/Redirect URL to the frontend origin above.
- Render's free web service has 512 MB RAM. Hosted indexing therefore handles one paper at a time, one passage at a time, and frees PDF memory between papers. Under a 512 MB limit, 22 papers uploaded together peaked below 300 MB of application memory; the previous version was killed partway through. The free tier's small CPU share makes this slow: allow 2 to 4 minutes per paper. Papers cut off by a restart resume when their owner next opens the page.

### The public demo

`/#demo` on the page opens a read-only demo. It is only static files, so it works while the backend sleeps and cannot reach any workspace. The files hold whole papers and are not in git; record them before building the page:

```sh
LOCAL_LLM_MODEL=qwen3-vl:4b-instruct python -m backend.build_demo <folder with the sample PDFs>
```

`backend/demo_script.json` lists the papers (DOI and file name), questions and pins. Use only papers whose licence allows sharing. The recorder runs the real app on a temporary library. Read the answers before publishing them.

### When the page says "Can't reach the backend"

The Hugging Face Space only serves the page. Check the other two services in this order:

1. Open `https://<service>.onrender.com/api/config`. A sleeping server takes up to a minute to answer. `"ready":true` means it is running and configured.
2. In Render, open the service, then **Events**. "Ran out of memory" or "Deploy failed" names the cause; **Logs** has the detail. **Manual Deploy > Restart service** is safe: papers and chats are in Supabase.
3. In Supabase, check that the project is not **Paused**. Free projects pause after about a week without use; **Restore** brings the data back.

## 5. Browser-local inference (optional, no GPU server)

With no hosted model attached, LitFlow selects **Browser · Qwen 2.5 1.5B** and downloads it after sign-in:

- Requires a WebGPU-capable browser (current Chrome/Edge or equivalent) and a one-time ~1 GB model download from Hugging Face (`Qwen2.5-1.5B-Instruct-q4f16_1-MLC`, or `q4f32_1` on older graphics chips, via `@mlc-ai/web-llm`).
- Model weights are cached by the browser (the app requests persistent storage). Clearing browser data or cache eviction causes a re-download; no weight is stored on the server.
- Generation runs on the user's GPU. The page connects to `/inference` over WebSocket, authenticated with the Supabase token; prompts and generated tokens are relayed through the FastAPI worker to the requesting tab only. It is not end-to-end encrypted from the server operator.
- If the browser lacks WebGPU or the tab disconnects, pick a hosted model or press **Try again** in Settings; a dropped connection is reopened by the next question. Browser generation is serialized per tab.

## 6. Isolation, quotas and privacy

- **Authentication:** every `/api/*` route except `/api/config` verifies the Supabase JWT server-side, requires a confirmed email in `PILOT_EMAILS`, and extracts a UUID. Native PDF/figure downloads use a short-lived `HttpOnly`, `SameSite=Strict`, `/api/`-scoped cookie set after a bearer-authenticated `POST /api/session`; writes always require the bearer header.
- **Per-user storage:** the first authenticated request lazily creates a Postgres schema `review_<user-uuid-hex>` and tables for papers, chats, pins, drafts and daily usage. Each transaction sets `LOCAL search_path` to that schema, so cross-user queries are structurally scoped. PDFs live at `<user-id>/<paper-id>.pdf` in the private Supabase bucket with owner-only RLS.
- **Vectors:** one `chunks` table per user schema (created with `extensions.vector(384)`) stores text and caption embeddings from the local MiniLM ONNX model. Search and deletion filter by `paper_id` and only see the caller's schema.
- **Quotas:** `DAILY_GENERATIONS` limits quota-bearing `POST` calls per user per UTC day (chat and draft generation). Existing chat history and notes can still be read.
- **Single worker:** the current pilot is designed for one Uvicorn worker. Quota provisioning uses process-local locks and browser WebSocket channels live in memory. Do not scale to multiple workers without moving those to shared state.
- **What is stored:** uploaded PDFs in private object storage; extracted metadata, chat transcripts, pins, saved drafts and usage counters in the user's Postgres schema; WebLLM weights only in the user's browser. The operator can access server data, and the server sees prompts for both hosted and browser models. There is no end-to-end encryption.
- **PDF pipeline:** parsing and indexing happen after the upload response, in temporary files inside the web container, and those files are deleted afterwards. Hosted paper uploads are capped at 50 MB (`storage` bucket limit) and 500 pages.

## 7. Local verification

```sh
# local regression (uses SQLite + Chroma)
python -m unittest backend.tests.test_services backend.tests.test_workflow

# hosted request-boundary and auth tests (external services mocked)
python -m unittest backend.tests.test_pilot

# production frontend build
npm --prefix frontend run build
```

The pilot tests cover fail-closed configuration, bearer/cookie separation, temporary-workspace cleanup, quota gating, storage-outage responses and the email allowlist. They do not replace a smoke test against a real Supabase project and Postgres; run this checklist after configuring the project:

- [ ] Sign in with an allowlisted email. The chat opens at once and the status bar shows the model download. Reloading stays in the chat.
- [ ] Upload a PDF, confirm the object appears in Storage under `<user-id>/`, and ask a question with citations.
- [ ] Confirm a second invited user has an empty library and cannot read the first user's objects (RLS) or rows.
- [ ] Generate a draft, then reload and verify the saved draft.
- [ ] Exceed `DAILY_GENERATIONS` and confirm a 429 response.
- [ ] Switch to the browser model in a WebGPU browser and confirm `/inference` connects and streams.
