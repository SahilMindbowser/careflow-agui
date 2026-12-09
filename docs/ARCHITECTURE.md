# CareFlow architecture

```
Browser (Next.js :3000)
  ├─ REST ──────────────► Core API (FastAPI :8001) ──► Supabase Postgres + pgvector
  └─ AG-UI (SSE) ──────► Agent Service (FastAPI :8000, POST /ag-ui)
                              ├─ tools ──► Core API (patient-scoped reads, audit, thread save)
                              └─ LLM ────► OpenRouter (chat + embeddings)
```

## Principles
1. **Core API owns the schema and all writes.** The agent never touches the DB; it calls Core API.
2. **Humans approve every write.** The agent only *proposes* (`propose_*` tools). The web app performs the write after the clinician clicks Approve.
3. **Server-enforced rules, not prompt rules.** Patient ID comes from the session, never the model. Medication orders always run `check_drug_interactions` first (auto-run if the model skipped it); high severity requires explicit acknowledgment.
4. **Audit everything patient-linked:** `agent.read.*`, `proposal.*`, `approval.*`.
5. **Synthetic data only.** Live LLM calls go only through OpenRouter.

## Agent run loop (`apps/agent/app/runner.py`)
`POST /ag-ui` receives `RunAgentInput` (messages, state, screen context) and streams AG-UI events:
`RUN_STARTED → STEP_* → TEXT_MESSAGE_* / TOOL_CALL_* → STATE_DELTA → CUSTOM → RUN_FINISHED|RUN_ERROR`.

- **Server tools** (search knowledge/notes, vitals, labs, interactions, `draft_soap_section`) execute inside the run; results stream as `TOOL_CALL_RESULT`; `draft_soap_section` emits `STATE_DELTA` (RFC 6902).
- **Proposal tools** end the run with `result.pendingToolCalls`. The UI shows approval cards and answers each with a tool message: `{status: approved|rejected|failed, ...}`. When all are answered the UI starts a new run and the agent continues.
- **Custom events:** `careflow.citations`, `careflow.proposalWarnings`, `careflow.dataChanged`.
- Errors are mapped to `LLM_NOT_CONFIGURED`, `LLM_UNAVAILABLE`, `LLM_TIMEOUT`, `MODEL_NO_TOOL_SUPPORT`, `TOOL_FAILED`, `INVALID_INPUT`, `INTERNAL_ERROR`.

## Retrieval (`apps/api/app/knowledge.py`)
Hybrid: pgvector HNSW cosine (semantic) + Postgres full-text (`websearch_to_tsquery`/`ts_rank`), merged with Reciprocal Rank Fusion (k=60). Knowledge documents are versioned (latest-only by default). Patient note chunks are scoped to a patient in the data layer. Citations carry the score and per-retriever ranks, visible in the Inspector.

## Frontend (`apps/web`)
- `CopilotProvider` owns the `HttpAgent`, thread state, proposal decisions, per-run event capture (25 runs × 4000 events), screen context and persistence (`PUT /api/agent-threads/{id}`).
- `FloatingCopilot` (dockable, resizable, keyboard accessible), `Messages`, `ApprovalCard`, `Markdown`.
- `Inspector` + `trace.ts` + `ReplayAgent.ts`: the DEV tooling. Trace format `careflow-ag-ui-trace` v1: `{format, version, exportedAt, runs:[{runId, threadId, input, startedAt, events:[{t, event}]}]}`. `ReplayAgent` re-emits stored events with original timing (1x/4x/instant) and never hits the network.

## Data model
16 tables incl. patients, encounters, vitals, labs, medications, allergies, orders, appointments, soap_notes, drug_interactions, knowledge_documents/chunks, note_chunks, audit_logs, agent_threads. Alembic migration `0001_initial_schema`.

## Testing strategy
Agent: recorded OpenAI-stream fixtures + a fake Core (no network). API: isolated test schema. Protocol: `make replay` + `apps/web/scripts/protocol_check.mjs` drive the real AG-UI client against the real agent with a recorded model.
