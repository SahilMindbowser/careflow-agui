"""Knowledge ingestion and hybrid retrieval (pgvector cosine + Postgres FTS, merged with RRF)."""

import logging
import uuid
from collections.abc import Hashable, Sequence
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.chunking import chunk_text
from app.embeddings import Embedder
from app.models import Encounter, KnowledgeChunk, KnowledgeDocument, NoteChunk, SoapNote

log = logging.getLogger("careflow.knowledge")
RRF_K = 60
CANDIDATES = 30  # top-N per retriever before fusion


def rrf_merge[T: Hashable](ranked_lists: Sequence[Sequence[T]], k: int = RRF_K) -> dict[T, float]:
    """Reciprocal Rank Fusion: score = sum over lists of 1 / (k + rank), rank starting at 1."""
    scores: dict[T, float] = {}
    for items in ranked_lists:
        for rank, item in enumerate(items, start=1):
            scores[item] = scores.get(item, 0.0) + 1.0 / (k + rank)
    return scores


# ---------------------------------------------------------------- ingestion
async def ingest_document(
    session: AsyncSession,
    embed: Embedder,
    *,
    title: str,
    category: str,
    content: str,
    source_ref: str | None,
    uploaded_by: uuid.UUID | None,
) -> tuple[KnowledgeDocument, int]:
    """Chunk + embed first (slow, no DB held), then write document and chunks in one transaction.
    Re-uploading a title creates version N+1 and keeps older chunks for audit."""
    chunks = chunk_text(content)
    if not chunks:
        raise ValueError("Document has no text content")
    vectors = await embed([c.content for c in chunks])

    current = (
        await session.execute(
            select(func.max(KnowledgeDocument.version)).where(KnowledgeDocument.title == title)
        )
    ).scalar()
    doc = KnowledgeDocument(
        title=title,
        category=category,
        version=(current or 0) + 1,
        source_ref=source_ref,
        uploaded_by=uploaded_by,
    )
    session.add(doc)
    await session.flush()
    session.add_all(
        KnowledgeChunk(
            document_id=doc.id,
            chunk_index=c.index,
            content=c.content,
            metadata_json={"heading": c.heading},
            embedding=v,
        )
        for c, v in zip(chunks, vectors, strict=True)
    )
    await session.flush()
    return doc, len(chunks)


# ---------------------------------------------------------------- search
def _latest_only() -> Any:
    d2 = aliased(KnowledgeDocument)
    newest = (
        select(func.max(d2.version)).where(d2.title == KnowledgeDocument.title).scalar_subquery()
    )
    return KnowledgeDocument.version == newest


async def search_knowledge(
    session: AsyncSession,
    embed: Embedder,
    *,
    query: str,
    category: str | None = None,
    latest_only: bool = True,
    limit: int = 8,
) -> list[dict[str, Any]]:
    [qvec] = await embed([query])
    filters: list[Any] = []
    if category:
        filters.append(KnowledgeDocument.category == category)
    if latest_only:
        filters.append(_latest_only())

    sem = (
        select(KnowledgeChunk.id)
        .join(KnowledgeDocument, KnowledgeDocument.id == KnowledgeChunk.document_id)
        .where(*filters)
        .order_by(KnowledgeChunk.embedding.cosine_distance(qvec))
        .limit(CANDIDATES)
    )
    tsq = func.websearch_to_tsquery("english", query)
    kw = (
        select(KnowledgeChunk.id)
        .join(KnowledgeDocument, KnowledgeDocument.id == KnowledgeChunk.document_id)
        .where(KnowledgeChunk.tsv.op("@@")(tsq), *filters)
        .order_by(func.ts_rank(KnowledgeChunk.tsv, tsq).desc())
        .limit(CANDIDATES)
    )
    sem_ids = list((await session.execute(sem)).scalars())
    kw_ids = list((await session.execute(kw)).scalars())
    scores = rrf_merge([sem_ids, kw_ids])
    top = sorted(scores, key=lambda i: scores[i], reverse=True)[:limit]
    if not top:
        return []

    rows = (
        await session.execute(
            select(KnowledgeChunk, KnowledgeDocument)
            .join(KnowledgeDocument, KnowledgeDocument.id == KnowledgeChunk.document_id)
            .where(KnowledgeChunk.id.in_(top))
        )
    ).all()
    by_id = {c.id: (c, d) for c, d in rows}
    return [
        {
            "chunk_id": cid,
            "document_id": by_id[cid][1].id,
            "document_title": by_id[cid][1].title,
            "category": by_id[cid][1].category,
            "version": by_id[cid][1].version,
            "chunk_index": by_id[cid][0].chunk_index,
            "score": round(scores[cid], 6),
            "semantic_rank": sem_ids.index(cid) + 1 if cid in sem_ids else None,
            "keyword_rank": kw_ids.index(cid) + 1 if cid in kw_ids else None,
            "heading": (by_id[cid][0].metadata_json or {}).get("heading"),
            "excerpt": by_id[cid][0].content[:400],
            "content": by_id[cid][0].content,
        }
        for cid in top
    ]


