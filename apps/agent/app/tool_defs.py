"""Tool schemas shown to the model, and the pydantic models that validate its arguments.

Patient IDs are deliberately absent from every schema: the server injects the active patient."""

from typing import Any, Literal

from pydantic import BaseModel, Field

Category = Literal["guideline", "drug_monograph", "hospital_sop", "formulary"]
Section = Literal["subjective", "objective", "assessment", "plan"]


class SearchKnowledgeArgs(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    category: Category | None = None


class SearchNotesArgs(BaseModel):
    query: str = Field(min_length=1, max_length=500)


class NoArgs(BaseModel):
    pass


class VitalsLabsArgs(BaseModel):
    window: Literal["24h", "7d", "30d", "all"] = "7d"


class CheckInteractionsArgs(BaseModel):
    medications: list[str] = Field(min_length=1, max_length=10)


class DraftSoapArgs(BaseModel):
    section: Section
    text: str = Field(min_length=1, max_length=6000)


class ProposeOrderArgs(BaseModel):
    category: Literal["lab", "medication", "imaging", "consult"]
    title: str = Field(min_length=1, max_length=200)
    priority: Literal["stat", "urgent", "routine"] = "routine"
    details: str | None = None
    rationale: str | None = None
    medication_name: str | None = Field(default=None, description="Drug name for medication orders")


class ProposeAppointmentArgs(BaseModel):
    department: str = Field(min_length=1, max_length=100)
    scheduled_at: str = Field(description="ISO 8601 date-time")
    reason: str | None = None


ARG_MODELS: dict[str, type[BaseModel]] = {
    "search_clinical_knowledge": SearchKnowledgeArgs,
    "search_patient_notes": SearchNotesArgs,
    "get_patient_summary": NoArgs,
    "get_vitals_and_labs": VitalsLabsArgs,
    "get_medications_and_allergies": NoArgs,
    "check_drug_interactions": CheckInteractionsArgs,
    "draft_soap_section": DraftSoapArgs,
    "propose_clinical_order": ProposeOrderArgs,
    "propose_appointment": ProposeAppointmentArgs,
    "propose_soap_save": NoArgs,
}

# Frontend tools: the agent emits the call and ends the run; the web app shows an approval card and
# performs the write only after the clinician approves, then replies with a tool message.
PROPOSAL_TOOLS = {"propose_clinical_order", "propose_appointment", "propose_soap_save"}

STEP_NAMES = {
    "get_patient_summary": "Fetching patient chart",
    "get_vitals_and_labs": "Reviewing vitals and labs",
    "get_medications_and_allergies": "Reviewing medications and allergies",
    "search_clinical_knowledge": "Searching clinical knowledge base",
    "search_patient_notes": "Searching patient notes",
    "check_drug_interactions": "Checking drug interactions",
    "draft_soap_section": "Drafting SOAP note",
}


def _fn(name: str, description: str, props: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": props, "required": required},
        },
    }


_S = {"type": "string"}
TOOLS: list[dict[str, Any]] = [
    _fn(
        "search_clinical_knowledge",
        "Search hospital guidelines, drug monographs, SOPs and the formulary. Use for any question "
        "about protocols or recommendations, and cite the sources you use.",
        {
            "query": _S,
            "category": {
                "type": "string",
                "enum": ["guideline", "drug_monograph", "hospital_sop", "formulary"],
            },
        },
        ["query"],
    ),
    _fn(
        "search_patient_notes",
        "Search the ACTIVE patient's prior notes (SOAP notes, consults). Cannot search other patients.",
        {"query": _S},
        ["query"],
    ),
    _fn(
        "get_patient_summary",
        "Demographics, current encounter status and chief complaint, and active problems for the active patient.",
        {},
        [],
    ),
    _fn(
        "get_vitals_and_labs",
        "Recent vitals and lab results with reference ranges and abnormal flags.",
        {"window": {"type": "string", "enum": ["24h", "7d", "30d", "all"]}},
        [],
    ),
    _fn(
        "get_medications_and_allergies",
        "Active medications and documented allergies for the active patient.",
        {},
        [],
    ),
    _fn(
        "check_drug_interactions",
        "Check candidate drugs against the patient's active medications, allergies and the curated "
        "interaction table. REQUIRED before proposing any medication order.",
        {"medications": {"type": "array", "items": _S, "description": "Candidate drug names"}},
        ["medications"],
    ),
    _fn(
        "draft_soap_section",
        "Write text into one section of the SOAP note editor. This only drafts on screen; it does NOT save.",
        {
            "section": {
                "type": "string",
                "enum": ["subjective", "objective", "assessment", "plan"],
            },
            "text": _S,
        },
        ["section", "text"],
    ),
    _fn(
        "propose_clinical_order",
        "Propose a clinical order. The clinician must approve it before anything is saved.",
        {
            "category": {"type": "string", "enum": ["lab", "medication", "imaging", "consult"]},
            "title": _S,
            "priority": {"type": "string", "enum": ["stat", "urgent", "routine"]},
            "details": _S,
            "rationale": _S,
            "medication_name": {
                "type": "string",
                "description": "Drug name, for medication orders",
            },
        },
        ["category", "title", "priority", "rationale"],
    ),
    _fn(
        "propose_appointment",
        "Propose an appointment. The clinician must approve it before anything is saved.",
        {
            "department": _S,
            "scheduled_at": {"type": "string", "description": "ISO 8601 date-time, in the future"},
            "reason": _S,
        },
        ["department", "scheduled_at", "reason"],
    ),
    _fn(
        "propose_soap_save",
        "Propose saving the drafted SOAP note. The clinician must approve it.",
        {},
        [],
    ),
]
