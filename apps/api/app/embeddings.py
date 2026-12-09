"""Embeddings via the OpenRouter embeddings API (OpenAI-compatible)."""

import asyncio
from collections.abc import Awaitable, Callable

import httpx

from app.config import settings

Embedder = Callable[[list[str]], Awaitable[list[list[float]]]]
BATCH = 64
RETRY_STATUS = {429, 500, 502, 503, 504}


class EmbeddingError(Exception):
    """Embeddings could not be produced. Maps to HTTP 503; the rest of the app keeps working."""


async def embed_texts(texts: list[str]) -> list[list[float]]:
    if not texts:
        return []
    if not settings.openrouter_api_key:
        raise EmbeddingError("Embeddings are not configured: set OPENROUTER_API_KEY.")
    out: list[list[float]] = []
    async with httpx.AsyncClient(timeout=60) as client:
        for i in range(0, len(texts), BATCH):
            out.extend(await _embed_batch(client, texts[i : i + BATCH]))
    return out


async def _embed_batch(client: httpx.AsyncClient, batch: list[str]) -> list[list[float]]:
    last: Exception | None = None
    for attempt in range(4):  # retry only transient network errors and rate limits
        try:
            r = await client.post(
                f"{settings.openrouter_base_url}/embeddings",
                headers={"Authorization": f"Bearer {settings.openrouter_api_key}"},
                json={"model": settings.embedding_model, "input": batch},
            )
            if r.status_code in RETRY_STATUS:
                last = EmbeddingError(f"OpenRouter returned {r.status_code}")
            elif r.status_code >= 400:
                raise EmbeddingError(f"OpenRouter embeddings error {r.status_code}: {r.text[:200]}")
            else:
                data = sorted(r.json()["data"], key=lambda d: d["index"])
                vectors = [d["embedding"] for d in data]
                for v in vectors:
                    if len(v) != settings.embedding_dim:
                        raise EmbeddingError(
                            f"Embedding has {len(v)} dims, expected {settings.embedding_dim} "
                            "(check EMBEDDING_DIM)"
                        )
                return vectors
        except (httpx.TransportError, httpx.TimeoutException) as exc:
            last = exc
        await asyncio.sleep(1.5 * (attempt + 1))
    raise EmbeddingError(f"Embedding service unreachable: {type(last).__name__}")


def get_embedder() -> Embedder:
    """FastAPI dependency; tests override it with a deterministic fake."""
    return embed_texts
