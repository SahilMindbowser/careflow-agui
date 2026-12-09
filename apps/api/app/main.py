from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app import models as m
from app import schemas as s
from app.config import settings
from app.crud import crud_router
from app.db import engine
from app.routers import clinical, knowledge

app = FastAPI(title="CareFlow Core API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.cors_origin],
    allow_methods=["*"],
    allow_headers=["*"],
)

api = APIRouter(prefix="/api")
api.include_router(
    crud_router(
        path="/clinicians",
        model=m.Clinician,
        create=s.ClinicianCreate,
        read=s.ClinicianRead,
        entity="clinician",
        filters=("role", "department"),
        order_by="name",
    )
)
api.include_router(
    crud_router(
        path="/patients",
        model=m.Patient,
        create=s.PatientCreate,
        read=s.PatientRead,
        entity="patient",
        search=("first_name", "last_name", "mrn"),
        order_by="last_name",
    )
)
api.include_router(
    crud_router(
        path="/encounters",
        model=m.Encounter,
        create=s.EncounterCreate,
        read=s.EncounterRead,
        entity="encounter",
        filters=("patient_id", "status", "triage_level"),
        order_by="started_at",
        descending=True,
    )
)
api.include_router(
    crud_router(
        path="/vitals",
        model=m.Vital,
        create=s.VitalCreate,
        read=s.VitalRead,
        entity="vital",
        filters=("patient_id", "encounter_id", "code"),
        order_by="recorded_at",
        descending=True,
    )
)
api.include_router(
    crud_router(
        path="/labs",
        model=m.LabResult,
        create=s.LabCreate,
        read=s.LabRead,
        entity="lab",
        filters=("patient_id", "encounter_id", "flag"),
        order_by="collected_at",
        descending=True,
    )
)
api.include_router(
    crud_router(
        path="/medications",
        model=m.Medication,
        create=s.MedicationCreate,
        read=s.MedicationRead,
        entity="medication",
        filters=("patient_id", "status"),
        order_by="started_at",
        descending=True,
    )
)
api.include_router(
    crud_router(
        path="/allergies",
        model=m.Allergy,
        create=s.AllergyCreate,
        read=s.AllergyRead,
        entity="allergy",
        filters=("patient_id",),
        order_by="recorded_at",
        descending=True,
        deletable=True,
    )
)
api.include_router(
    crud_router(
        path="/orders",
        model=m.ClinicalOrder,
        create=s.OrderCreate,
        read=s.OrderRead,
        entity="order",
        filters=("patient_id", "encounter_id", "status", "category"),
        order_by="created_at",
        descending=True,
        updatable=False,
    )
)
api.include_router(
    crud_router(
        path="/appointments",
        model=m.Appointment,
        create=s.AppointmentCreate,
        read=s.AppointmentRead,
        entity="appointment",
        filters=("patient_id", "clinician_id", "status"),
        order_by="scheduled_at",
        deletable=True,
    )
)
api.include_router(clinical.router)
api.include_router(knowledge.router)
app.include_router(api)


@app.get("/health")
async def health() -> dict[str, object]:
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
            ext = (
                await conn.execute(text("SELECT 1 FROM pg_extension WHERE extname='vector'"))
            ).scalar()
        return {"status": "ok", "database": "ok", "pgvector": bool(ext)}
    except Exception as exc:  # noqa: BLE001
        return {"status": "degraded", "database": "unreachable", "detail": type(exc).__name__}
