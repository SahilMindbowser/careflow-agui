"use client";
import { useCallback, useEffect, useState } from "react";
import { useCopilot } from "@/components/copilot/CopilotProvider";
import { EMPTY_DRAFT, SOAP_KEYS, type SoapDraft } from "@/components/copilot/types";
import { Badge, Button, Card, ErrorBox, Loading } from "@/components/ui";
import { ApiError, DATA_CHANGED, get, put } from "@/lib/api";
import { fmtDateTime } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { Encounter, SoapNote } from "@/lib/types";

const LABELS: Record<keyof SoapDraft, string> = {
  subjective: "Subjective", objective: "Objective", assessment: "Assessment", plan: "Plan",
};
const toDraft = (n: SoapNote | null): SoapDraft =>
  n ? { subjective: n.subjective, objective: n.objective, assessment: n.assessment, plan: n.plan } : EMPTY_DRAFT;

/** The note of the OPEN encounter is bound to the copilot's shared draft: the agent's STATE_DELTA
 *  patches type into these fields live, and manual edits flow back into the agent's state. */
export function Soap({ patientId, active }: { patientId: string; active: Encounter | null }) {
  const encounters = useApi<Encounter[]>(`/api/encounters?patient_id=${patientId}`);
  const [pick, setPick] = useState<string | null>(null);
  const encounterId = pick ?? active?.id ?? encounters.data?.[0]?.id ?? null;
  const shared = encounterId !== null && encounterId === active?.id; // bound to the agent only for the open encounter

  const copilot = useCopilot();
  const [local, setLocal] = useState<SoapDraft>(EMPTY_DRAFT);
  const [saved, setSaved] = useState<SoapNote | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const draft = shared ? copilot.soapDraft : local;
  const setSection = (k: keyof SoapDraft, v: string) => (shared ? copilot.setSoapSection(k, v) : setLocal((d) => ({ ...d, [k]: v })));
  const dirty = SOAP_KEYS.some((k) => draft[k] !== (saved?.[k] ?? ""));

  const load = useCallback(async (initDraft: boolean) => {
    if (!encounterId) return;
    let note: SoapNote | null = null;
    try {
      note = await get<SoapNote>(`/api/encounters/${encounterId}/soap-note`);
    } catch (e) {
      if (!(e instanceof ApiError && e.status === 404)) { setError((e as Error).message); return; }
    }
    setSaved(note);
    if (initDraft) {
      if (shared) { if (copilot.soapEncounterId !== encounterId) copilot.resetSoapDraft(encounterId, toDraft(note)); }
      else setLocal(toDraft(note));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [encounterId, shared, copilot.soapEncounterId, copilot.resetSoapDraft]);

  useEffect(() => {
    if (!encounterId) return;
    setLoading(true); setError(null);
    load(true).finally(() => setLoading(false));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [encounterId, shared]);

  // Refresh the saved baseline after any write (e.g. a copilot-approved save), without touching the draft.
  useEffect(() => {
    const onChange = () => { void load(false); };
    window.addEventListener(DATA_CHANGED, onChange);
    return () => window.removeEventListener(DATA_CHANGED, onChange);
  }, [load]);

  async function save() {
    if (!encounterId) return;
    setBusy(true); setError(null);
    try {
      setSaved(await put<SoapNote>(`/api/encounters/${encounterId}/soap-note`, { ...draft, expected_version: saved?.version }));
    } catch (e) {
      setError((e as ApiError).status === 409 ? "This note was changed elsewhere. Reload the page to see the latest version." : (e as Error).message);
    } finally { setBusy(false); }
  }

  const switchEncounter = (id: string) => {
    if (dirty && !confirm("Discard unsaved changes to this note?")) return;
    setPick(id);
  };

  if (encounters.loading) return <Loading />;
  if (!encounterId) return <Card><p className="py-6 text-center text-sm text-slate-500">Admit the patient first. SOAP notes belong to an encounter.</p></Card>;

  return (
    <Card
      title="SOAP note"
      action={
        <div className="flex items-center gap-2">
          {encounters.data && encounters.data.length > 1 && (
            <select aria-label="Encounter" value={encounterId} onChange={(e) => switchEncounter(e.target.value)} className="rounded-md border border-slate-300 px-2 py-1 text-sm">
              {encounters.data.map((e) => <option key={e.id} value={e.id}>{fmtDateTime(e.started_at)} · {e.chief_complaint?.slice(0, 30) ?? e.encounter_type}</option>)}
            </select>
          )}
          {shared && <Badge tone="blue">Copilot-connected</Badge>}
          {saved ? <Badge tone="slate">v{saved.version} · {fmtDateTime(saved.updated_at)}</Badge> : <Badge tone="amber">Not saved yet</Badge>}
          <Button onClick={save} disabled={!dirty || busy}>{busy ? "Saving…" : "Save note"}</Button>
        </div>
      }
    >
      {loading ? <Loading /> : (
        <div className="space-y-4" data-soap-editor>
          {error && <ErrorBox message={error} />}
          {SOAP_KEYS.map((key) => (
            <div key={key}>
              <label htmlFor={`soap-${key}`} className="text-sm font-medium text-slate-700">{LABELS[key]}</label>
              <textarea id={`soap-${key}`} rows={4} value={draft[key]} onChange={(e) => setSection(key, e.target.value)}
                className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500" />
            </div>
          ))}
          {dirty && <p className="text-xs text-amber-700">Unsaved draft. Nothing is saved until you click Save or approve a copilot proposal.</p>}
        </div>
      )}
    </Card>
  );
}
