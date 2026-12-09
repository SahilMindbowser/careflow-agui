from __future__ import annotations

import uuid
import zlib
from datetime import date, datetime
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    JSON,
    CheckConstraint,
    Computed,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.config import settings

DIM = settings.embedding_dim


class Base(DeclarativeBase):
    pass


def pk() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)


def fk(target: str, nullable: bool = False) -> Mapped[Any]:
    return mapped_column(UUID(as_uuid=True), ForeignKey(target), nullable=nullable, index=True)


def now() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


def enum_check(col: str, values: tuple[str, ...]) -> CheckConstraint:
    vals = ", ".join(f"'{v}'" for v in values)
    tag = zlib.crc32("|".join(values).encode())
    return CheckConstraint(f"{col} IN ({vals})", name=f"ck_{col}_{tag}")


# ---------- Clinical ----------
class Clinician(Base):
    __tablename__ = "clinicians"
    __table_args__ = (enum_check("role", ("attending", "nurse", "coordinator")),)
    id: Mapped[uuid.UUID] = pk()
    name: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(20))
    department: Mapped[str] = mapped_column(String(100))


class Patient(Base):
    __tablename__ = "patients"
    id: Mapped[uuid.UUID] = pk()
    mrn: Mapped[str] = mapped_column(String(30), unique=True)
    first_name: Mapped[str] = mapped_column(String(100))
    last_name: Mapped[str] = mapped_column(String(100), index=True)
    dob: Mapped[date] = mapped_column(Date)
    sex: Mapped[str] = mapped_column(String(10))
    blood_type: Mapped[str | None] = mapped_column(String(5))
    primary_physician_id: Mapped[uuid.UUID | None] = fk("clinicians.id", nullable=True)
    created_at: Mapped[datetime] = now()


class Encounter(Base):
    __tablename__ = "encounters"
    __table_args__ = (enum_check("status", ("open", "closed")),)
    id: Mapped[uuid.UUID] = pk()
    patient_id: Mapped[uuid.UUID] = fk("patients.id")
    encounter_type: Mapped[str] = mapped_column(String(50))
    status: Mapped[str] = mapped_column(String(10), default="open")
    chief_complaint: Mapped[str | None] = mapped_column(Text)
    room: Mapped[str | None] = mapped_column(String(20))
    triage_level: Mapped[int | None] = mapped_column(Integer)
    started_at: Mapped[datetime] = now()
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Vital(Base):
    __tablename__ = "vitals"
    id: Mapped[uuid.UUID] = pk()
    patient_id: Mapped[uuid.UUID] = fk("patients.id")
    encounter_id: Mapped[uuid.UUID | None] = fk("encounters.id", nullable=True)
    code: Mapped[str] = mapped_column(String(50))
    value: Mapped[str] = mapped_column(String(50))
    unit: Mapped[str | None] = mapped_column(String(20))
    status: Mapped[str | None] = mapped_column(String(20))
    reference_range: Mapped[str | None] = mapped_column(String(50))
    recorded_at: Mapped[datetime] = now()


class LabResult(Base):
    __tablename__ = "lab_results"
    id: Mapped[uuid.UUID] = pk()
    patient_id: Mapped[uuid.UUID] = fk("patients.id")
    encounter_id: Mapped[uuid.UUID | None] = fk("encounters.id", nullable=True)
    test_name: Mapped[str] = mapped_column(String(100))
    value: Mapped[str] = mapped_column(String(50))
    unit: Mapped[str | None] = mapped_column(String(20))
    reference_range: Mapped[str | None] = mapped_column(String(50))
    flag: Mapped[str | None] = mapped_column(String(20))
    collected_at: Mapped[datetime] = now()


class Medication(Base):
    __tablename__ = "medications"
    __table_args__ = (enum_check("status", ("active", "held", "stopped")),)
    id: Mapped[uuid.UUID] = pk()
    patient_id: Mapped[uuid.UUID] = fk("patients.id")
    name: Mapped[str] = mapped_column(String(200))
    dose: Mapped[str | None] = mapped_column(String(50))
    frequency: Mapped[str | None] = mapped_column(String(50))
    route: Mapped[str | None] = mapped_column(String(30))
    indication: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(10), default="active")
    started_at: Mapped[datetime] = now()


class Allergy(Base):
    __tablename__ = "allergies"
    id: Mapped[uuid.UUID] = pk()
    patient_id: Mapped[uuid.UUID] = fk("patients.id")
    substance: Mapped[str] = mapped_column(String(200))
    reaction: Mapped[str | None] = mapped_column(String(200))
    severity: Mapped[str | None] = mapped_column(String(20))
    recorded_at: Mapped[datetime] = now()


class SoapNote(Base):
    __tablename__ = "soap_notes"
    id: Mapped[uuid.UUID] = pk()
    encounter_id: Mapped[uuid.UUID] = fk("encounters.id")
    subjective: Mapped[str] = mapped_column(Text, default="")
    objective: Mapped[str] = mapped_column(Text, default="")
    assessment: Mapped[str] = mapped_column(Text, default="")
    plan: Mapped[str] = mapped_column(Text, default="")
    updated_by: Mapped[uuid.UUID | None] = fk("clinicians.id", nullable=True)
    updated_at: Mapped[datetime] = now()
    version: Mapped[int] = mapped_column(Integer, default=1)


