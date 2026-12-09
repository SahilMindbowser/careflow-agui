"""Deterministic test embedder: hashed bag-of-words, L2-normalised. Similar wording => similar
vectors, so semantic ranking is testable without any model. TEST ONLY, never used by the product."""

import hashlib
import math
import re

from app.config import settings


def _vec(text: str) -> list[float]:
    v = [0.0] * settings.embedding_dim
    for w in re.findall(r"[a-z0-9]+", text.lower()):
        h = int(hashlib.md5(w.encode()).hexdigest(), 16)
        v[h % settings.embedding_dim] += 1.0
    norm = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / norm for x in v]


async def fake_embed(texts: list[str]) -> list[list[float]]:
    return [_vec(t) for t in texts]
