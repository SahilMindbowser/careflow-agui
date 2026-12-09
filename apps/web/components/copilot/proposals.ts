import { ApiError, get, post, put } from "@/lib/api";
import type { SoapNote } from "@/lib/types";
import type { ProposalResult, SoapDraft } from "./types";

export type ProposalContext = {
  patientId: string; encounterId: string | null; draft: SoapDraft; clinicianName: string | null;
};

const fail = (e: unknown): ProposalResult => ({ status: "failed", error: (e as Error).message });

/** Performs the write ONLY after the clinician approved. Runs in the browser through the Core API. */
export async function executeProposal(
  tool: string, args: Record<string, unknown>, ctx: ProposalContext, note: string,
): Promise<ProposalResult> {
  try {
    if (tool === "propose_clinical_order") {
      const order = await post<{ id: string }>("/api/orders", {
        patient_id: ctx.patientId, ...(ctx.encounterId ? { encounter_id: ctx.encounterId } : {}),
        category: args.category, title: args.title, priority: args.priority ?? "routine",
        details: args.details || undefined, rationale: args.rationale || undefined,
        status: "pending", proposed_by: "copilot",
      });
      await post(`/api/orders/${order.id}/decision`, { decision: "approved", note: note || null });
      return { status: "approved", entity: "order", id: order.id, note: note || undefined };
    }
    if (tool === "propose_appointment") {
      const when = new Date(String(args.scheduled_at));
      if (Number.isNaN(when.getTime())) throw new Error("The proposed date/time is not valid.");
      if (when < new Date()) throw new Error("The proposed date/time is in the past.");
      const appt = await post<{ id: string }>("/api/appointments", {
        patient_id: ctx.patientId, department: args.department, scheduled_at: when.toISOString(),
        reason: args.reason || undefined,
      });
      await post("/api/audit-events", {
        action: "approval.appointment.approved", entity_type: "appointment", entity_id: appt.id,
        details: { note: note || null, args },
      });
      return { status: "approved", entity: "appointment", id: appt.id, note: note || undefined };
    }
    if (tool === "propose_soap_save") {
      if (!ctx.encounterId) throw new Error("There is no open encounter to save the note to.");
      let version: number | undefined;
      try {
        version = (await get<SoapNote>(`/api/encounters/${ctx.encounterId}/soap-note`)).version;
      } catch (e) {
        if (!(e instanceof ApiError && e.status === 404)) throw e;
      }
      const saved = await put<SoapNote>(`/api/encounters/${ctx.encounterId}/soap-note`, {
        ...ctx.draft, expected_version: version,
      });
      await post("/api/audit-events", {
        action: "approval.soap_note.approved", entity_type: "soap_note", entity_id: saved.id,
        details: { note: note || null, version: saved.version },
      });
      return { status: "approved", entity: "soap_note", id: saved.id, note: note || undefined };
    }
    return { status: "failed", error: `Unknown proposal type ${tool}` };
  } catch (e) {
    return fail(e);
  }
}

/** A rejection creates nothing; it is recorded in the audit log only. */
export async function recordRejection(
  tool: string, args: Record<string, unknown>, note: string,
): Promise<ProposalResult> {
  const entity = tool.replace("propose_", "");
  try {
    await post("/api/audit-events", {
      action: `approval.${entity}.rejected`, entity_type: entity, details: { note: note || null, args },
    });
  } catch (e) {
    return fail(e);
  }
  return { status: "rejected", note: note || undefined };
}
