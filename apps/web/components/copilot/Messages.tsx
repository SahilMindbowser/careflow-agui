"use client";
import type { Message } from "@ag-ui/client";
import { useState } from "react";
import { ApprovalCard } from "./ApprovalCard";
import { useCopilot } from "./CopilotProvider";
import { Markdown } from "./Markdown";
import { PROPOSAL_TOOLS, type Citation, type ProposalResult } from "./types";

type ToolCall = { id: string; function: { name: string; arguments: string } };
const LABELS: Record<string, string> = {
  search_clinical_knowledge: "Searching clinical knowledge", search_patient_notes: "Searching patient notes",
  get_patient_summary: "Fetching patient chart", get_vitals_and_labs: "Reviewing vitals & labs",
  get_medications_and_allergies: "Reviewing medications & allergies", check_drug_interactions: "Checking drug interactions",
  draft_soap_section: "Drafting SOAP note",
};

function safeJson(s: string): Record<string, unknown> {
  try { const v = JSON.parse(s); return v && typeof v === "object" ? v : {}; } catch { return {}; }
}

function summarize(name: string, content: string): string {
  const v = safeJson(content);
  if ("error" in v) return `Error: ${String(v.error)}`;
  if (name === "check_drug_interactions") {
    const n = (v.findings as unknown[] | undefined)?.length ?? 0;
    return n ? `${n} finding${n > 1 ? "s" : ""}${v.high_severity ? " (high severity)" : ""}` : "No interactions found";
  }
  if (name === "search_clinical_knowledge" || name === "search_patient_notes") {
    return Array.isArray(v.results) ? `${v.results.length} passage${v.results.length === 1 ? "" : "s"}` : "No matches";
  }
  if (name === "draft_soap_section") return `Drafted ${String(v.section)} (not saved)`;
  if (name === "get_vitals_and_labs") return `${(v.vitals as unknown[] | undefined)?.length ?? 0} vitals, ${(v.labs as unknown[] | undefined)?.length ?? 0} labs`;
  if (name === "get_medications_and_allergies") return `${(v.active_medications as unknown[] | undefined)?.length ?? 0} medications, ${(v.allergies as unknown[] | undefined)?.length ?? 0} allergies`;
  return "Done";
}

function ToolCard({ call, result, running }: { call: ToolCall; result: string | null; running: boolean }) {
  const [open, setOpen] = useState(false);
  const failed = result !== null && "error" in safeJson(result);
  return (
    <div className="rounded-md border border-slate-200 bg-slate-50 text-xs">
      <button onClick={() => setOpen(!open)} aria-expanded={open} className="flex w-full items-center gap-2 px-2 py-1.5 text-left">
        <span aria-hidden className={`inline-block h-2 w-2 rounded-full ${result === null ? (running ? "animate-pulse bg-blue-500" : "bg-slate-300") : failed ? "bg-red-500" : "bg-emerald-500"}`} />
        <span className="font-medium text-slate-700">{LABELS[call.function.name] ?? call.function.name}</span>
        <span className="ml-auto text-slate-500">{result === null ? (running ? "running…" : "no result") : summarize(call.function.name, result)}</span>
      </button>
      {open && (
        <div className="space-y-1 border-t border-slate-200 p-2 font-mono text-[11px] text-slate-600">
          <p className="break-all"><b>args</b> {call.function.arguments || "…"}</p>
          {result !== null && <p className="max-h-40 overflow-auto break-all whitespace-pre-wrap"><b>result</b> {result}</p>}
        </div>
      )}
    </div>
  );
}

function Chips({ items }: { items: Citation[] }) {
  const [open, setOpen] = useState<string | null>(null);
  if (!items.length) return null;
  const sel = items.find((c) => c.chunk_id === open);
  return (
    <div className="space-y-1">
      <div className="flex flex-wrap gap-1" aria-label="Sources">
        {items.map((c, i) => (
          <button key={c.chunk_id} onClick={() => setOpen(open === c.chunk_id ? null : c.chunk_id)} aria-pressed={open === c.chunk_id}
            className={`rounded-full border px-2 py-0.5 text-xs ${open === c.chunk_id ? "border-blue-500 bg-blue-100 text-blue-800" : "border-blue-200 bg-blue-50 text-blue-700 hover:bg-blue-100"}`}>
            [{i + 1}] {c.title}{c.version ? ` v${c.version}` : ""}
          </button>
        ))}
      </div>
      {sel && (
        <blockquote className="rounded border-l-2 border-blue-300 bg-white p-2 text-xs text-slate-600">
          {sel.heading && <p className="font-medium">§ {sel.heading}</p>}
          {sel.excerpt}
          {sel.score !== undefined && <p className="mt-1 text-[10px] text-slate-400">score {sel.score.toFixed(4)}</p>}
        </blockquote>
      )}
    </div>
  );
}

export function Messages() {
  const { thread } = useCopilot();
  const toolResults = new Map<string, string>();
  for (const m of thread.messages) if (m.role === "tool") toolResults.set((m as Message & { toolCallId: string }).toolCallId, String((m as { content: unknown }).content ?? ""));
  const lastAssistant = [...thread.messages].reverse().find((m) => m.role === "assistant");

  return (
    <ol className="space-y-3" aria-label="Conversation">
      {thread.messages.map((m) => {
        if (m.role === "user") {
          return <li key={m.id} className="flex justify-end"><p className="max-w-[85%] whitespace-pre-wrap rounded-lg bg-blue-600 px-3 py-2 text-sm text-white">{String(m.content)}</p></li>;
        }
        if (m.role !== "assistant") return null;
        const calls = ((m as { toolCalls?: ToolCall[] }).toolCalls ?? []);
        const cites = [...(thread.citations[m.id] ?? []), ...calls.flatMap((c) => thread.citations[c.id] ?? [])];
        return (
          <li key={m.id} className="space-y-2">
            {m.content ? <div className="rounded-lg bg-white px-3 py-2 shadow-sm ring-1 ring-slate-200"><Markdown text={String(m.content)} /></div> : null}
            {calls.map((c) => {
              const raw = toolResults.get(c.id) ?? null;
              if (PROPOSAL_TOOLS.includes(c.function.name)) {
                const parsed = raw ? safeJson(raw) : null;
                return <ApprovalCard key={c.id} toolCallId={c.id} tool={c.function.name} args={safeJson(c.function.arguments)} warnings={thread.warnings[c.id]}
                  result={parsed ? (("status" in parsed ? parsed : { error: String(parsed.error ?? "Could not prepare this proposal.") }) as ProposalResult | { error: string }) : null} />;
              }
              return <ToolCard key={c.id} call={c} result={raw} running={thread.running} />;
            })}
            <Chips items={cites} />
            {m === lastAssistant && thread.running && !m.content && calls.length === 0 && <p className="text-xs text-slate-400">…</p>}
          </li>
        );
      })}
    </ol>
  );
}

