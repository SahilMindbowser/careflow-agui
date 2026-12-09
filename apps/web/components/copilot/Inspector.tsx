"use client";
import { useEffect, useMemo, useRef, useState } from "react";
import type { Message } from "@ag-ui/client";
import { Badge, Button } from "@/components/ui";
import { useCopilot, type RunRecord } from "./CopilotProvider";
import { ReplayAgent } from "./ReplayAgent";
import {
  FAMILIES, FAMILY_COLOR, download, family, parseTrace, summary, timing, toTrace, type Family, type TraceFile,
} from "./trace";

const TABS = ["Events", "Timeline", "State & Retrieval", "Run", "Replay"] as const;
type Tab = (typeof TABS)[number];
type ViewRun = RunRecord & { source: "live" | "imported" };
const pretty = (v: unknown) => JSON.stringify(v, null, 2);
const copy = (v: unknown) => navigator.clipboard?.writeText(typeof v === "string" ? v : pretty(v));
const STATUS_TONE = { running: "blue", finished: "green", error: "red", aborted: "amber" } as const;

function Json({ value, max = "max-h-72" }: { value: unknown; max?: string }) {
  return (
    <div className="relative">
      <button onClick={() => copy(value)} className="absolute right-2 top-2 rounded bg-white/90 px-2 py-0.5 text-xs text-slate-600 ring-1 ring-slate-200 hover:bg-white">Copy</button>
      <pre className={`${max} overflow-auto rounded-md bg-slate-900 p-3 text-[11px] leading-snug text-slate-100`}>{pretty(value)}</pre>
    </div>
  );
}