async def search_notes(
    session: AsyncSession,
    embed: Embedder,
    *,
    patient_id: uuid.UUID,
    query: str,
    limit: int = 8,
) -> list[dict[str, Any]]:
    """Patient-scoped note search. `patient_id` is required and applied in BOTH retrievers here in
    the data-access layer, so no caller (or model) can search across patients."""
    if patient_id is None:
        raise ValueError("patient_id is required for note search")
    [qvec] = await embed([query])
    scope = NoteChunk.patient_id == patient_id
    sem = (
        select(NoteChunk.id)
        .where(scope)
        .order_by(NoteChunk.embedding.cosine_distance(qvec))
        .limit(CANDIDATES)
    )
    tsq = func.websearch_to_tsquery("english", query)
    kw = (
        select(NoteChunk.id)
        .where(scope, NoteChunk.tsv.op("@@")(tsq))
        .order_by(func.ts_rank(NoteChunk.tsv, tsq).desc())
        .limit(CANDIDATES)
    )
    sem_ids = list((await session.execute(sem)).scalars())
    kw_ids = list((await session.execute(kw)).scalars())
    scores = rrf_merge([sem_ids, kw_ids])
    top = sorted(scores, key=lambda i: scores[i], reverse=True)[:limit]
    if not top:
        return []
    rows = (
        await session.execute(select(NoteChunk).where(scope, NoteChunk.id.in_(top)))
    ).scalars()  # scope repeated on the final fetch as defence in depth
    by_id = {r.id: r for r in rows}
    return [
        {
            "chunk_id": cid,
            "patient_id": patient_id,
            "encounter_id": by_id[cid].encounter_id,
            "source_type": by_id[cid].source_type,
            "score": round(scores[cid], 6),
            "excerpt": by_id[cid].content[:400],
            "content": by_id[cid].content,
        }
        for cid in top
        if cid in by_id
    ]


# ---------------------------------------------------------------- note indexing
def soap_text(note: SoapNote) -> str:
    parts = [
        ("Subjective", note.subjective),
        ("Objective", note.objective),
        ("Assessment", note.assessment),
        ("Plan", note.plan),
    ]
    return "\n\n".join(f"{name}: {text}" for name, text in parts if text.strip())


async def index_soap_note(session: AsyncSession, embed: Embedder, encounter_id: uuid.UUID) -> int:
    """Replace the note_chunks for this encounter's SOAP note. Returns chunks written."""
    note = (
        await session.execute(select(SoapNote).where(SoapNote.encounter_id == encounter_id))
    ).scalar_one_or_none()
    enc = await session.get(Encounter, encounter_id)
    if note is None or enc is None:
        return 0
    chunks = chunk_text(soap_text(note))
    vectors = await embed([c.content for c in chunks]) if chunks else []
    await session.execute(
        delete(NoteChunk).where(
            NoteChunk.encounter_id == encounter_id, NoteChunk.source_type == "soap_note"
        )
    )
    session.add_all(
        NoteChunk(
            patient_id=enc.patient_id,
            encounter_id=encounter_id,
            source_type="soap_note",
            content=c.content,
            embedding=v,
        )
        for c, v in zip(chunks, vectors, strict=True)
    )
    await session.commit()
    return len(chunks)