class ClinicalOrder(Base):
    __tablename__ = "clinical_orders"
    __table_args__ = (
        enum_check("category", ("lab", "medication", "imaging", "consult")),
        enum_check("priority", ("stat", "urgent", "routine")),
        enum_check("status", ("pending", "approved", "rejected", "placed")),
    )
    id: Mapped[uuid.UUID] = pk()
    encounter_id: Mapped[uuid.UUID | None] = fk("encounters.id", nullable=True)
    patient_id: Mapped[uuid.UUID] = fk("patients.id")
    category: Mapped[str] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(String(200))
    details: Mapped[str | None] = mapped_column(Text)
    priority: Mapped[str] = mapped_column(String(10), default="routine")
    rationale: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(10), default="pending")
    proposed_by: Mapped[str | None] = mapped_column(String(100))
    decided_by: Mapped[uuid.UUID | None] = fk("clinicians.id", nullable=True)
    decision_note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = now()


class Appointment(Base):
    __tablename__ = "appointments"
    id: Mapped[uuid.UUID] = pk()
    patient_id: Mapped[uuid.UUID] = fk("patients.id")
    clinician_id: Mapped[uuid.UUID | None] = fk("clinicians.id", nullable=True)
    department: Mapped[str] = mapped_column(String(100))
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    reason: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="scheduled")


# ---------- Knowledge ----------
class KnowledgeDocument(Base):
    __tablename__ = "knowledge_documents"
    __table_args__ = (
        enum_check("category", ("guideline", "drug_monograph", "hospital_sop", "formulary")),
    )
    id: Mapped[uuid.UUID] = pk()
    title: Mapped[str] = mapped_column(String(300), index=True)
    category: Mapped[str] = mapped_column(String(30))
    version: Mapped[int] = mapped_column(Integer, default=1)
    source_ref: Mapped[str | None] = mapped_column(String(300))
    uploaded_by: Mapped[uuid.UUID | None] = fk("clinicians.id", nullable=True)
    created_at: Mapped[datetime] = now()


class KnowledgeChunk(Base):
    __tablename__ = "knowledge_chunks"
    __table_args__ = (
        Index("ix_kc_tsv", "tsv", postgresql_using="gin"),
        Index(
            "ix_kc_embedding",
            "embedding",
            postgresql_using="hnsw",
            postgresql_with={"m": 16, "ef_construction": 64},
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )
    id: Mapped[uuid.UUID] = pk()
    document_id: Mapped[uuid.UUID] = fk("knowledge_documents.id")
    chunk_index: Mapped[int] = mapped_column(Integer)
    content: Mapped[str] = mapped_column(Text)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    tsv: Mapped[Any] = mapped_column(
        TSVECTOR, Computed("to_tsvector('english', content)", persisted=True)
    )
    embedding: Mapped[Any] = mapped_column(Vector(DIM))


class NoteChunk(Base):
    __tablename__ = "note_chunks"
    __table_args__ = (
        enum_check("source_type", ("soap_note", "consult", "discharge_summary")),
        Index("ix_nc_tsv", "tsv", postgresql_using="gin"),
        Index(
            "ix_nc_embedding",
            "embedding",
            postgresql_using="hnsw",
            postgresql_with={"m": 16, "ef_construction": 64},
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )
    id: Mapped[uuid.UUID] = pk()
    patient_id: Mapped[uuid.UUID] = fk("patients.id")
    encounter_id: Mapped[uuid.UUID | None] = fk("encounters.id", nullable=True)
    source_type: Mapped[str] = mapped_column(String(30))
    content: Mapped[str] = mapped_column(Text)
    tsv: Mapped[Any] = mapped_column(
        TSVECTOR, Computed("to_tsvector('english', content)", persisted=True)
    )
    embedding: Mapped[Any] = mapped_column(Vector(DIM))


class DrugInteraction(Base):
    __tablename__ = "drug_interactions"
    __table_args__ = (enum_check("severity", ("high", "moderate", "low")),)
    id: Mapped[uuid.UUID] = pk()
    drug_a: Mapped[str] = mapped_column(String(200), index=True)
    drug_b: Mapped[str] = mapped_column(String(200), index=True)
    severity: Mapped[str] = mapped_column(String(10))
    mechanism: Mapped[str | None] = mapped_column(Text)
    recommendation: Mapped[str | None] = mapped_column(Text)
    source_ref: Mapped[str | None] = mapped_column(String(300))


# ---------- Agent & audit ----------
class AgentThread(Base):
    __tablename__ = "agent_threads"
    thread_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    patient_id: Mapped[uuid.UUID | None] = fk("patients.id", nullable=True)
    clinician_id: Mapped[uuid.UUID | None] = fk("clinicians.id", nullable=True)
    messages_json: Mapped[list[Any]] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = now()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[uuid.UUID] = pk()
    actor_id: Mapped[str | None] = mapped_column(String(100), index=True)
    action: Mapped[str] = mapped_column(String(100), index=True)
    entity_type: Mapped[str] = mapped_column(String(50))
    entity_id: Mapped[str | None] = mapped_column(String(100))
    details_json: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = now()
