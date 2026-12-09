"""Drug-interaction and allergy checking against the curated POC table (not model-generated)."""

import re
from typing import Any

POC_NOTE = "Illustrative POC data pending clinical review; not a substitute for pharmacist review."

# Allergy class -> drugs commonly cross-reacting. Illustrative POC mapping.
ALLERGY_CLASSES: dict[str, set[str]] = {
    "penicillin": {
        "penicillin",
        "amoxicillin",
        "ampicillin",
        "piperacillin",
        "nafcillin",
        "oxacillin",
        "dicloxacillin",
        "amoxicillin-clavulanate",
        "augmentin",
    },
    "sulfa": {
        "sulfa",
        "sulfamethoxazole",
        "trimethoprim-sulfamethoxazole",
        "bactrim",
        "sulfasalazine",
    },
    "nsaid": {"ibuprofen", "naproxen", "ketorolac", "diclofenac", "aspirin"},
    "codeine": {"codeine", "morphine", "hydrocodone", "oxycodone"},
}
SEVERITY_FROM_ALLERGY = {"severe": "high", "moderate": "moderate", "mild": "low"}


def norm(name: str) -> str:
    return re.sub(r"[^a-z\- ]", "", name.lower()).strip()


def same(a: str, b: str) -> bool:
    a, b = norm(a), norm(b)
    return bool(a and b and (a == b or a in b.split() or b in a.split() or a in b or b in a))


def check(
    candidates: list[str],
    active_meds: list[str],
    allergies: list[dict[str, Any]],
    table: list[dict[str, Any]],
) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()

    def add(f: dict[str, Any]) -> None:
        key = (f["type"], norm(f["drug"]), norm(f["with"]))
        if key not in seen:
            seen.add(key)
            findings.append(f)

    for i, cand in enumerate(candidates):
        others = list(active_meds) + [c for j, c in enumerate(candidates) if j != i]
        for other in others:
            for row in table:
                if (same(cand, row["drug_a"]) and same(other, row["drug_b"])) or (
                    same(cand, row["drug_b"]) and same(other, row["drug_a"])
                ):
                    add(
                        {
                            "type": "drug_interaction",
                            "severity": row["severity"],
                            "drug": cand,
                            "with": other,
                            "mechanism": row.get("mechanism"),
                            "recommendation": row.get("recommendation"),
                            "source": row.get("source_ref"),
                        }
                    )
        for al in allergies:
            substance = norm(al["substance"])
            klass = next((k for k in ALLERGY_CLASSES if k in substance), None)
            members = ALLERGY_CLASSES.get(klass, set()) if klass else set()
            if same(cand, al["substance"]) or any(same(cand, m) for m in members):
                add(
                    {
                        "type": "allergy_conflict",
                        "severity": SEVERITY_FROM_ALLERGY.get(al.get("severity") or "", "moderate"),
                        "drug": cand,
                        "with": al["substance"],
                        "mechanism": f"Documented allergy: {al.get('reaction') or 'reaction not recorded'}",
                        "recommendation": "Avoid; choose a non-cross-reactive alternative.",
                        "source": "patient allergy list",
                    }
                )
    order = {"high": 0, "moderate": 1, "low": 2}
    findings.sort(key=lambda f: order.get(f["severity"], 3))
    return {
        "checked": candidates,
        "against_active_medications": active_meds,
        "findings": findings,
        "high_severity": any(f["severity"] == "high" for f in findings),
        "note": POC_NOTE,
    }
