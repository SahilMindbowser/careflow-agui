import type { Message } from "@ag-ui/client";

export type Citation = {
  kind: "knowledge" | "patient_note";
  chunk_id: string; title: string; score?: number; excerpt: string;
  semantic_rank?: number | null; keyword_rank?: number | null;
  category?: string; version?: number; heading?: string | null; document_id?: string;
};
export type Finding = {
  type: "drug_interaction" | "allergy_conflict"; severity: "high" | "moderate" | "low";
  drug: string; with: string; mechanism: string | null; recommendation: string | null; source: string | null;
};
export type Warnings = { findings: Finding[]; highSeverity: boolean; acknowledgmentRequired: boolean };
export type RunError = { code: string; message: string };

export type ThreadState = {
  messages: Message[];
  citations: Record<string, Citation[]>; // keyed by tool call id (live) or message id (restored)
  warnings: Record<string, Warnings>; // keyed by proposal tool call id
  notices: Record<string, string>; // per-card inline problems (e.g. wrong patient open)
  busy: Record<string, boolean>; // proposal cards currently executing
  error: RunError | null;
  step: string | null;
  running: boolean;
  loaded: boolean;
};

export type Screen = {
  route: string;
  patientId: string | null;
  patientName: string | null;
  encounterId: string | null;
  tab: string | null;
};

export const SOAP_KEYS = ["subjective", "objective", "assessment", "plan"] as const;
export type SoapDraft = Record<(typeof SOAP_KEYS)[number], string>;
export const EMPTY_DRAFT: SoapDraft = { subjective: "", objective: "", assessment: "", plan: "" };

export const PROPOSAL_TOOLS = ["propose_clinical_order", "propose_appointment", "propose_soap_save"];

export type ProposalResult =
  | { status: "approved"; entity: string; id?: string; note?: string }
  | { status: "rejected"; note?: string }
  | { status: "failed"; error: string };

export const newThread = (): ThreadState => ({
  messages: [], citations: {}, warnings: {}, notices: {}, busy: {}, error: null, step: null,
  running: false, loaded: false,
});
