# CareFlow

Standalone healthcare web app with an AG-UI floating copilot. **Synthetic data only. Humans approve every write.**

| Service | Path | Port | Stack |
|---|---|---|---|
| Web | `apps/web` | 3000 | Next.js (App Router), TypeScript, Tailwind |
| Core API | `apps/api` | 8001 | FastAPI, SQLAlchemy 2 async, Alembic |
| Agent Service | `apps/agent` | 8000 | FastAPI, `POST /ag-ui`, OpenRouter |
| Database | Supabase | – | Postgres + pgvector |

## Prerequisites
Node 20+, pnpm, Python 3.13, [uv](https://docs.astral.sh/uv/), a Supabase project, an OpenRouter API key.

## Setup (about 15 minutes)
1. **Env file.** `cp .env.example .env` and fill in:
   - `DATABASE_URL` – Supabase → Connect → *Session pooler*, rewritten for asyncpg:
     `postgresql+asyncpg://postgres.<ref>:<URL-ENCODED-PASSWORD>@<host>.pooler.supabase.com:5432/postgres`
   - `OPENROUTER_API_KEY` – from openrouter.ai. Without it everything except the copilot still works.
   - `OPENROUTER_MODEL` must support tool calling.
2. **Web env.** Next reads env from `apps/web`, so create `apps/web/.env.local` with the two `NEXT_PUBLIC_*` lines from `.env.example` (defaults are the localhost URLs).
3. **Install.** `pnpm install`, then `cd apps/api && uv sync` and `cd apps/agent && uv sync`.
4. **Migrate and seed.** `make migrate && make seed` (idempotent; creates Elena Vance, CF-1001, and 31 interaction rules).
5. **Run** all three with `make dev` (or separately in three terminals: `make api`, `make agent`, `make web`). Ctrl+C stops them all. Open http://localhost:3000.
6. **Knowledge base.** Upload a protocol (e.g. an NSTEMI SOP, Markdown/text) on the *Knowledge* page. After first run with a working key, backfill note embeddings: `POST /api/knowledge/reindex-notes` (or edit and save a SOAP note).

Never commit `.env`; it is gitignored.

## Using the copilot
Click the floating button. The copilot reads chart context from the screen you are on, searches the knowledge base and patient notes, checks drug interactions, drafts SOAP sections, and **proposes** orders/appointments as approval cards. Nothing is written until you click Approve.

### DEV Inspector
`[DEV]` button in the copilot header, or `Ctrl/Cmd+Shift+E`.
- **Events** – every AG-UI event, filterable, with raw JSON.
- **Timeline** – time to first token, step/tool spans.
- **State & Retrieval** – run input, retrieved chunks with semantic/keyword rank and RRF score, proposal warnings, state snapshot/deltas.
- **Run** – Stop, last error, export/import trace JSON (`careflow-ag-ui-trace` v1).
- **Replay** – replays an imported trace in the UI **without calling the model**.

Traces contain synthetic PHI-shaped data; treat exports accordingly.

## Tests and checks
- `make lint` – ruff + mypy (strict) for api and agent.
- `cd apps/agent && uv run pytest -q` – 40 tests, recorded model responses, no network.
- `cd apps/api && uv run pytest -q` – needs a DB; uses an isolated `careflow_test` schema.
- `pnpm --filter web typecheck`, `pnpm --filter web build`.
- **No OpenRouter?** `make replay` starts the real agent against a recorded model and mocked Core API on :8010; then `node apps/web/scripts/protocol_check.mjs` runs 22 protocol checks with the real AG-UI client.
- Live model smoke test: `cd apps/agent && uv run python scripts/live_smoke.py`.

## Troubleshooting
- **`UnknownIssuer` on `uv sync` / pnpm behind a corporate proxy:** export `SSL_CERT_FILE` / `NODE_EXTRA_CA_CERTS` to your CA bundle and use `uv sync --native-tls`.
- **Slow DB calls:** Supabase pooler latency depends on region; expected for a POC.
- **`LLM_NOT_CONFIGURED` / `LLM_UNAVAILABLE` / `MODEL_NO_TOOL_SUPPORT`:** check key, network, and that the model supports tools.
- **`EMBEDDING_UNAVAILABLE` (503):** embeddings call OpenRouter; check key/network.
- **Port in use:** stop the stale process or change the port in the Makefile and `NEXT_PUBLIC_*`.

More: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/PRESENTER_SCRIPT.md](docs/PRESENTER_SCRIPT.md).
