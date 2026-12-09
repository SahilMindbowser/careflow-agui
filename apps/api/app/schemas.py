import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, create_model


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


def optional(model: type[BaseModel], name: str) -> type[BaseModel]:
    """Build a PATCH schema: every field of `model` becomes optional."""
    fields: dict[str, Any] = {k: (Any, None) for k, f in model.model_fields.items()}
    return create_model(name, **fields)


# ---- Clinicians
class ClinicianCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    role: Literal["attending", "nurse", "coordinator"]
    department: str = Field(min_length=1, max_length=100)


class ClinicianRead(ClinicianCreate, ORM):
    id: uuid.UUID


# ---- Patients
class PatientCreate(BaseModel):
    mrn: str = Field(min_length=1, max_length=30)
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    dob: date
    sex: Literal["female", "male", "other", "unknown"]
    blood_type: str | None = Field(default=None, max_length=5)
    primary_physician_id: uuid.UUID | None = None


class PatientRead(PatientCreate, ORM):
    id: uuid.UUID
    created_at: datetime


# ---- Encounters
class EncounterCreate(BaseModel):
    patient_id: uuid.UUID
    encounter_type: str = Field(min_length=1, max_length=50)
    status: Literal["open", "closed"] = "open"
    chief_complaint: str | None = None
    room: str | None = Field(default=None, max_length=20)
    triage_level: int | None = Field(default=None, ge=1, le=5)


class EncounterRead(EncounterCreate, ORM):
    id: uuid.UUID
    started_at: datetime
    closed_at: datetime | None = None


# ---- Vitals / labs
class VitalCreate(BaseModel):
    patient_id: uuid.UUID
    encounter_id: uuid.UUID | None = None
    code: str = Field(min_length=1, max_length=50)
    value: str = Field(min_length=1, max_length=50)
    unit: str | None = None
    status: str | None = None
    reference_range: str | None = None
    recorded_at: datetime | None = None


class VitalRead(ORM):
    id: uuid.UUID
    patient_id: uuid.UUID
    encounter_id: uuid.UUID | None
    code: str
    value: str
    unit: str | None
    status: str | None
    reference_range: str | None
    recorded_at: datetime


class LabCreate(BaseModel):
    patient_id: uuid.UUID
    encounter_id: uuid.UUID | None = None
    test_name: str = Field(min_length=1, max_length=100)
    value: str = Field(min_length=1, max_length=50)
    unit: str | None = None
    reference_range: str | None = None
    flag: str | None = None
    collected_at: datetime | None = None


class LabRead(ORM):
    id: uuid.UUID
    patient_id: uuid.UUID
    encounter_id: uuid.UUID | None
    test_name: str
    value: str
    unit: str | None
    reference_range: str | None
    flag: str | None
    collected_at: datetime


# ---- Medications / allergies
class MedicationCreate(BaseModel):
    patient_id: uuid.UUID
    name: str = Field(min_length=1, max_length=200)
    dose: str | None = None
    frequency: str | None = None
    route: str | None = None
    indication: str | None = None
    status: Literal["active", "held", "stopped"] = "active"


class MedicationRead(MedicationCreate, ORM):
    id: uuid.UUID
    started_at: datetime


class AllergyCreate(BaseModel):
    patient_id: uuid.UUID
    substance: str = Field(min_length=1, max_length=200)
    reaction: str | None = None
    severity: Literal["mild", "moderate", "severe"] | None = None


class AllergyRead(AllergyCreate, ORM):
    id: uuid.UUID
    recorded_at: datetime


# ---- SOAP notes
class SoapNoteWrite(BaseModel):
    subjective: str = ""
    objective: str = ""
    assessment: str = ""
    plan: str = ""
    expected_version: int | None = Field(
        default=None,
        description="If set, the save fails with 409 unless it matches the stored version.",
    )


class SoapNoteRead(ORM):
    id: uuid.UUID
    encounter_id: uuid.UUID
    subjective: str
    objective: str
    assessment: str
    plan: str
    updated_by: uuid.UUID | None
    updated_at: datetime
    version: int


# ---- Orders
class OrderCreate(BaseModel):
    patient_id: uuid.UUID
    encounter_id: uuid.UUID | None = None
    category: Literal["lab", "medication", "imaging", "consult"]
    title: str = Field(min_length=1, max_length=200)
    details: str | None = None
    priority: Literal["stat", "urgent", "routine"] = "routine"
    rationale: str | None = None
    status: Literal["pending", "approved", "rejected", "placed"] = "pending"
    proposed_by: str | None = None
    decision_note: str | None = None


class OrderRead(OrderCreate, ORM):
    id: uuid.UUID
    decided_by: uuid.UUID | None
    created_at: datetime


class OrderDecision(BaseModel):
    decision: Literal["approved", "rejected", "placed"]
    note: str | None = None


# ---- Appointments
class AppointmentCreate(BaseModel):
    patient_id: uuid.UUID
    clinician_id: uuid.UUID | None = None
    department: str = Field(min_length=1, max_length=100)
    scheduled_at: datetime
    reason: str | None = None
    status: Literal["scheduled", "completed", "cancelled", "no_show"] = "scheduled"


class AppointmentRead(AppointmentCreate, ORM):
    id: uuid.UUID


# ---- Interactions / audit
class InteractionRead(ORM):
    id: uuid.UUID
    drug_a: str
    drug_b: str
    severity: str
    mechanism: str | None
    recommendation: str | None
    source_ref: str | None


class AuditEventCreate(BaseModel):
    action: str = Field(pattern=r"^(proposal|approval|agent)\.[a-z_.]+$")
    entity_type: str
    entity_id: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class AuditRead(ORM):
    id: uuid.UUID
    actor_id: str | None
    action: str
    entity_type: str
    entity_id: str | None
    details_json: dict[str, Any]
    created_at: datetime


# ---- Knowledge
KnowledgeCategory = Literal["guideline", "drug_monograph", "hospital_sop", "formulary"]


class KnowledgeDocumentCreate(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    category: KnowledgeCategory
    content: str = Field(min_length=1, max_length=500_000)
    source_ref: str | None = Field(default=None, max_length=300)


class KnowledgeDocumentRead(ORM):
    id: uuid.UUID
    title: str
    category: str
    version: int
    source_ref: str | None
    created_at: datetime
    chunk_count: int = 0
    is_latest: bool = True


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=1000)
    category: KnowledgeCategory | None = None
    limit: int = Field(default=8, ge=1, le=20)
    versions: Literal["latest", "all"] = "latest"


class KnowledgeHit(BaseModel):
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_title: str
    category: str
    version: int
    chunk_index: int
    score: float
    semantic_rank: int | None
    keyword_rank: int | None
    heading: str | None
    excerpt: str
    content: str


class NoteSearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=1000)
    limit: int = Field(default=8, ge=1, le=20)


class NoteHit(BaseModel):
    chunk_id: uuid.UUID
    patient_id: uuid.UUID
    encounter_id: uuid.UUID | None
    source_type: str
    score: float
    excerpt: str
    content: str


# ---- Agent threads
class AgentThreadWrite(BaseModel):
    patient_id: uuid.UUID | None = None
    messages: list[Any] = Field(default_factory=list)


class AgentThreadRead(ORM):
    thread_id: str
    patient_id: uuid.UUID | None
    clinician_id: uuid.UUID | None
    messages_json: list[Any]
    created_at: datetime
    updated_at: datetime
