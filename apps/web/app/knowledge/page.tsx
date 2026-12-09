"use client";
import { useRef, useState } from "react";
import { Async, Badge, Button, Card, ErrorBox, Table, Td } from "@/components/ui";
import { post } from "@/lib/api";
import { fmtDateTime } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { KnowledgeCategory, KnowledgeDoc, KnowledgeHit } from "@/lib/types";

const CATEGORIES: { value: KnowledgeCategory; label: string }[] = [
  { value: "guideline", label: "Guideline" }, { value: "drug_monograph", label: "Drug monograph" },
  { value: "hospital_sop", label: "Hospital SOP" }, { value: "formulary", label: "Formulary" },
];
const MAX_BYTES = 500_000;
const field = "mt-1 w-full rounded-md border border-slate-300 px-2 py-1.5 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500";

function Upload() {
  const [title, setTitle] = useState("");
  const [category, setCategory] = useState<KnowledgeCategory | "">("");
  const [content, setContent] = useState("");
  const [sourceRef, setSourceRef] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [ok, setOk] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  async function onFile(f: File | undefined) {
    if (!f) return;
    if (!/\.(md|markdown|txt)$/i.test(f.name)) return setError("Only .md and .txt files are supported in Phase 1 (no PDF).");
    if (f.size > MAX_BYTES) return setError("File is larger than 500 KB.");
    setError(null);
    setContent(await f.text());
    if (!title) setTitle(f.name.replace(/\.(md|markdown|txt)$/i, ""));
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setOk(null);
    if (!title.trim() || !category || !content.trim()) return setError("Title, category and content are required.");
    setBusy(true); setError(null);
    try {
      const d = await post<KnowledgeDoc>("/api/knowledge/documents", {
        title: title.trim(), category, content, source_ref: sourceRef.trim() || undefined,
      });
      setOk(`Indexed “${d.title}” v${d.version}: ${d.chunk_count} chunk${d.chunk_count === 1 ? "" : "s"}.`);
      setTitle(""); setContent(""); setSourceRef(""); setCategory("");
      if (fileRef.current) fileRef.current.value = "";
    } catch (err) {
      setError((err as Error).message);
    } finally { setBusy(false); }
  }

  return (
    <Card title="Upload a document">
      <form onSubmit={submit} className="grid gap-3 md:grid-cols-2" noValidate>
        <div>
          <label htmlFor="k-title" className="text-sm font-medium">Title <span className="text-red-600">*</span></label>
          <input id="k-title" className={field} value={title} onChange={(e) => setTitle(e.target.value)} maxLength={300} />
          <p className="mt-0.5 text-xs text-slate-500">Re-uploading the same title creates a new version; old versions are kept.</p>
        </div>
        <div>
          <label htmlFor="k-cat" className="text-sm font-medium">Category <span className="text-red-600">*</span></label>
          <select id="k-cat" className={field} value={category} onChange={(e) => setCategory(e.target.value as KnowledgeCategory)}>
            <option value="">Select…</option>
            {CATEGORIES.map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
          </select>
        </div>
        <div className="md:col-span-2">
          <label htmlFor="k-file" className="text-sm font-medium">Markdown or text file</label>
          <input id="k-file" ref={fileRef} type="file" accept=".md,.markdown,.txt" className="mt-1 block text-sm" onChange={(e) => onFile(e.target.files?.[0])} />
        </div>
        <div className="md:col-span-2">
          <label htmlFor="k-content" className="text-sm font-medium">…or paste content <span className="text-red-600">*</span></label>
          <textarea id="k-content" rows={8} className={field} value={content} onChange={(e) => setContent(e.target.value)} placeholder="# Hospital NSTEMI Escalation SOP — 2026" />
        </div>
        <div>
          <label htmlFor="k-src" className="text-sm font-medium">Source reference</label>
          <input id="k-src" className={field} value={sourceRef} onChange={(e) => setSourceRef(e.target.value)} maxLength={300} />
        </div>
        <div className="flex items-end justify-end"><Button type="submit" disabled={busy}>{busy ? "Chunking and embedding…" : "Upload & index"}</Button></div>
        <div className="md:col-span-2 space-y-2">
          {error && <ErrorBox message={error} />}
          {ok && <p role="status" className="rounded-md border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-800">{ok}</p>}
        </div>
      </form>
    </Card>
  );
}

function Search() {
  const [q, setQ] = useState("");
  const [category, setCategory] = useState<KnowledgeCategory | "">("");
  const [allVersions, setAllVersions] = useState(false);
  const [hits, setHits] = useState<KnowledgeHit[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function run(e: React.FormEvent) {
    e.preventDefault();
    if (!q.trim()) return;
    setBusy(true); setError(null);
    try {
      setHits(await post<KnowledgeHit[]>("/api/knowledge/search", {
        query: q.trim(), category: category || undefined, versions: allVersions ? "all" : "latest",
      }));
    } catch (err) { setError((err as Error).message); setHits(null); } finally { setBusy(false); }
  }

  return (
    <Card title="Search the knowledge base">
      <form onSubmit={run} className="flex flex-wrap items-center gap-2">
        <input aria-label="Search query" value={q} onChange={(e) => setQ(e.target.value)} placeholder="e.g. when to escalate NSTEMI to cardiology"
          className="min-w-64 flex-1 rounded-md border border-slate-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500" />
        <select aria-label="Category" value={category} onChange={(e) => setCategory(e.target.value as KnowledgeCategory | "")} className="rounded-md border border-slate-300 px-2 py-2 text-sm">
          <option value="">All categories</option>
          {CATEGORIES.map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
        </select>
        <label className="flex items-center gap-1 text-sm text-slate-600"><input type="checkbox" checked={allVersions} onChange={(e) => setAllVersions(e.target.checked)} /> All versions</label>
        <Button type="submit" disabled={busy || !q.trim()}>{busy ? "Searching…" : "Search"}</Button>
      </form>
      <div className="mt-4 space-y-3">
        {error && <ErrorBox message={error} />}
        {hits && hits.length === 0 && <p className="py-4 text-center text-sm text-slate-500">No matching passages.</p>}
        {hits?.map((h, i) => (
          <article key={h.chunk_id} className="rounded-md border border-slate-200 p-3">
            <header className="flex flex-wrap items-center gap-2 text-sm">
              <span className="text-slate-400">#{i + 1}</span>
              <b>{h.document_title}</b>
              <Badge tone="blue">v{h.version}</Badge>
              <Badge>{h.category.replace("_", " ")}</Badge>
              {h.heading && <span className="text-slate-500">§ {h.heading}</span>}
              <span className="ml-auto text-xs text-slate-500" title="Reciprocal Rank Fusion score">
                score {h.score.toFixed(4)} · semantic #{h.semantic_rank ?? "–"} · keyword #{h.keyword_rank ?? "–"}
              </span>
            </header>
            <p className="mt-2 whitespace-pre-wrap text-sm text-slate-700">{h.excerpt}{h.content.length > h.excerpt.length ? "…" : ""}</p>
          </article>
        ))}
      </div>
    </Card>
  );
}

export default function Knowledge() {
  const docs = useApi<KnowledgeDoc[]>("/api/knowledge/documents");
  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold">Knowledge base</h1>
      <Upload />
      <Search />
      <Card title="Documents">
        <Async state={docs} empty="No documents uploaded yet.">
          {(rows) => (
            <Table head={["Title", "Category", "Version", "Chunks", "Uploaded"]}>
              {rows.map((d) => (
                <tr key={d.id} className={d.is_latest ? "" : "text-slate-400"}>
                  <Td className="font-medium">{d.title}{!d.is_latest && <span className="ml-2 text-xs">(superseded)</span>}</Td>
                  <Td>{d.category.replace("_", " ")}</Td><Td>v{d.version}</Td><Td>{d.chunk_count}</Td><Td>{fmtDateTime(d.created_at)}</Td>
                </tr>
              ))}
            </Table>
          )}
        </Async>
      </Card>
    </div>
  );
}
