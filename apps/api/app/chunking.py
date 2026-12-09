"""Split text into ~500-token chunks with overlap, keeping Markdown headings as metadata."""

import re
from dataclasses import dataclass

CHARS_PER_TOKEN = 4  # rough estimate; avoids a tokenizer dependency
HEADING = re.compile(r"^(#{1,6})\s+(.*)$")


@dataclass
class Chunk:
    index: int
    content: str
    heading: str | None


def _split_long(block: str, limit: int) -> list[str]:
    """Split an oversized block at sentence boundaries, then hard-split as a last resort."""
    parts: list[str] = []
    cur = ""
    for sent in re.split(r"(?<=[.!?])\s+", block):
        while len(sent) > limit:
            if cur:
                parts.append(cur)
                cur = ""
            parts.append(sent[:limit])
            sent = sent[limit:]
        if len(cur) + len(sent) + 1 > limit and cur:
            parts.append(cur)
            cur = sent
        else:
            cur = f"{cur} {sent}".strip()
    if cur:
        parts.append(cur)
    return parts


def _tail(text: str, size: int) -> str:
    if len(text) <= size:
        return text
    cut = text[-size:]
    space = cut.find(" ")
    return cut[space + 1 :] if space != -1 else cut


def chunk_text(text: str, max_tokens: int = 500, overlap_tokens: int = 50) -> list[Chunk]:
    limit = max_tokens * CHARS_PER_TOKEN
    overlap = overlap_tokens * CHARS_PER_TOKEN
    # (heading, block) pairs, in order
    blocks: list[tuple[str | None, str]] = []
    heading: str | None = None
    for raw in re.split(r"\n\s*\n", text.replace("\r\n", "\n").strip()):
        raw = raw.strip()
        if not raw:
            continue
        m = HEADING.match(raw.splitlines()[0])
        if m:
            heading = m.group(2).strip()
        for piece in _split_long(raw, limit) if len(raw) > limit else [raw]:
            blocks.append((heading, piece))

    chunks: list[Chunk] = []
    cur = ""
    cur_heading: str | None = None
    for h, block in blocks:
        if cur and len(cur) + len(block) + 2 > limit:
            chunks.append(Chunk(len(chunks), cur, cur_heading))
            cur = _tail(cur, overlap)
            cur_heading = h  # the new chunk is labelled by the block that starts it
        elif not cur:
            cur_heading = h
        cur = f"{cur}\n\n{block}".strip() if cur else block
    if cur.strip():
        chunks.append(Chunk(len(chunks), cur, cur_heading))
    return chunks
