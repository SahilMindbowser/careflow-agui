import type { RunRecord } from "./CopilotProvider";

export const TRACE_FORMAT = "careflow-ag-ui-trace";
export type TraceFile = { format: typeof TRACE_FORMAT; version: 1; exportedAt: string; runs: Omit<RunRecord, "status" | "endedAt">[] };

export function toTrace(runs: RunRecord[]): TraceFile {
  return {
    format: TRACE_FORMAT, version: 1, exportedAt: new Date().toISOString(),
    runs: runs.map(({ runId, threadId, input, startedAt, events }) => ({ runId, threadId, input, startedAt, events })),
  };
}

export function parseTrace(text: string): TraceFile {
  const v = JSON.parse(text);
  if (v?.format !== TRACE_FORMAT || v.version !== 1 || !Array.isArray(v.runs)) throw new Error("Not a CareFlow AG-UI trace (format/version mismatch).");
  for (const r of v.runs) if (!Array.isArray(r.events) || typeof r.runId !== "string") throw new Error("Trace is malformed: a run is missing events or runId.");
  return v as TraceFile;
}

export function download(name: string, data: unknown) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
  const a = Object.assign(document.createElement("a"), { href: url, download: name });
  a.click();
  URL.revokeObjectURL(url);
}

// ---- event helpers
export type Family = "run" | "step" | "text" | "tool" | "state" | "custom" | "other";
export const FAMILIES: Family[] = ["run", "step", "text", "tool", "state", "custom", "other"];
export function family(type: string): Family {
  if (type.startsWith("RUN_")) return "run";
  if (type.startsWith("STEP_")) return "step";
  if (type.startsWith("TEXT_")) return "text";
  if (type.startsWith("TOOL_")) return "tool";
  if (type.startsWith("STATE_")) return "state";
  if (type === "CUSTOM") return "custom";
  return "other";
}
export const FAMILY_COLOR: Record<Family, string> = {
  run: "bg-slate-200 text-slate-800", step: "bg-violet-100 text-violet-800", text: "bg-emerald-100 text-emerald-800",
  tool: "bg-blue-100 text-blue-800", state: "bg-amber-100 text-amber-800", custom: "bg-pink-100 text-pink-800", other: "bg-slate-100 text-slate-600",
};

type Ev = Record<string, unknown>;
export function summary(e: Ev): string {
  switch (e.type) {
    case "STEP_STARTED": case "STEP_FINISHED": return String(e.stepName);
    case "TEXT_MESSAGE_CONTENT": return JSON.stringify(e.delta);
    case "TOOL_CALL_START": return String(e.toolCallName);
    case "TOOL_CALL_ARGS": return String(e.delta);
    case "TOOL_CALL_RESULT": return String(e.content).slice(0, 80);
    case "STATE_DELTA": return (e.delta as { op: string; path: string }[]).map((o) => `${o.op} ${o.path}`).join(", ");
    case "CUSTOM": return String(e.name);
    case "RUN_ERROR": return `${String(e.code)}: ${String(e.message)}`;
    default: return "";
  }
}

export type Span = { label: string; start: number; end: number; kind: "step" | "tool" };
export type Timing = { total: number | null; ttft: number | null; spans: Span[]; counts: Record<string, number> };

/** Client-observed timings (include network). TTFT = first streamed token or first tool-call argument. */
export function timing(run: Pick<RunRecord, "events" | "endedAt" | "startedAt">): Timing {
  const spans: Span[] = [];
  const openSteps = new Map<string, number>();
  const openTools = new Map<string, { name: string; start: number }>();
  const counts: Record<string, number> = {};
  let ttft: number | null = null;
  let last = 0;
  for (const { t, event: e } of run.events) {
    last = t;
    counts[family(String(e.type))] = (counts[family(String(e.type))] ?? 0) + 1;
    if (ttft === null && (e.type === "TEXT_MESSAGE_CONTENT" || e.type === "TOOL_CALL_ARGS")) ttft = t;
    if (e.type === "STEP_STARTED") openSteps.set(String(e.stepName), t);
    if (e.type === "STEP_FINISHED") {
      const s = openSteps.get(String(e.stepName));
      if (s !== undefined) { spans.push({ label: String(e.stepName), start: s, end: t, kind: "step" }); openSteps.delete(String(e.stepName)); }
    }
    if (e.type === "TOOL_CALL_START") openTools.set(String(e.toolCallId), { name: String(e.toolCallName), start: t });
    if (e.type === "TOOL_CALL_RESULT") {
      const o = openTools.get(String(e.toolCallId));
      if (o) { spans.push({ label: o.name, start: o.start, end: t, kind: "tool" }); openTools.delete(String(e.toolCallId)); }
    }
  }
  for (const [label, start] of openSteps) spans.push({ label, start, end: last, kind: "step" });
  return { total: run.endedAt ? run.endedAt - run.startedAt : last || null, ttft, spans, counts };
}
