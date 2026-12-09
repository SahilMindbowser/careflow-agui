export type Clinician = { id: string; name: string; role: "attending" | "nurse" | "coordinator"; department: string };
export type Patient = {
  id: string; mrn: string; first_name: string; last_name: string; dob: string; sex: string;
  blood_type: string | null; primary_physician_id: string | null; created_at: string;
};
export type Encounter = {
  id: string; patient_id: string; encounter_type: string; status: "open" | "closed";
  chief_complaint: string | null; room: string | null; triage_level: number | null;
  started_at: string; closed_at: string | null;
};
export type Vital = {
  id: string; patient_id: string; encounter_id: string | null; code: string; value: string;
  unit: string | null; status: string | null; reference_range: string | null; recorded_at: string;
};
export type Lab = {
  id: string; patient_id: string; encounter_id: string | null; test_name: string; value: string;
  unit: string | null; reference_range: string | null; flag: string | null; collected_at: string;
};
export type Medication = {
  id: string; patient_id: string; name: string; dose: string | null; frequency: string | null;
  route: string | null; indication: string | null; status: "active" | "held" | "stopped"; started_at: string;
};
export type Allergy = {
  id: string; patient_id: string; substance: string; reaction: string | null;
  severity: "mild" | "moderate" | "severe" | null; recorded_at: string;
};
export type SoapNote = {
  id: string; encounter_id: string; subjective: string; objective: string; assessment: string;
  plan: string; version: number; updated_at: string;
};
export type Order = {
  id: string; patient_id: string; encounter_id: string | null;
  category: "lab" | "medication" | "imaging" | "consult"; title: string; details: string | null;
  priority: "stat" | "urgent" | "routine"; rationale: string | null;
  status: "pending" | "approved" | "rejected" | "placed"; proposed_by: string | null;
  decision_note: string | null; created_at: string;
};
export type Appointment = {
  id: string; patient_id: string; clinician_id: string | null; department: string;
  scheduled_at: string; reason: string | null; status: string;
};

export type KnowledgeCategory = "guideline" | "drug_monograph" | "hospital_sop" | "formulary";
export type KnowledgeDoc = {
  id: string; title: string; category: KnowledgeCategory; version: number; source_ref: string | null;
  created_at: string; chunk_count: number; is_latest: boolean;
};
export type KnowledgeHit = {
  chunk_id: string; document_id: string; document_title: string; category: KnowledgeCategory;
  version: number; chunk_index: number; score: number; semantic_rank: number | null;
  keyword_rank: number | null; heading: string | null; excerpt: string; content: string;
};
