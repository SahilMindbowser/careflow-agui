import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx
from ag_ui.core import RunAgentInput, RunErrorEvent, RunStartedEvent
from ag_ui.encoder import EventEncoder
from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from app.config import settings
from app.core_client import CoreClient
from app.llm import OpenRouterLLM
from app.runner import Deps, run_agent

log = logging.getLogger("careflow.agent")
model_tools: dict[str, bool | None] = {"supported": None}  # cached startup check


async def check_model_tools() -> None:
    """Ask OpenRouter's public catalog whether the configured model lists tool support."""
    try:
        async with httpx.AsyncClient(timeout=8) as client:
            r = await client.get(f"{settings.openrouter_base_url}/models")
            r.raise_for_status()
        for m in r.json().get("data", []):
            if m.get("id") == settings.openrouter_model:
                model_tools["supported"] = "tools" in (m.get("supported_parameters") or [])
                break
        else:
            model_tools["supported"] = False
        log.info("model %s tool support: %s", settings.openrouter_model, model_tools["supported"])
    except Exception as exc:  # noqa: BLE001
        log.warning("could not verify model tool support at startup: %s", type(exc).__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    task = asyncio.create_task(check_model_tools()) if settings.model_check_on_startup else None
    yield
    if task:
        task.cancel()


app = FastAPI(title="CareFlow Agent Service", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware, allow_origins=[settings.cors_origin], allow_methods=["*"], allow_headers=["*"]
)


def get_deps() -> Deps:
    """Overridden in tests with a recorded-response LLM and a mocked Core API."""
    return Deps(
        llm=OpenRouterLLM() if settings.openrouter_api_key else None,
        core_factory=lambda actor: CoreClient(settings.core_api_url, actor),
        model_tools=lambda: model_tools["supported"],
    )


@app.post("/ag-ui")
async def ag_ui(request: Request, deps: Deps = Depends(get_deps)) -> StreamingResponse:
    encoder = EventEncoder(accept=request.headers.get("accept") or "text/event-stream")
    body: Any = None
    try:
        body = await request.json()
        run_input = RunAgentInput.model_validate(body)
    except Exception as exc:  # noqa: BLE001
        thread = str(body.get("threadId", "unknown")) if isinstance(body, dict) else "unknown"
        run = str(body.get("runId", "unknown")) if isinstance(body, dict) else "unknown"
        detail = str(exc).splitlines()[0][:200]

        async def invalid() -> AsyncIterator[str]:
            yield encoder.encode(RunStartedEvent(thread_id=thread, run_id=run))
            yield encoder.encode(
                RunErrorEvent(code="INVALID_INPUT", message=f"Invalid RunAgentInput: {detail}")
            )

        return StreamingResponse(invalid(), media_type=encoder.get_content_type())

    async def stream() -> AsyncIterator[str]:
        async for event in run_agent(run_input, deps):
            yield encoder.encode(event)

    return StreamingResponse(
        stream(),
        media_type=encoder.get_content_type(),
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/health")
async def health() -> dict[str, object]:
    key_set = bool(settings.openrouter_api_key)
    tools = model_tools["supported"]
    return {
        "status": "ok" if key_set and tools is not False else "degraded",
        "openrouter_key_set": key_set,
        "model": settings.openrouter_model,
        "model_supports_tools": "unknown" if tools is None else tools,
    }
