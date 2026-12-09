"""Idempotent synthetic seed. ALL DATA IS FICTIONAL, ILLUSTRATIVE POC CONTENT, NOT CLINICAL ADVICE.

Run: uv run python -m app.seed
Patients are keyed by MRN, clinicians by name, interactions by (drug_a, drug_b); re-running
inserts only what is missing.
"""

import asyncio
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import models as m
from app.db import SessionLocal, engine

POC = "POC illustrative data - pending clinical review"
NOW = datetime.now(UTC)


def ago(**kw: float) -> datetime:
    return NOW - timedelta(**kw)


CLINICIANS = [
    ("Dr. Rachel Moreno", "attending", "Cardiology"),
    ("Dr. Daniel Cho", "attending", "Internal Medicine"),
    ("Dr. Sofia Patel", "attending", "Pediatrics"),
    ("Nina Alvarez", "nurse", "Emergency"),
    ("Tom Reyes", "coordinator", "Scheduling"),
]

# Each patient: demographics + clinical content. `physician` is a clinician name.
PATIENTS: list[dict[str, Any]] = [
    {
        "mrn": "CF-1001",
        "first_name": "Elena",
        "last_name": "Vance",
        "dob": date(1958, 4, 12),
        "sex": "female",
        "blood_type": "A+",
        "physician": "Dr. Rachel Moreno",
        "meds": [
            ("Warfarin", "5 mg", "daily", "oral", "Atrial fibrillation"),
            ("Metoprolol", "50 mg", "BID", "oral", "Rate control / hypertension"),
            ("Atorvastatin", "40 mg", "nightly", "oral", "Hyperlipidemia"),
        ],
        "allergies": [("Penicillin", "Anaphylaxis", "severe")],
        "encounters": [
            {
                "type": "Emergency",
                "status": "closed",
                "complaint": "Palpitations",
                "room": "ED-2",
                "triage": 3,
                "started": ago(days=210),
                "closed": ago(days=210, hours=-5),
                "soap": (
                    "Intermittent palpitations x 3 days, no syncope.",
                    "HR 118 irregularly irregular, BP 136/84. ECG: atrial fibrillation.",
                    "New-onset atrial fibrillation, CHA2DS2-VASc 4.",
                    "Start warfarin, rate control with metoprolol, outpatient cardiology follow-up.",
                ),
            },
            {
                "type": "Emergency",
                "status": "open",
                "complaint": "Chest pressure radiating to left arm for 2 hours",
                "room": "ED-4",
                "triage": 2,
                "started": ago(hours=2),
                "closed": None,
                "vitals": [
                    ("Heart rate", "102", "bpm", "high", "60-100"),
                    ("Blood pressure", "148/92", "mmHg", "high", "<120/80"),
                    ("SpO2", "96", "%", "normal", "95-100"),
                    ("Temperature", "37.1", "C", "normal", "36.1-37.2"),
                    ("Respiratory rate", "20", "/min", "normal", "12-20"),
                ],
                "labs": [
                    ("Troponin I", "0.42", "ng/mL", "<0.04", "high"),
                    ("INR", "2.6", "", "0.8-1.2 (therapeutic 2-3 on warfarin)", "high"),
                    ("Creatinine", "1.1", "mg/dL", "0.6-1.2", "normal"),
                    ("Potassium", "4.1", "mmol/L", "3.5-5.0", "normal"),
                    ("LDL cholesterol", "142", "mg/dL", "<100", "high"),
                ],
            },
        ],
    },
    {
        "mrn": "CF-1002",
        "first_name": "Marcus",
        "last_name": "Webb",
        "dob": date(1962, 9, 3),
        "sex": "male",
        "blood_type": "O+",
        "physician": "Dr. Rachel Moreno",
        "meds": [
            ("Lisinopril", "20 mg", "daily", "oral", "Heart failure"),
            ("Spironolactone", "25 mg", "daily", "oral", "Heart failure"),
            ("Furosemide", "40 mg", "daily", "oral", "Fluid overload"),
        ],
        "allergies": [("Sulfa drugs", "Rash", "moderate")],
        "encounters": [
            {
                "type": "Outpatient",
                "status": "open",
                "complaint": "Worsening leg swelling and dyspnea",
                "room": "Clinic-3",
                "triage": 3,
                "started": ago(hours=1),
                "closed": None,
                "vitals": [
                    ("Heart rate", "88", "bpm", "normal", "60-100"),
                    ("Blood pressure", "126/78", "mmHg", "normal", "<130/80"),
                    ("SpO2", "93", "%", "low", "95-100"),
                    ("Weight", "96.4", "kg", "high", ""),
                ],
                "labs": [
                    ("BNP", "820", "pg/mL", "<100", "high"),
                    ("Potassium", "5.3", "mmol/L", "3.5-5.0", "high"),
                    ("Creatinine", "1.4", "mg/dL", "0.7-1.3", "high"),
                ],
            }
        ],
    },
    {
        "mrn": "CF-2001",
        "first_name": "Priya",
        "last_name": "Nair",
        "dob": date(1975, 1, 22),
        "sex": "female",
        "blood_type": "B+",
        "physician": "Dr. Daniel Cho",
        "meds": [
            ("Metformin", "1000 mg", "BID", "oral", "Type 2 diabetes"),
            ("Lisinopril", "10 mg", "daily", "oral", "Hypertension"),
            ("Atorvastatin", "20 mg", "nightly", "oral", "Hyperlipidemia"),
        ],
        "allergies": [("Latex", "Contact dermatitis", "mild")],
        "encounters": [
            {
                "type": "Outpatient",
                "status": "open",
                "complaint": "Diabetes follow-up, fatigue",
                "room": "Clinic-1",
                "triage": 4,
                "started": ago(minutes=40),
                "closed": None,
                "vitals": [
                    ("Heart rate", "76", "bpm", "normal", "60-100"),
                    ("Blood pressure", "138/86", "mmHg", "high", "<130/80"),
                    ("BMI", "31.2", "kg/m2", "high", "18.5-24.9"),
                ],
                "labs": [
                    ("HbA1c", "8.1", "%", "<7.0", "high"),
                    ("Fasting glucose", "162", "mg/dL", "70-99", "high"),
                    ("eGFR", "74", "mL/min", ">60", "normal"),
                ],
            }
        ],
    },
    {
        "mrn": "CF-2002",
        "first_name": "Harold",
        "last_name": "Jensen",
        "dob": date(1949, 11, 30),
        "sex": "male",
        "blood_type": "AB-",
        "physician": "Dr. Daniel Cho",
        "meds": [
            ("Tiotropium", "18 mcg", "daily", "inhaled", "COPD"),
            ("Albuterol", "2 puffs", "PRN", "inhaled", "COPD rescue"),
            ("Prednisone", "40 mg", "daily x5d", "oral", "COPD exacerbation"),
        ],
        "allergies": [("Codeine", "Nausea, vomiting", "mild")],
        "encounters": [
            {
                "type": "Emergency",
                "status": "open",
                "complaint": "Increased cough and wheeze x 3 days",
                "room": "ED-7",
                "triage": 3,
                "started": ago(hours=3),
                "closed": None,
                "vitals": [
                    ("Heart rate", "96", "bpm", "normal", "60-100"),
                    ("SpO2", "89", "%", "low", "95-100"),
                    ("Respiratory rate", "26", "/min", "high", "12-20"),
                ],
                "labs": [
                    ("WBC", "13.2", "x10^9/L", "4.0-11.0", "high"),
                    ("CRP", "48", "mg/L", "<5", "high"),
                ],
            }
        ],
    },
    {
        "mrn": "CF-3001",
        "first_name": "Lucas",
        "last_name": "Ortega",
        "dob": date(2016, 6, 8),
        "sex": "male",
        "blood_type": "O-",
        "physician": "Dr. Sofia Patel",
        "meds": [
            ("Albuterol", "2 puffs", "PRN", "inhaled", "Asthma"),
            ("Fluticasone", "44 mcg", "BID", "inhaled", "Asthma controller"),
        ],
        "allergies": [("Peanuts", "Hives, wheeze", "severe")],
        "encounters": [
            {
                "type": "Outpatient",
                "status": "open",
                "complaint": "Nighttime cough, wheeze after exercise",
                "room": "Peds-2",
                "triage": 4,
                "started": ago(minutes=25),
                "closed": None,
                "vitals": [
                    ("Heart rate", "94", "bpm", "normal", "70-110"),
                    ("SpO2", "97", "%", "normal", "95-100"),
                    ("Temperature", "36.8", "C", "normal", "36.1-37.2"),
                    ("Weight", "24.6", "kg", "normal", ""),
                ],
                "labs": [("Peak flow", "180", "L/min", "190-250 (predicted)", "low")],
            }
        ],
    },
    {
        "mrn": "CF-3002",
        "first_name": "Amara",
        "last_name": "Okafor",
        "dob": date(2021, 2, 14),
        "sex": "female",
        "blood_type": "B-",
        "physician": "Dr. Sofia Patel",
        "meds": [("Acetaminophen", "160 mg", "q6h PRN", "oral", "Fever / ear pain")],
        "allergies": [],
        "encounters": [
            {
                "type": "Outpatient",
                "status": "open",
                "complaint": "Fever and left ear pulling x 2 days",
                "room": "Peds-4",
                "triage": 3,
                "started": ago(minutes=55),
                "closed": None,
                "vitals": [
                    ("Heart rate", "128", "bpm", "high", "80-130"),
                    ("Temperature", "38.9", "C", "high", "36.1-37.2"),
                    ("Weight", "12.4", "kg", "normal", ""),
                ],
                "labs": [],
            }
        ],
    },
]

