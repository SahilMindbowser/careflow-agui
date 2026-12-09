import logging
import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import knowledge as svc
from app.audit import current_actor, write_audit
from app.db import get_session
from app.embeddings import Embedder, EmbeddingError, get_embedder
from app.models import Encounter, KnowledgeChunk, KnowledgeDocument, Patient
from app.schemas import (
    KnowledgeDocumentCreate,
    KnowledgeDocumentRead,
    KnowledgeHit,
    NoteHit,
    NoteSearchRequest,
    SearchRequest,
)

router = APIRouter(tags=["knowledge"])
log = logging.getLogger("careflow.knowledge")


def _unavailable(exc: EmbeddingError) -> HTTPException:
    return HTTPException(503, detail=f"EMBEDDING_UNAVAILABLE: {exc}")


@router.post("/knowledge/documents", response_model=KnowledgeDocumentRead, status_code=201)
async def upload_document(
    body: KnowledgeDocumentCreate,
    session: AsyncSession = Depends(get_session),
    embed: Embedder = Depends(get_embedder),
    actor: str = Depends(current_actor),
) -> Any:
    try:
        doc, n = await svc.ingest_document(
            session,
            embed,
            title=body.title.strip(),
            category=body.category,
            content=body.content,
            source_ref=body.source_ref,
            uploaded_by=_uuid_or_none(actor),
        )
    except EmbeddingError as exc:
        raise _unavailable(exc) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    await write_audit(
        session,
        actor=actor,
        action="knowledge_document.create",
        entity_type="knowledge_document",
        entity_id=doc.id,
        details={"title": doc.title, "version": doc.version, "chunks": n},
    )
    await session.commit()
    return _read(doc, n, True)


@router.get("/knowledge/documents", response_model=list[KnowledgeDocumentRead])
async def list_documents(session: AsyncSession = Depends(get_session)) -> Any:
    counts = dict(
        (
            await session.execute(
                select(KnowledgeChunk.document_id, func.count()).group_by(
                    KnowledgeChunk.document_id
                )
            )
        ).all()
    )
    docs = (
        (
            await session.execute(
                select(KnowledgeDocument).order_by(
                    KnowledgeDocument.title, KnowledgeDocument.version.desc()
                )
            )
        )
        .scalars()
        .all()
    )
    newest: dict[str, int] = {}
    for d in docs:
        newest[d.title] = max(newest.get(d.title, 0), d.version)
    return [_read(d, counts.get(d.id, 0), d.version == newest[d.title]) for d in docs]


@router.post("/knowledge/search", response_model=list[KnowledgeHit])
async def search(
    body: SearchRequest,
    session: AsyncSession = Depends(get_session),
    embed: Embedder = Depends(get_embedder),
) -> Any:
    try:
        return await svc.search_knowledge(
            session,
            embed,
            query=body.query,
            category=body.category,
            latest_only=body.versions == "latest",
            limit=body.limit,
        )
    except EmbeddingError as exc:
        raise _unavailable(exc) from exc


@router.post("/patients/{patient_id}/notes/search", response_model=list[NoteHit])
async def search_patient_notes(
    patient_id: uuid.UUID,
    body: NoteSearchRequest,
    session: AsyncSession = Depends(get_session),
    embed: Embedder = Depends(get_embedder),
    actor: str = Depends(current_actor),
) -> Any:
    if await session.get(Patient, patient_id) is None:
        raise HTTPException(404, "patient not found")
    try:
        hits = await svc.search_notes(
            session, embed, patient_id=patient_id, query=body.query, limit=body.limit
        )
    except EmbeddingError as exc:
        raise _unavailable(exc) from exc
    # Audit: a read that returns patient-linked content.
    await write_audit(
        session,
        actor=actor,
        action="note.search",
        entity_type="patient",
        entity_id=patient_id,
        details={"query": body.query, "chunk_ids": [str(h["chunk_id"]) for h in hits]},
    )
    await session.commit()
    return hits


@router.post("/knowledge/reindex-notes")
async def reindex_notes(
    patient_id: uuid.UUID | None = None,
    session: AsyncSession = Depends(get_session),
    embed: Embedder = Depends(get_embedder),
) -> dict[str, int]:
    """Backfill note_chunks for SOAP notes (e.g. seeded notes, or saves made while embeddings were
    unavailable)."""
    stmt = select(Encounter.id)
    if patient_id:
        stmt = stmt.where(Encounter.patient_id == patient_id)
    ids = list((await session.execute(stmt)).scalars())
    total = 0
    try:
        for eid in ids:
            total += await svc.index_soap_note(session, embed, eid)
    except EmbeddingError as exc:
        raise _unavailable(exc) from exc
    return {"encounters_scanned": len(ids), "chunks_written": total}


def _uuid_or_none(v: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(v)
    except ValueError:
        return None


def _read(doc: KnowledgeDocument, chunks: int, latest: bool) -> dict[str, Any]:
    return {
        "id": doc.id,
        "title": doc.title,
        "category": doc.category,
        "version": doc.version,
        "source_ref": doc.source_ref,
        "created_at": doc.created_at,
        "chunk_count": chunks,
        "is_latest": latest,
    }