// ------------------------------------------------------------------ Events
function EventsTab({ run }: { run: ViewRun }) {
  const [fams, setFams] = useState<Set<Family>>(new Set(FAMILIES));
  const [q, setQ] = useState("");
  const [sel, setSel] = useState<number | null>(null);
  const [follow, setFollow] = useState(true);
  const end = useRef<HTMLLIElement>(null);
  const rows = useMemo(() => run.events.map((e, i) => ({ ...e, i })).filter((r) => fams.has(family(String(r.event.type))) && (!q || JSON.stringify(r.event).toLowerCase().includes(q.toLowerCase()))), [run.events, fams, q]);
  useEffect(() => { if (follow && sel === null) end.current?.scrollIntoView({ block: "end" }); }, [rows.length, follow, sel]);
  const shown = rows.slice(-1000);
  const selected = sel !== null ? run.events[sel] : null;

  return (
    <div className="grid h-full min-h-0 gap-3 md:grid-cols-2">
      <div className="flex min-h-0 flex-col gap-2">
        <div className="flex flex-wrap items-center gap-1" role="group" aria-label="Filter by event family">
          {FAMILIES.map((f) => (
            <button key={f} aria-pressed={fams.has(f)} onClick={() => setFams((s) => { const n = new Set(s); if (n.has(f)) n.delete(f); else n.add(f); return n; })}
              className={`rounded-full px-2 py-0.5 text-xs ${fams.has(f) ? FAMILY_COLOR[f] : "bg-white text-slate-400 line-through ring-1 ring-slate-200"}`}>{f}</button>
          ))}
          <label className="ml-auto flex items-center gap-1 text-xs text-slate-600"><input type="checkbox" checked={follow} onChange={(e) => setFollow(e.target.checked)} /> follow</label>
        </div>
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search events (type, tool, text…)" aria-label="Search events" className="rounded-md border border-slate-300 px-2 py-1 text-sm" />
        <p className="text-xs text-slate-500">{rows.length} of {run.events.length} events{rows.length > 1000 ? " (showing last 1000)" : ""}</p>
        <ul className="min-h-0 flex-1 overflow-auto rounded-md border border-slate-200 bg-white font-mono text-xs">
          {shown.map((r) => {
            const t = String(r.event.type);
            return (
              <li key={r.i}>
                <button onClick={() => setSel(sel === r.i ? null : r.i)} aria-pressed={sel === r.i} className={`flex w-full items-center gap-2 px-2 py-1 text-left hover:bg-slate-50 ${sel === r.i ? "bg-blue-50" : ""}`}>
                  <span className="w-14 shrink-0 text-right text-slate-400">+{r.t}ms</span>
                  <span className={`shrink-0 rounded px-1.5 py-0.5 ${FAMILY_COLOR[family(t)]}`}>{t}</span>
                  <span className="truncate text-slate-600">{summary(r.event)}</span>
                </button>
              </li>
            );
          })}
          <li ref={end} aria-hidden />
        </ul>
      </div>
      <div className="min-h-0 overflow-auto">
        {selected ? (
          <div className="space-y-2">
            <p className="text-xs text-slate-500">Event #{sel! + 1} at +{selected.t}ms</p>
            <Json value={selected.event} max="max-h-[28rem]" />
            {selected.event.type === "STATE_DELTA" && <p className="text-xs text-slate-500">RFC 6902 JSON Patch applied to the shared agent state.</p>}
          </div>
        ) : <p className="py-8 text-center text-sm text-slate-500">Select an event to see its raw JSON.</p>}
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ Timeline
function TimelineTab({ run }: { run: ViewRun }) {
  const tm = timing(run);
  const total = Math.max(tm.total ?? 1, 1);
  const fmt = (ms: number | null) => (ms === null ? "–" : ms >= 1000 ? `${(ms / 1000).toFixed(2)} s` : `${ms} ms`);
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        {[["Total duration", fmt(tm.total)], ["Time to first token", fmt(tm.ttft)], ["Steps", String(tm.spans.filter((s) => s.kind === "step").length)], ["Tool calls", String(tm.spans.filter((s) => s.kind === "tool").length)]].map(([k, v]) => (
          <div key={k} className="rounded-md border border-slate-200 bg-white p-3"><p className="text-xl font-semibold">{v}</p><p className="text-xs text-slate-500">{k}</p></div>
        ))}
      </div>
      <p className="text-xs text-slate-500">Client-observed timings: they include network and streaming latency. TTFT is the first streamed token or tool-argument chunk.</p>
      {tm.spans.length === 0 ? <p className="py-6 text-center text-sm text-slate-500">No completed steps in this run yet.</p> : (
        <ul className="space-y-1.5" aria-label="Step and tool timeline">
          {[...tm.spans].sort((a, b) => a.start - b.start).map((s, i) => (
            <li key={i} className="grid grid-cols-[11rem_1fr_5rem] items-center gap-2 text-xs">
              <span className="truncate text-slate-700" title={s.label}>{s.kind === "tool" ? "🔧 " : ""}{s.label}</span>
              <div className="relative h-4 rounded bg-slate-100">
                <div className={`absolute top-0 h-4 rounded ${s.kind === "tool" ? "bg-blue-500" : "bg-violet-400"}`} style={{ left: `${(s.start / total) * 100}%`, width: `${Math.max(((s.end - s.start) / total) * 100, 0.8)}%` }} />
                {tm.ttft !== null && i === 0 && <div className="absolute top-0 h-4 w-px bg-emerald-600" style={{ left: `${(tm.ttft / total) * 100}%` }} title="first token" />}
              </div>
              <span className="text-right text-slate-500">{fmt(s.end - s.start)}</span>
            </li>
          ))}
        </ul>
      )}
      <p className="text-xs text-slate-500">Events by family: {Object.entries(tm.counts).map(([k, v]) => `${k} ${v}`).join(" · ")}</p>
    </div>
  );
}

// ------------------------------------------------------------------ State & retrieval
function StateTab({ run }: { run: ViewRun }) {
  const deltas = run.events.filter((e) => e.event.type === "STATE_DELTA");
  const snapshot = run.events.find((e) => e.event.type === "STATE_SNAPSHOT");
  const cites = run.events.filter((e) => e.event.type === "CUSTOM" && e.event.name === "careflow.citations");
  const chunks: Record<string, unknown>[] = cites.flatMap((c) => ((c.event.value as { citations: Record<string, unknown>[] }).citations ?? []).map((x) => ({ ...x, t: c.t })));
  const warnings = run.events.filter((e) => e.event.type === "CUSTOM" && e.event.name === "careflow.proposalWarnings");
  return (
    <div className="space-y-5">
      <section><h3 className="mb-1 text-sm font-semibold">RunAgentInput sent by @ag-ui/client</h3><Json value={run.input} /></section>
      <section>
        <h3 className="mb-1 text-sm font-semibold">Retrieved chunks ({chunks.length})</h3>
        {chunks.length === 0 ? <p className="text-sm text-slate-500">No retrieval in this run.</p> : (
          <div className="overflow-x-auto rounded-md border border-slate-200 bg-white">
            <table className="w-full text-left text-xs">
              <thead><tr className="border-b text-slate-500"><th className="p-2">+ms</th><th>Source</th><th>Score (RRF)</th><th>Semantic #</th><th>Keyword #</th><th>Excerpt</th></tr></thead>
              <tbody className="divide-y divide-slate-100">
                {chunks.map((c, i) => (
                  <tr key={i} className="align-top">
                    <td className="p-2 text-slate-400">{String(c.t)}</td>
                    <td className="pr-2"><b>{String(c.title)}</b>{c.version ? ` v${String(c.version)}` : ""}{c.heading ? <span className="text-slate-500"> § {String(c.heading)}</span> : null}</td>
                    <td className="font-mono">{typeof c.score === "number" ? c.score.toFixed(4) : "–"}</td>
                    <td className="font-mono">{String(c.semantic_rank ?? "–")}</td><td className="font-mono">{String(c.keyword_rank ?? "–")}</td>
                    <td className="max-w-xs truncate text-slate-600" title={String(c.excerpt)}>{String(c.excerpt)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
      {warnings.length > 0 && <section><h3 className="mb-1 text-sm font-semibold">Safety warnings attached to proposals</h3><Json value={warnings.map((w) => w.event.value)} /></section>}
      <section>
        <h3 className="mb-1 text-sm font-semibold">State: snapshot and {deltas.length} delta patch{deltas.length === 1 ? "" : "es"}</h3>
        {snapshot && <Json value={(snapshot.event as { snapshot: unknown }).snapshot} max="max-h-40" />}
        {deltas.length > 0 && (
          <ol className="mt-2 space-y-1 font-mono text-[11px]">
            {deltas.slice(0, 60).map((d, i) => (
              <li key={i} className="truncate rounded bg-amber-50 px-2 py-1"><span className="text-slate-400">+{d.t}ms </span>
                {(d.event.delta as { op: string; path: string; value?: unknown }[]).map((o) => `${o.op} ${o.path} ${JSON.stringify(o.value ?? "").slice(0, 70)}`).join("; ")}</li>
            ))}
            {deltas.length > 60 && <li className="text-slate-500">…{deltas.length - 60} more (see Events tab)</li>}
          </ol>
        )}
      </section>
    </div>
  );
}

// ------------------------------------------------------------------ Run control
function RunTab({ runs, view, setView, onImport, imported }: { runs: ViewRun[]; view: ViewRun | null; setView: (id: string) => void; onImport: (t: TraceFile) => void; imported: boolean }) {
  const { stop, thread, getRuns } = useCopilot();
  const [msg, setMsg] = useState<string | null>(null);
  const lastErr = [...runs].reverse().flatMap((r) => r.events.filter((e) => e.event.type === "RUN_ERROR").map((e) => ({ r, e }))).at(0);
  const live = getRuns();

  const onFile = async (f: File | undefined) => {
    if (!f) return;
    try { onImport(parseTrace(await f.text())); setMsg(`Imported ${f.name}.`); } catch (e) { setMsg((e as Error).message); }
  };
  return (
    <div className="space-y-5">
      <div role="note" className="rounded-md border border-amber-200 bg-amber-50 p-2 text-xs text-amber-900">
        Traces contain the full conversation and tool results, which may include patient data. Keep them inside the dev team. In production, traces must not contain PHI.
      </div>
      <section className="flex flex-wrap items-center gap-3">
        <Button variant="danger" onClick={stop} disabled={!thread.running}>Stop current run</Button>
        <span className="text-sm text-slate-600">{thread.running ? `Running: ${thread.step ?? "working"}` : "No run in progress"}</span>
      </section>
      <section>
        <h3 className="mb-1 text-sm font-semibold">Last RUN_ERROR</h3>
        {lastErr ? <div className="space-y-1"><p className="text-sm"><Badge tone="red">{String(lastErr.e.event.code)}</Badge> {String(lastErr.e.event.message)}</p><Json value={lastErr.e.event} max="max-h-40" /></div> : <p className="text-sm text-slate-500">None recorded.</p>}
      </section>
      <section>
        <div className="mb-1 flex flex-wrap items-center gap-2">
          <h3 className="text-sm font-semibold">Runs</h3>
          <Button variant="secondary" disabled={!view} onClick={() => view && download(`careflow-trace-${view.runId.slice(0, 8)}.json`, toTrace([view]))}>Export selected run</Button>
          <Button variant="secondary" disabled={live.length === 0} onClick={() => download("careflow-trace-all.json", toTrace(live))}>Export all live runs</Button>
          <label className="cursor-pointer rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50">
            Import trace…<input type="file" accept="application/json,.json" className="sr-only" onChange={(e) => { void onFile(e.target.files?.[0]); e.target.value = ""; }} />
          </label>
        </div>
        {msg && <p role="status" className="mb-1 text-xs text-slate-600">{msg}</p>}
        {runs.length === 0 ? <p className="text-sm text-slate-500">No runs yet. Ask the copilot something, or import a trace.</p> : (
          <ul className="divide-y divide-slate-100 rounded-md border border-slate-200 bg-white text-sm">
            {[...runs].reverse().map((r) => (
              <li key={`${r.source}-${r.runId}`}>
                <button onClick={() => setView(`${r.source}-${r.runId}`)} aria-pressed={view?.runId === r.runId && view.source === r.source} className={`flex w-full items-center gap-2 px-3 py-2 text-left hover:bg-slate-50 ${view?.runId === r.runId && view.source === r.source ? "bg-blue-50" : ""}`}>
                  <Badge tone={STATUS_TONE[r.status]}>{r.status}</Badge>
                  {r.source === "imported" && <Badge tone="amber">imported</Badge>}
                  <span className="font-mono text-xs">{r.runId.slice(0, 8)}</span>
                  <span className="truncate text-xs text-slate-500">{r.threadId}</span>
                  <span className="ml-auto text-xs text-slate-400">{r.events.length} events</span>
                </button>
              </li>
            ))}
          </ul>
        )}
        {imported && <p className="mt-1 text-xs text-slate-500">Imported runs are view-only. Use the Replay tab to play one back without calling the model.</p>}
      </section>
    </div>
  );
}

// ------------------------------------------------------------------ Replay
function ReplayTab({ run }: { run: ViewRun | null }) {
  const [speed, setSpeed] = useState(1);
  const [playing, setPlaying] = useState(false);
  const [applied, setApplied] = useState(0);
  const [messages, setMessages] = useState<Message[]>([]);
  const [state, setState] = useState<unknown>(null);
  const [error, setError] = useState<string | null>(null);
  const agentRef = useRef<ReplayAgent | null>(null);

  const play = async () => {
    if (!run) return;
    agentRef.current?.abortRun();
    setApplied(0); setError(null); setMessages([]); setState(null); setPlaying(true);
    const agent = new ReplayAgent(run, speed === 0 ? Infinity : speed);
    agentRef.current = agent;
    agent.subscribe({
      onEvent: () => setApplied((n) => n + 1),
      onMessagesChanged: ({ messages: m }) => setMessages([...m]),
      onStateChanged: ({ state: s }) => setState(JSON.parse(JSON.stringify(s))),
      onRunErrorEvent: ({ event }) => setError(`${event.code ?? "RUN_ERROR"}: ${event.message}`),
    });
    try { await agent.runAgent({ runId: run.runId }); } catch (e) { setError((e as Error).message); } finally { setPlaying(false); }
  };
  useEffect(() => () => agentRef.current?.abortRun(), []);
  useEffect(() => { agentRef.current?.abortRun(); setApplied(0); setMessages([]); setState(null); setError(null); }, [run?.runId, run?.source]);

  if (!run) return <p className="py-8 text-center text-sm text-slate-500">Select or import a run first (Run tab).</p>;
  const total = run.events.length;
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <Button onClick={play} disabled={playing}>{playing ? "Replaying…" : "Replay run"}</Button>
        {playing && <Button variant="secondary" onClick={() => agentRef.current?.abortRun()}>Stop</Button>}
        <label className="text-sm text-slate-600">Speed{" "}
          <select value={speed} onChange={(e) => setSpeed(Number(e.target.value))} className="rounded border border-slate-300 px-1 py-0.5 text-sm">
            <option value={1}>1× (recorded timing, ≤0.4 s gaps)</option><option value={4}>4×</option><option value={0}>Instant</option>
          </select>
        </label>
        <span className="text-xs text-slate-500">Replays through the real AG-UI client. No model or network call is made.</span>
      </div>
      <div className="h-2 overflow-hidden rounded bg-slate-200" role="progressbar" aria-valuemin={0} aria-valuemax={total} aria-valuenow={applied} aria-label="Replay progress"><div className="h-2 bg-blue-500" style={{ width: `${(applied / Math.max(total, 1)) * 100}%` }} /></div>
      <p className="text-xs text-slate-500">{applied}/{total} events applied</p>
      {error && <p role="alert" className="rounded border border-red-200 bg-red-50 p-2 text-sm text-red-800">{error}</p>}
      <div className="grid gap-3 md:grid-cols-2">
        <section aria-label="Replayed transcript">
          <h3 className="mb-1 text-sm font-semibold">Reconstructed transcript</h3>
          <ol className="space-y-2 rounded-md border border-slate-200 bg-white p-2 text-sm">
            {messages.length === 0 && <li className="text-slate-400">Nothing replayed yet.</li>}
            {messages.map((m) => (
              <li key={m.id}>
                <span className="text-xs font-semibold uppercase text-slate-400">{m.role}</span>
                {"content" in m && m.content ? <p className="whitespace-pre-wrap">{String(m.content)}</p> : null}
                {"toolCalls" in m && (m as { toolCalls?: { id: string; function: { name: string; arguments: string } }[] }).toolCalls?.map((c) => (
                  <p key={c.id} className="truncate font-mono text-xs text-blue-700">🔧 {c.function.name}({c.function.arguments})</p>
                ))}
              </li>
            ))}
          </ol>
        </section>
        <section aria-label="Replayed state"><h3 className="mb-1 text-sm font-semibold">Reconstructed state</h3>{state ? <Json value={state} max="max-h-80" /> : <p className="text-sm text-slate-400">–</p>}</section>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ shell
export function Inspector() {
  const { inspectorOpen, setInspectorOpen, getRuns, onEvent } = useCopilot();
  const [tab, setTab] = useState<Tab>("Events");
  const [imported, setImported] = useState<ViewRun[]>([]);
  const [viewKey, setViewKey] = useState<string | null>(null);
  const [, force] = useState(0);
  const ref = useRef<HTMLDivElement>(null);
  const prevFocus = useRef<Element | null>(null);

  useEffect(() => {
    let raf = 0;
    const off = onEvent(() => { cancelAnimationFrame(raf); raf = requestAnimationFrame(() => force((n) => n + 1)); });
    return () => { off(); cancelAnimationFrame(raf); };
  }, [onEvent]);
  useEffect(() => {
    if (inspectorOpen) { prevFocus.current = document.activeElement; ref.current?.focus(); }
    else if (prevFocus.current instanceof HTMLElement) prevFocus.current.focus();
  }, [inspectorOpen]);

  if (!inspectorOpen) return null;
  const live: ViewRun[] = getRuns().map((r) => ({ ...r, source: "live" as const }));
  const runs = [...imported, ...live];
  const view = runs.find((r) => `${r.source}-${r.runId}` === viewKey) ?? live.at(-1) ?? imported.at(-1) ?? null;

  const onImport = (t: TraceFile) => {
    const add = t.runs.map((r) => ({ ...r, endedAt: null, status: "finished" as const, source: "imported" as const }));
    setImported((cur) => [...cur.filter((c) => !add.some((a) => a.runId === c.runId)), ...add]);
    if (add[0]) setViewKey(`imported-${add[0].runId}`);
  };

  return (
    <div ref={ref} tabIndex={-1} role="dialog" aria-modal="false" aria-label="DEV Inspector"
      onKeyDown={(e) => { if (e.key === "Escape") setInspectorOpen(false); }}
      className="fixed inset-4 z-50 flex flex-col overflow-hidden rounded-xl border border-slate-300 bg-slate-50 shadow-2xl outline-none">
      <header className="flex flex-wrap items-center gap-3 border-b border-slate-200 bg-white px-4 py-2">
        <h2 className="text-sm font-bold text-slate-900">DEV Inspector</h2>
        <span className="text-xs text-slate-500">AG-UI protocol · {view ? `run ${view.runId.slice(0, 8)} (${view.source})` : "no run"}</span>
        <nav role="tablist" aria-label="Inspector views" className="ml-4 flex gap-1">
          {TABS.map((t) => (
            <button key={t} role="tab" aria-selected={tab === t} onClick={() => setTab(t)} className={`rounded-md px-3 py-1 text-sm ${tab === t ? "bg-blue-600 text-white" : "text-slate-600 hover:bg-slate-100"}`}>{t}</button>
          ))}
        </nav>
        <span className="ml-auto hidden text-xs text-slate-400 md:inline">⌘/Ctrl+Shift+E to toggle · Esc to close</span>
        <button onClick={() => setInspectorOpen(false)} aria-label="Close inspector" className="rounded p-1.5 text-slate-500 hover:bg-slate-100">✕</button>
      </header>
      <div role="tabpanel" className="min-h-0 flex-1 overflow-auto p-4">
        {tab === "Run" ? <RunTab runs={runs} view={view} setView={setViewKey} onImport={onImport} imported={imported.length > 0} />
          : tab === "Replay" ? <ReplayTab run={view} />
          : !view ? <p className="py-12 text-center text-sm text-slate-500">No runs recorded yet. Ask the copilot something, or import a trace from the Run tab.</p>
          : tab === "Events" ? <EventsTab key={view.source + view.runId} run={view} />
          : tab === "Timeline" ? <TimelineTab run={view} />
          : <StateTab run={view} />}
      </div>
    </div>
  );
}