INTERACTIONS: list[tuple[str, str, str, str, str]] = [
    (
        "Warfarin",
        "Aspirin",
        "high",
        "Additive anticoagulant/antiplatelet effect; GI and other bleeding",
        "Avoid unless clearly indicated; monitor INR and bleeding closely",
    ),
    (
        "Warfarin",
        "Ibuprofen",
        "high",
        "NSAID antiplatelet effect plus GI mucosal injury",
        "Avoid; use acetaminophen if possible",
    ),
    (
        "Warfarin",
        "Amiodarone",
        "high",
        "CYP2C9 inhibition raises warfarin levels",
        "Reduce warfarin dose; monitor INR frequently",
    ),
    (
        "Warfarin",
        "Metronidazole",
        "high",
        "Inhibits warfarin metabolism, INR rises",
        "Avoid or reduce warfarin dose and monitor INR",
    ),
    (
        "Warfarin",
        "Fluconazole",
        "high",
        "CYP2C9 inhibition raises warfarin levels",
        "Reduce warfarin dose; monitor INR",
    ),
    (
        "Warfarin",
        "Ciprofloxacin",
        "moderate",
        "May increase INR via gut flora and metabolism changes",
        "Monitor INR",
    ),
    (
        "Simvastatin",
        "Clarithromycin",
        "high",
        "CYP3A4 inhibition raises statin levels; rhabdomyolysis risk",
        "Hold simvastatin during clarithromycin",
    ),
    (
        "Simvastatin",
        "Amiodarone",
        "moderate",
        "Raised simvastatin exposure",
        "Limit simvastatin to 20 mg/day",
    ),
    (
        "Atorvastatin",
        "Gemfibrozil",
        "moderate",
        "Increased myopathy risk",
        "Prefer fenofibrate or lower statin dose",
    ),
    (
        "Lisinopril",
        "Spironolactone",
        "moderate",
        "Additive potassium retention",
        "Monitor potassium and renal function",
    ),
    ("Lisinopril", "Potassium chloride", "moderate", "Hyperkalemia risk", "Monitor potassium"),
    (
        "Lisinopril",
        "Ibuprofen",
        "moderate",
        "NSAIDs blunt ACE-inhibitor effect and risk kidney injury",
        "Avoid prolonged use; monitor renal function",
    ),
    (
        "Digoxin",
        "Amiodarone",
        "high",
        "Raises digoxin levels",
        "Reduce digoxin dose by about half; monitor levels",
    ),
    (
        "Digoxin",
        "Verapamil",
        "high",
        "Raises digoxin levels; additive AV block",
        "Reduce digoxin dose; monitor ECG and levels",
    ),
    (
        "Metoprolol",
        "Verapamil",
        "high",
        "Additive bradycardia and AV block",
        "Avoid combination; monitor heart rate if unavoidable",
    ),
    (
        "Clopidogrel",
        "Omeprazole",
        "moderate",
        "CYP2C19 inhibition reduces clopidogrel activation",
        "Prefer pantoprazole",
    ),
    ("Sildenafil", "Nitroglycerin", "high", "Severe hypotension", "Contraindicated"),
    (
        "Methotrexate",
        "Trimethoprim",
        "high",
        "Additive antifolate effect; bone marrow suppression",
        "Avoid combination",
    ),
    (
        "Methotrexate",
        "Amoxicillin",
        "moderate",
        "Reduced methotrexate clearance",
        "Monitor methotrexate levels and blood counts",
    ),
    ("Linezolid", "Sertraline", "high", "Serotonin syndrome risk", "Avoid or monitor very closely"),
    (
        "Tramadol",
        "Sertraline",
        "high",
        "Serotonin syndrome and seizure risk",
        "Avoid; choose a different analgesic",
    ),
    (
        "Tramadol",
        "Fluoxetine",
        "moderate",
        "Serotonin syndrome risk; reduced tramadol efficacy",
        "Monitor; consider alternatives",
    ),
    (
        "Aspirin",
        "Ibuprofen",
        "moderate",
        "Ibuprofen can block aspirin's antiplatelet effect; GI bleeding",
        "Separate dosing or avoid ibuprofen",
    ),
    (
        "Aspirin",
        "Clopidogrel",
        "moderate",
        "Additive bleeding risk (sometimes intended dual therapy)",
        "Use only when indicated; monitor bleeding",
    ),
    ("Aspirin", "Heparin", "moderate", "Additive bleeding risk", "Monitor for bleeding"),
    (
        "Theophylline",
        "Ciprofloxacin",
        "moderate",
        "Raises theophylline levels",
        "Monitor levels; reduce dose",
    ),
    (
        "Lithium",
        "Ibuprofen",
        "moderate",
        "NSAIDs raise lithium levels",
        "Monitor lithium levels or avoid NSAID",
    ),
    (
        "Prednisone",
        "Ibuprofen",
        "moderate",
        "Additive GI ulcer and bleeding risk",
        "Consider gastroprotection",
    ),
    ("Amoxicillin", "Allopurinol", "low", "Higher rate of skin rash", "Monitor for rash"),
    (
        "Levothyroxine",
        "Calcium carbonate",
        "low",
        "Reduced levothyroxine absorption",
        "Separate doses by 4 hours",
    ),
    (
        "Insulin",
        "Metoprolol",
        "low",
        "Beta-blocker can mask hypoglycemia symptoms",
        "Monitor glucose",
    ),
]


