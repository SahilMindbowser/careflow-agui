"use client";
import { HttpAgent, type AgentSubscriber, type Message } from "@ag-ui/client";
import { usePathname } from "next/navigation";
import {
  createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode,
} from "react";
import { ApiError, get, notifyDataChanged } from "@/lib/api";
import type { SoapNote } from "@/lib/types";
import { useClinician } from "../ClinicianContext";
import { executeProposal, recordRejection } from "./proposals";
import {
  EMPTY_DRAFT, PROPOSAL_TOOLS, SOAP_KEYS, newThread, type Citation, type ProposalResult, type Screen,
  type SoapDraft, type ThreadState, type Warnings,
} from "./types";

const AGENT_URL = process.env.NEXT_PUBLIC_AGENT_URL ?? "http://localhost:8000/ag-ui";
const CORE = process.env.NEXT_PUBLIC_CORE_API_URL ?? "http://localhost:8001";

export type TraceEvent = { t: number; event: Record<string, unknown> }; // t = ms since the run started
export type RunRecord = {
  runId: string; threadId: string; input: Record<string, unknown>; startedAt: number; endedAt: number | null;
  status: "running" | "finished" | "error" | "aborted"; events: TraceEvent[];
};

type Ctx = {
  // ui
  open: boolean; setOpen: (v: boolean) => void; docked: boolean; setDocked: (v: boolean) => void;
  width: number; height: number; setSize: (w: number, h: number) => void;
  // conversation
  screen: Screen; threadId: string; thread: ThreadState; pendingCount: number;
  send: (text: string) => Promise<void>; retry: () => Promise<void>; stop: () => void;
  decide: (toolCallId: string, tool: string, args: Record<string, unknown>, approve: boolean, note: string) => Promise<void>;
  // screen context + shared SOAP draft
  publishScreen: (patch: Partial<Screen>) => () => void;
  soapDraft: SoapDraft; soapEncounterId: string | null;
  setSoapSection: (key: keyof SoapDraft, text: string) => void;
  resetSoapDraft: (encounterId: string | null, draft: SoapDraft) => void;
  // protocol events (consumed by the DEV Inspector in M6)
  getRuns: () => RunRecord[]; onEvent: (fn: () => void) => () => void;
  inspectorOpen: boolean; setInspectorOpen: (v: boolean) => void;
};

const CopilotContext = createContext<Ctx | null>(null);
export const useCopilot = () => {
  const c = useContext(CopilotContext);
  if (!c) throw new Error("useCopilot must be used inside CopilotProvider");
  return c;
};

const MAX_RUNS = 25;
const MAX_EVENTS_PER_RUN = 4000;
const clamp = (n: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, n));

/** Persisted thread JSON (AG-UI shape + our `citations` extra) -> client messages. */
function restore(raw: unknown[]): { messages: Message[]; citations: Record<string, Citation[]> } {
  const messages: Message[] = [];
  const citations: Record<string, Citation[]> = {};
  for (const m of raw as Record<string, unknown>[]) {
    const id = String(m.id ?? crypto.randomUUID());
    if (m.role === "user" || m.role === "system") {
      messages.push({ id, role: m.role, content: String(m.content ?? "") } as Message);
    } else if (m.role === "assistant") {
      const toolCalls = (m.toolCalls as unknown[] | undefined) ?? [];
      messages.push({ id, role: "assistant", content: (m.content as string) ?? undefined, ...(toolCalls.length ? { toolCalls } : {}) } as Message);
      if (Array.isArray(m.citations)) citations[id] = m.citations as Citation[];
    } else if (m.role === "tool") {
      messages.push({ id, role: "tool", toolCallId: String(m.toolCallId), content: String(m.content ?? "") } as Message);
    }
  }
  return { messages, citations };
}

