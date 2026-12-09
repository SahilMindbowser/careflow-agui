"use client";
import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui";
import { useCopilot } from "./CopilotProvider";
import { Inspector } from "./Inspector";
import { Messages } from "./Messages";

const ERROR_HINTS: Record<string, string> = {
  LLM_NOT_CONFIGURED: "The agent has no OpenRouter key. The rest of CareFlow still works.",
  LLM_UNAVAILABLE: "The model service could not be reached or is rate limited.",
  LLM_TIMEOUT: "The model took too long to respond.",
  MODEL_NO_TOOL_SUPPORT: "The configured model cannot call tools. Change OPENROUTER_MODEL.",
  TOOL_FAILED: "A tool failed, so the run was stopped safely.",
  INVALID_INPUT: "The request was not understood by the agent.",
};
const SUGGESTIONS = [
  "Review this patient's chart and tell me what our hospital NSTEMI protocol recommends.",
  "Draft the Objective, Assessment and Plan sections of the SOAP note based on labs and vitals.",
  "Check if Aspirin or Amoxicillin is safe for this patient, then propose STAT lab orders and a cardiology follow-up appointment.",
];

const Icon = ({ d }: { d: string }) => (
  <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden><path d={d} /></svg>
);

export function FloatingCopilot() {
  const c = useCopilot();
  const { thread, screen } = c;
  const [text, setText] = useState("");
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const drag = useRef<{ x: number; y: number; w: number; h: number } | null>(null);

  const launcher = useRef<HTMLButtonElement>(null);
  const wasOpen = useRef(false);
  const [status, setStatus] = useState("");
  useEffect(() => {
    if (c.open) inputRef.current?.focus();
    else if (wasOpen.current) launcher.current?.focus();
    wasOpen.current = c.open;
  }, [c.open]);
  // Announce only coarse progress, never streamed tokens.
  useEffect(() => {
    if (thread.running) setStatus(thread.step ?? "Copilot is working");
  }, [thread.running, thread.step]);
  useEffect(() => {
    if (!thread.running && wasOpen.current) setStatus(thread.error ? "Copilot run failed" : c.pendingCount ? `Copilot finished. ${c.pendingCount} approval pending` : "Copilot finished");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [thread.running]);
  useEffect(() => { scroller.current?.scrollTo({ top: scroller.current.scrollHeight }); }, [thread.messages, thread.step, thread.error]);

  if (!c.open) {
    return (
      <>
      <button ref={launcher} onClick={() => c.setOpen(true)} aria-label={c.pendingCount ? `Open copilot, ${c.pendingCount} approval pending` : "Open copilot"}
        className="fixed bottom-5 right-5 z-40 flex h-14 w-14 items-center justify-center rounded-full bg-blue-600 text-white shadow-lg transition hover:bg-blue-700 focus:outline-none focus:ring-4 focus:ring-blue-300 motion-reduce:transition-none">
        <Icon d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9L12 3z" />
        {c.pendingCount > 0 && <span className="absolute -right-1 -top-1 flex h-5 min-w-5 items-center justify-center rounded-full bg-amber-500 px-1 text-xs font-bold text-white">{c.pendingCount}</span>}
      </button>
      <Inspector />
      </>
    );
  }

  const submit = () => { const t = text.trim(); if (!t || thread.running) return; setText(""); void c.send(t); };
  const startResize = (e: React.PointerEvent) => {
    drag.current = { x: e.clientX, y: e.clientY, w: c.width, h: c.height };
    (e.target as HTMLElement).setPointerCapture(e.pointerId);
  };
  const doResize = (e: React.PointerEvent) => {
    if (!drag.current) return;
    c.setSize(drag.current.w + (drag.current.x - e.clientX), c.docked ? c.height : drag.current.h + (drag.current.y - e.clientY));
  };

  const style = c.docked ? { width: c.width } : { width: c.width, height: Math.min(c.height, typeof window !== "undefined" ? window.innerHeight - 40 : c.height) };
  const resizeKey = (e: React.KeyboardEvent) => {
    const step = e.shiftKey ? 80 : 20;
    if (e.key === "ArrowLeft") { e.preventDefault(); c.setSize(c.width + step, c.height); }
    else if (e.key === "ArrowRight") { e.preventDefault(); c.setSize(c.width - step, c.height); }
    else if (!c.docked && e.key === "ArrowUp") { e.preventDefault(); c.setSize(c.width, c.height + step); }
    else if (!c.docked && e.key === "ArrowDown") { e.preventDefault(); c.setSize(c.width, c.height - step); }
  };
  return (
    <>
    <aside aria-label="CareFlow copilot" aria-busy={thread.running} style={style}
      onKeyDown={(e) => { if (e.key === "Escape" && !e.defaultPrevented) c.setOpen(false); }}
      className={`fixed z-40 flex flex-col overflow-hidden border border-slate-200 bg-slate-50 shadow-2xl ${c.docked ? "bottom-0 right-0 top-0 rounded-none" : "bottom-5 right-5 rounded-xl"}`}>
      <div role="separator" tabIndex={0} aria-orientation="vertical" aria-label="Resize copilot (arrow keys)" aria-valuenow={c.width} aria-valuemin={320} aria-valuemax={900}
        onKeyDown={resizeKey} onPointerDown={startResize} onPointerMove={doResize} onPointerUp={() => (drag.current = null)}
        className={`absolute z-10 ${c.docked ? "left-0 top-0 h-full w-1.5 cursor-ew-resize" : "left-0 top-0 h-3 w-3 cursor-nwse-resize"} hover:bg-blue-300 focus:bg-blue-400 focus:outline-none`} />
      <header className="flex items-center gap-2 border-b border-slate-200 bg-white px-3 py-2">
        <div className="min-w-0 flex-1">
          <h2 className="text-sm font-semibold text-slate-900">CareFlow Copilot</h2>
          <p className="truncate text-xs text-slate-500">{screen.patientName ? `Patient: ${screen.patientName}` : "No patient chart open"}</p>
        </div>
        <button onClick={() => c.setInspectorOpen(true)} aria-label="Open DEV Inspector (Ctrl or Cmd+Shift+E)" title="DEV Inspector" className="rounded px-1.5 py-1 font-mono text-xs font-semibold text-slate-500 hover:bg-slate-100">[DEV]</button>
        <button onClick={() => c.setDocked(!c.docked)} aria-label={c.docked ? "Undock copilot" : "Dock copilot to the right"} className="rounded p-1.5 text-slate-500 hover:bg-slate-100">
          <Icon d={c.docked ? "M4 4h16v16H4zM9 4v16" : "M4 4h16v16H4zM15 4v16"} />
        </button>
        <button onClick={() => c.setOpen(false)} aria-label="Minimize copilot" className="rounded p-1.5 text-slate-500 hover:bg-slate-100"><Icon d="M6 12h12" /></button>
      </header>

      <div ref={scroller} className="flex-1 space-y-3 overflow-y-auto p-3" tabIndex={-1}>
        {!thread.loaded && <p className="py-6 text-center text-sm text-slate-500" role="status">Loading conversation…</p>}
        {thread.loaded && thread.messages.length === 0 && (
          <div className="space-y-2 py-2">
            <p className="text-sm text-slate-600">{screen.patientId ? "Ask about this patient, search our protocols, draft notes, or propose orders. I never change records without your approval." : "Open a patient chart for patient-specific help, or ask about our protocols."}</p>
            {SUGGESTIONS.slice(0, screen.patientId ? 3 : 1).map((s) => (
              <button key={s} onClick={() => void c.send(s)} disabled={thread.running} className="block w-full rounded-md border border-slate-200 bg-white p-2 text-left text-xs text-slate-700 hover:border-blue-300 hover:bg-blue-50">{s}</button>
            ))}
          </div>
        )}
        <Messages />
        {thread.error && (
          <div role="alert" className="rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-800">
            <p className="font-semibold">{thread.error.code}</p>
            <p>{thread.error.message}</p>
            {ERROR_HINTS[thread.error.code] && <p className="mt-1 text-xs text-red-700">{ERROR_HINTS[thread.error.code]}</p>}
            <div className="mt-2"><Button variant="secondary" onClick={() => void c.retry()}>Retry</Button></div>
          </div>
        )}
      </div>

      <div role="status" aria-live="polite" className="sr-only">{status}</div>
      {thread.running && (
        <div aria-hidden className="flex items-center gap-2 border-t border-blue-100 bg-blue-50 px-3 py-1.5 text-xs text-blue-800">
          <span aria-hidden className="inline-block h-2 w-2 animate-pulse rounded-full bg-blue-600" />
          {thread.step ?? "Working…"}
        </div>
      )}
      <form onSubmit={(e) => { e.preventDefault(); submit(); }} className="flex items-end gap-2 border-t border-slate-200 bg-white p-2">
        <label htmlFor="copilot-input" className="sr-only">Message the copilot</label>
        <textarea id="copilot-input" ref={inputRef} rows={2} value={text} onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); submit(); } }}
          placeholder="Ask the copilot…  (Enter to send, Shift+Enter for a new line)" disabled={!thread.loaded}
          className="flex-1 resize-none rounded-md border border-slate-300 px-2 py-1.5 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500" />
        {thread.running ? <Button type="button" variant="danger" onClick={c.stop}>Stop</Button> : <Button type="submit" disabled={!text.trim() || !thread.loaded}>Send</Button>}
      </form>
    </aside>
    <Inspector />
    </>
  );
}