async def seed_clinicians(s: AsyncSession) -> dict[str, m.Clinician]:
    out: dict[str, m.Clinician] = {}
    for name, role, dept in CLINICIANS:
        c = (
            await s.execute(select(m.Clinician).where(m.Clinician.name == name))
        ).scalar_one_or_none()
        if c is None:
            c = m.Clinician(name=name, role=role, department=dept)
            s.add(c)
        out[name] = c
    await s.flush()
    return out


async def seed_patient(s: AsyncSession, p: dict[str, Any], docs: dict[str, m.Clinician]) -> bool:
    if (await s.execute(select(m.Patient).where(m.Patient.mrn == p["mrn"]))).scalar_one_or_none():
        return False
    pat = m.Patient(
        mrn=p["mrn"],
        first_name=p["first_name"],
        last_name=p["last_name"],
        dob=p["dob"],
        sex=p["sex"],
        blood_type=p["blood_type"],
        primary_physician_id=docs[p["physician"]].id,
    )
    s.add(pat)
    await s.flush()
    for name, dose, freq, route, ind in p["meds"]:
        s.add(
            m.Medication(
                patient_id=pat.id, name=name, dose=dose, frequency=freq, route=route, indication=ind
            )
        )
    for substance, reaction, severity in p["allergies"]:
        s.add(
            m.Allergy(patient_id=pat.id, substance=substance, reaction=reaction, severity=severity)
        )
    for e in p["encounters"]:
        enc = m.Encounter(
            patient_id=pat.id,
            encounter_type=e["type"],
            status=e["status"],
            chief_complaint=e["complaint"],
            room=e["room"],
            triage_level=e["triage"],
            started_at=e["started"],
            closed_at=e["closed"],
        )
        s.add(enc)
        await s.flush()
        for code, value, unit, status, ref in e.get("vitals", []):
            s.add(
                m.Vital(
                    patient_id=pat.id,
                    encounter_id=enc.id,
                    code=code,
                    value=value,
                    unit=unit,
                    status=status,
                    reference_range=ref,
                    recorded_at=e["started"],
                )
            )
        for test, value, unit, ref, flag in e.get("labs", []):
            s.add(
                m.LabResult(
                    patient_id=pat.id,
                    encounter_id=enc.id,
                    test_name=test,
                    value=value,
                    unit=unit,
                    reference_range=ref,
                    flag=flag,
                    collected_at=e["started"],
                )
            )
        if "soap" in e:
            sub, obj, ass, plan = e["soap"]
            s.add(
                m.SoapNote(
                    encounter_id=enc.id,
                    subjective=sub,
                    objective=obj,
                    assessment=ass,
                    plan=plan,
                    updated_by=docs[p["physician"]].id,
                )
            )
    # One routine follow-up per patient so appointment lists are not empty.
    s.add(
        m.Appointment(
            patient_id=pat.id,
            clinician_id=docs[p["physician"]].id,
            department=docs[p["physician"]].department,
            scheduled_at=NOW + timedelta(days=30),
            reason="Routine follow-up",
        )
    )
    return True


async def seed_interactions(s: AsyncSession) -> int:
    added = 0
    for a, b, sev, mech, rec in INTERACTIONS:
        exists = (
            await s.execute(
                select(m.DrugInteraction).where(
                    m.DrugInteraction.drug_a == a, m.DrugInteraction.drug_b == b
                )
            )
        ).scalar_one_or_none()
        if exists is None:
            s.add(
                m.DrugInteraction(
                    drug_a=a,
                    drug_b=b,
                    severity=sev,
                    mechanism=mech,
                    recommendation=rec,
                    source_ref=POC,
                )
            )
            added += 1
    return added


async def main() -> None:
    async with SessionLocal() as s:
        docs = await seed_clinicians(s)
        new = [p["mrn"] for p in PATIENTS if await seed_patient(s, p, docs)]
        added = await seed_interactions(s)
        await s.commit()
    print(f"patients added: {new or 'none (already seeded)'}; interactions added: {added}")
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