export function CopilotProvider({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const { current: clinician } = useClinician();

  // ---- ui prefs
  const [open, setOpenState] = useState(false);
  const [docked, setDockedState] = useState(false);
  const [size, setSizeState] = useState({ w: 420, h: 620 });
  useEffect(() => {
    try {
      const p = JSON.parse(localStorage.getItem("careflow.copilot") ?? "{}");
      if (typeof p.open === "boolean") setOpenState(p.open);
      if (typeof p.docked === "boolean") setDockedState(p.docked);
      if (p.w && p.h) setSizeState({ w: p.w, h: p.h });
    } catch { /* ignore corrupt prefs */ }
  }, []);
  const savePrefs = (next: Record<string, unknown>) => {
    try {
      localStorage.setItem("careflow.copilot", JSON.stringify({ open, docked, ...size, ...next }));
    } catch { /* ignore */ }
  };
  const setOpen = (v: boolean) => { setOpenState(v); savePrefs({ open: v }); };
  const setDocked = (v: boolean) => { setDockedState(v); savePrefs({ docked: v }); };
  const setSize = (w: number, h: number) => {
    const next = { w: clamp(w, 340, 760), h: clamp(h, 360, 900) };
    setSizeState(next);
    savePrefs({ w: next.w, h: next.h });
  };
  useEffect(() => {
    document.documentElement.style.setProperty("--copilot-offset", docked && open ? `${size.w}px` : "0px");
  }, [docked, open, size.w]);

  // ---- screen context (each page publishes what it knows; route is automatic)
  const [published, setPublished] = useState<Partial<Screen>>({});
  const publishScreen = useCallback((patch: Partial<Screen>) => {
    setPublished((p) => ({ ...p, ...patch }));
    return () => setPublished((p) => Object.fromEntries(Object.entries(p).filter(([k]) => !(k in patch))));
  }, []);
  const screen: Screen = useMemo(() => ({
    route: pathname, patientId: published.patientId ?? null, patientName: published.patientName ?? null,
    encounterId: published.encounterId ?? null, tab: published.tab ?? null,
  }), [pathname, published]);
  const screenRef = useRef(screen);
  screenRef.current = screen;
  const clinicianRef = useRef(clinician);
  clinicianRef.current = clinician;

  // ---- shared SOAP draft (editor <-> agent STATE_DELTA)
  const [soap, setSoap] = useState<{ encounterId: string | null; draft: SoapDraft }>({ encounterId: null, draft: EMPTY_DRAFT });
  const soapRef = useRef(soap);
  soapRef.current = soap;
  const setSoapSection = (key: keyof SoapDraft, text: string) =>
    setSoap((s) => ({ ...s, draft: { ...s.draft, [key]: text } }));
  const resetSoapDraft = useCallback((encounterId: string | null, draft: SoapDraft) => setSoap({ encounterId, draft }), []);

  // ---- protocol event capture (ring buffer; DEV Inspector reads it)
  const runs = useRef<RunRecord[]>([]);
  const listeners = useRef(new Set<() => void>());
  const getRuns = useCallback(() => runs.current, []);
  const onEvent = useCallback((fn: () => void) => { listeners.current.add(fn); return () => { listeners.current.delete(fn); }; }, []);
  const stopped = useRef(new Set<string>()); // threads whose current run the user stopped
  const [inspectorOpen, setInspectorOpen] = useState(false);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.shiftKey && e.key.toLowerCase() === "e") { e.preventDefault(); setInspectorOpen((v) => !v); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const capture = useCallback((tid: string, input: unknown, event: Record<string, unknown>) => {
    const inp = (input ?? {}) as Record<string, unknown>;
    const runId = String(inp.runId ?? "unknown");
    let rec = runs.current.find((r) => r.runId === runId);
    if (!rec) {
      rec = { runId, threadId: tid, input: JSON.parse(JSON.stringify(inp)), startedAt: Date.now(), endedAt: null, status: "running", events: [] };
      runs.current.push(rec);
      if (runs.current.length > MAX_RUNS) runs.current.shift();
    }
    if (rec.events.length < MAX_EVENTS_PER_RUN) rec.events.push({ t: Date.now() - rec.startedAt, event });
    if (event.type === "RUN_FINISHED" || event.type === "RUN_ERROR") {
      rec.status = event.type === "RUN_ERROR" ? "error" : "finished";
      rec.endedAt = Date.now();
    }
    listeners.current.forEach((fn) => fn());
  }, []);

  // ---- threads: one per patient (or "general" off-chart), kept in memory and persisted server-side
  const threadId = screen.patientId ? `patient-${screen.patientId}` : "general";
  const [threads, setThreads] = useState<Record<string, ThreadState>>({});
  const agents = useRef(new Map<string, HttpAgent>());
  const patch = useCallback((tid: string, p: Partial<ThreadState> | ((t: ThreadState) => Partial<ThreadState>)) => {
    setThreads((all) => {
      const cur = all[tid] ?? newThread();
      return { ...all, [tid]: { ...cur, ...(typeof p === "function" ? p(cur) : p) } };
    });
  }, []);

  const getAgent = useCallback((tid: string): HttpAgent => {
    const existing = agents.current.get(tid);
    if (existing) return existing;
    const agent = new HttpAgent({ url: AGENT_URL, threadId: tid });
    const sub: AgentSubscriber = {
      onMessagesChanged: ({ messages }) => patch(tid, { messages: [...messages] }),
      onStateChanged: ({ state }) => {
        const d = (state as { soapDraft?: Partial<SoapDraft> } | undefined)?.soapDraft;
        if (d && screenRef.current.patientId && tid === `patient-${screenRef.current.patientId}`) {
          setSoap((s) => ({ ...s, draft: { ...EMPTY_DRAFT, ...s.draft, ...Object.fromEntries(SOAP_KEYS.filter((k) => typeof d[k] === "string").map((k) => [k, d[k]])) } }));
        }
      },
      onEvent: ({ event, input }) => capture(tid, input, JSON.parse(JSON.stringify(event)) as Record<string, unknown>),
      onStepStartedEvent: ({ event }) => patch(tid, { step: event.stepName }),
      onStepFinishedEvent: () => patch(tid, { step: null }),
      onRunErrorEvent: ({ event }) => patch(tid, { error: { code: event.code ?? "RUN_ERROR", message: event.message } }),
      onCustomEvent: ({ event }) => {
        const v = event.value as Record<string, unknown>;
        if (event.name === "careflow.citations") {
          patch(tid, (t) => ({ citations: { ...t.citations, [String(v.toolCallId)]: v.citations as Citation[] } }));
        } else if (event.name === "careflow.proposalWarnings") {
          const { toolCallId, ...w } = v;
          patch(tid, (t) => ({ warnings: { ...t.warnings, [String(toolCallId)]: w as unknown as Warnings } }));
        } else if (event.name === "careflow.dataChanged") {
          notifyDataChanged();
        }
      },
    };
    agent.subscribe(sub);
    agents.current.set(tid, agent);
    return agent;
  }, [patch, capture]);

  // Resume the persisted thread the first time a patient's thread becomes active.
  useEffect(() => {
    const tid = threadId;
    if (threads[tid]?.loaded) return;
    const agent = getAgent(tid);
    let cancelled = false;
    patch(tid, { loaded: false });
    fetch(`${CORE}/api/agent-threads/${tid}`)
      .then((r) => (r.ok ? r.json() : null))
      .then((t: { messages_json: unknown[] } | null) => {
        if (cancelled) return;
        if (t && agent.messages.length === 0) {
          const { messages, citations } = restore(t.messages_json);
          agent.setMessages(messages);
          patch(tid, { messages, citations, loaded: true });
        } else patch(tid, { loaded: true });
      })
      .catch(() => !cancelled && patch(tid, { loaded: true }));
    return () => { cancelled = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [threadId]);

  const thread = threads[threadId] ?? newThread();

  // ---- running
  const run = useCallback(async (tid: string) => {
    const agent = getAgent(tid);
    const s = screenRef.current;
    agent.setState({
      screen: { route: s.route, patientId: s.patientId, encounterId: s.encounterId, tab: s.tab },
      soapDraft: soapRef.current.draft,
    });
    patch(tid, { running: true, error: null, step: null });
    try {
      await agent.runAgent({ forwardedProps: { clinicianId: clinicianRef.current?.id, patientId: s.patientId } });
    } catch (e) {
      // A user-initiated Stop aborts the request; that is not an error to show.
      if (!stopped.current.has(tid)) {
        patch(tid, (t) => (t.error ? {} : { error: { code: "LLM_UNAVAILABLE", message: (e as Error).message || "The assistant could not be reached." } }));
      }
    } finally {
      stopped.current.delete(tid);
      patch(tid, { running: false, step: null });
    }
  }, [getAgent, patch]);

  /** Make sure the draft starts from the saved note of the open encounter, so the agent never
   *  works from (and a later save never overwrites with) an empty draft. */
  const primeSoapDraft = useCallback(async () => {
    const eid = screenRef.current.encounterId;
    if (!eid || soapRef.current.encounterId === eid) return;
    let draft = EMPTY_DRAFT;
    try {
      const n = await get<SoapNote>(`/api/encounters/${eid}/soap-note`);
      draft = { subjective: n.subjective, objective: n.objective, assessment: n.assessment, plan: n.plan };
    } catch (e) {
      if (!(e instanceof ApiError && e.status === 404)) return;
    }
    soapRef.current = { encounterId: eid, draft };
    setSoap({ encounterId: eid, draft });
  }, []);

  const send = useCallback(async (text: string) => {
    const tid = threadId;
    const agent = getAgent(tid);
    if (agent.isRunning || !text.trim()) return;
    await primeSoapDraft();
    agent.addMessage({ id: crypto.randomUUID(), role: "user", content: text.trim() });
    await run(tid);
  }, [threadId, getAgent, primeSoapDraft, run]);

  const retry = useCallback(async () => { if (!getAgent(threadId).isRunning) await run(threadId); }, [threadId, getAgent, run]);
  const stop = useCallback(() => {
    stopped.current.add(threadId);
    const live = [...runs.current].reverse().find((r) => r.threadId === threadId && r.status === "running");
    if (live) { live.status = "aborted"; live.endedAt = Date.now(); listeners.current.forEach((fn) => fn()); }
    getAgent(threadId).abortRun();
  }, [threadId, getAgent]);

  // ---- proposals: approve/reject -> write (or audit) -> tool message -> continue the run
  const decide = useCallback(async (toolCallId: string, tool: string, args: Record<string, unknown>, approve: boolean, note: string) => {
    const tid = threadId;
    const agent = getAgent(tid);
    const s = screenRef.current;
    if (tid !== (s.patientId ? `patient-${s.patientId}` : "general") || (tid === "general")) {
      patch(tid, (t) => ({ notices: { ...t.notices, [toolCallId]: "Open this patient's chart to act on this proposal." } }));
      return;
    }
    patch(tid, (t) => ({ busy: { ...t.busy, [toolCallId]: true }, notices: { ...t.notices, [toolCallId]: "" } }));
    let result: ProposalResult;
    if (approve) {
      await primeSoapDraft();
      result = await executeProposal(tool, args, {
        patientId: s.patientId!, encounterId: s.encounterId, draft: soapRef.current.draft,
        clinicianName: clinicianRef.current?.name ?? null,
      }, note);
    } else {
      result = await recordRejection(tool, args, note);
    }
    agent.addMessage({ id: crypto.randomUUID(), role: "tool", toolCallId, content: JSON.stringify(result) });
    patch(tid, (t) => ({ busy: { ...t.busy, [toolCallId]: false } }));
    if (result.status === "approved") notifyDataChanged();

    // Continue the run once every proposal of the last assistant turn has an answer.
    const answered = new Set(agent.messages.filter((m) => m.role === "tool").map((m) => (m as { toolCallId: string }).toolCallId));
    const lastAssistant = [...agent.messages].reverse().find((m) => m.role === "assistant") as { toolCalls?: { id: string; function: { name: string } }[] } | undefined;
    const stillOpen = (lastAssistant?.toolCalls ?? []).filter((c) => PROPOSAL_TOOLS.includes(c.function.name) && !answered.has(c.id));
    if (stillOpen.length === 0 && !agent.isRunning) await run(tid);
  }, [threadId, getAgent, patch, primeSoapDraft, run]);

  const pendingCount = useMemo(() => {
    const answered = new Set(thread.messages.filter((m) => m.role === "tool").map((m) => (m as { toolCallId: string }).toolCallId));
    return thread.messages.flatMap((m) => (m.role === "assistant" ? ((m as { toolCalls?: { id: string; function: { name: string } }[] }).toolCalls ?? []) : []))
      .filter((c) => PROPOSAL_TOOLS.includes(c.function.name) && !answered.has(c.id)).length;
  }, [thread.messages]);

  const value: Ctx = {
    open, setOpen, docked, setDocked, width: size.w, height: size.h, setSize,
    screen, threadId, thread, pendingCount, send, retry, stop, decide,
    publishScreen, soapDraft: soap.draft, soapEncounterId: soap.encounterId, setSoapSection, resetSoapDraft,
    getRuns, onEvent, inspectorOpen, setInspectorOpen,
  };
  return <CopilotContext.Provider value={value}>{children}</CopilotContext.Provider>;
}

/** Pages call this to tell the copilot what is on screen. Cleans up on unmount. */
export function usePublishScreen(patch: Partial<Screen>) {
  const { publishScreen } = useCopilot();
  const key = JSON.stringify(patch);
  useEffect(() => publishScreen(JSON.parse(key) as Partial<Screen>), [key, publishScreen]);
}
