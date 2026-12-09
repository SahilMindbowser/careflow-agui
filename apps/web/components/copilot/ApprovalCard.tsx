"use client";
import { useEffect, useRef, useState } from "react";
import { Badge, Button } from "@/components/ui";
import { fmtDateTime } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { SoapNote } from "@/lib/types";
import { useCopilot } from "./CopilotProvider";
import { SOAP_KEYS, type ProposalResult, type Warnings } from "./types";

const TITLES: Record<string, string> = {
  propose_clinical_order: "Proposed order", propose_appointment: "Proposed appointment", propose_soap_save: "Proposed: save SOAP note",
};
const SEV = { high: "red", moderate: "amber", low: "slate" } as const;

function SoapDiff({ encounterId }: { encounterId: string | null }) {
  const { soapDraft } = useCopilot();
  const saved = useApi<SoapNote>(encounterId ? `/api/encounters/${encounterId}/soap-note` : null);
  const cur = (k: (typeof SOAP_KEYS)[number]) => saved.data?.[k] ?? "";
  const changed = SOAP_KEYS.filter((k) => soapDraft[k].trim() !== cur(k).trim());
  if (!encounterId) return <p className="text-xs text-red-600">No open encounter to save to.</p>;
  if (changed.length === 0) return <p className="text-xs text-slate-500">The draft matches the saved note.</p>;
  const cut = (t: string) => (t.length > 140 ? t.slice(0, 140) + "…" : t || "(empty)");
  return (
    <ul className="space-y-2 text-xs">
      {changed.map((k) => (
        <li key={k}>
          <p className="font-medium capitalize text-slate-700">{k}</p>
          <p className="text-slate-500">Current: {cut(cur(k))}</p>
          <p className="text-slate-800">Proposed: {cut(soapDraft[k])}</p>
        </li>
      ))}
    </ul>
  );
}

export function ApprovalCard({ toolCallId, tool, args, result, warnings }: {
  toolCallId: string; tool: string; args: Record<string, unknown>; result: ProposalResult | { error: string } | null; warnings?: Warnings;
}) {
  const { thread, decide, screen } = useCopilot();
  const [note, setNote] = useState("");
  const [ack, setAck] = useState(false);
  const busy = !!thread.busy[toolCallId];
  const notice = thread.notices[toolCallId];
  const needsAck = !!warnings?.acknowledgmentRequired;
  const decided = result && "status" in result ? result : null;
  const prepError = result && "error" in result ? result.error : null;
  const sectionRef = useRef<HTMLElement>(null);
  const wasPending = useRef(!decided);
  useEffect(() => {
    // Move focus to the card once a decision lands so keyboard users aren't dropped on <body>.
    if (decided && wasPending.current && (document.activeElement === document.body || sectionRef.current?.contains(document.activeElement))) sectionRef.current?.focus();
    wasPending.current = !decided;
  }, [decided]);

  return (
    <section ref={sectionRef} tabIndex={-1} aria-label={TITLES[tool]} className={`rounded-md border p-3 text-sm ${warnings?.highSeverity ? "border-red-300 bg-red-50/40" : "border-blue-200 bg-blue-50/40"}`}>
      <header className="mb-2 flex items-center justify-between">
        <h3 className="font-semibold text-slate-900">{TITLES[tool] ?? tool}</h3>
        {decided ? <Badge tone={decided.status === "approved" ? "green" : decided.status === "rejected" ? "slate" : "red"}>{decided.status}</Badge>
          : prepError ? <Badge tone="amber">not prepared</Badge> : <Badge tone="blue">awaiting decision</Badge>}
      </header>

      {tool === "propose_clinical_order" && (
        <div className="space-y-1">
          <p className="font-medium">{String(args.title ?? "")}</p>
          <div className="flex gap-1">
            <Badge>{String(args.category ?? "")}</Badge>
            <Badge tone={args.priority === "stat" ? "red" : args.priority === "urgent" ? "amber" : "slate"}>{String(args.priority ?? "routine")}</Badge>
          </div>
          {!!args.details && <p className="text-slate-600">{String(args.details)}</p>}
          {!!args.rationale && <p className="text-xs text-slate-500">Why: {String(args.rationale)}</p>}
        </div>
      )}
      {tool === "propose_appointment" && (
        <div className="space-y-0.5">
          <p><span className="text-slate-500">Department:</span> <b>{String(args.department ?? "")}</b></p>
          <p><span className="text-slate-500">When:</span> <b>{args.scheduled_at ? fmtDateTime(String(args.scheduled_at)) : "–"}</b></p>
          {!!args.reason && <p className="text-slate-600">{String(args.reason)}</p>}
        </div>
      )}
      {tool === "propose_soap_save" && <SoapDiff encounterId={screen.encounterId} />}

      {warnings && warnings.findings.length > 0 && (
        <div role="alert" className="mt-2 space-y-1 rounded border border-red-200 bg-white p-2">
          <p className="text-xs font-semibold text-red-700">Safety check</p>
          {warnings.findings.map((f, i) => (
            <p key={i} className="text-xs">
              <Badge tone={SEV[f.severity]}>{f.severity}</Badge>{" "}
              <b>{f.drug}</b> {f.type === "allergy_conflict" ? "conflicts with allergy" : "+"} <b>{f.with}</b>
              {f.mechanism ? ` — ${f.mechanism}` : ""}{f.recommendation ? `. ${f.recommendation}` : ""}
            </p>
          ))}
        </div>
      )}
      {warnings && warnings.findings.length === 0 && <p className="mt-2 text-xs text-emerald-700">No interactions or allergy conflicts found.</p>}

      {decided?.status === "failed" && <p role="alert" className="mt-2 text-xs text-red-600">Failed: {decided.error}</p>}
      {decided && "note" in decided && decided.note && <p className="mt-2 text-xs italic text-slate-500">Note: {decided.note}</p>}
      {prepError && <p className="mt-2 text-xs text-amber-700">{prepError}</p>}

      {!decided && !prepError && (
        <div className="mt-3 space-y-2">
          {needsAck && (
            <label className="flex items-start gap-2 text-xs font-medium text-red-800">
              <input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} className="mt-0.5" />
              I have reviewed the high-severity findings and want to proceed.
            </label>
          )}
          <label className="sr-only" htmlFor={`note-${toolCallId}`}>Decision note</label>
          <input id={`note-${toolCallId}`} value={note} onChange={(e) => setNote(e.target.value)} placeholder="Optional note"
            className="w-full rounded-md border border-slate-300 px-2 py-1 text-xs" />
          {notice && <p role="alert" className="text-xs text-red-600">{notice}</p>}
          <div className="flex justify-end gap-2">
            <Button variant="secondary" disabled={busy} onClick={() => decide(toolCallId, tool, args, false, note)}>Reject</Button>
            <Button disabled={busy || (needsAck && !ack)} onClick={() => decide(toolCallId, tool, args, true, note)}>{busy ? "Saving…" : "Approve"}</Button>
          </div>
        </div>
      )}
    </section>
  );
}
