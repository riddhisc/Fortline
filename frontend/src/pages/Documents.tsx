import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, DocumentDetail, DocumentRow } from "../api";

const statusLabels: Record<string, string> = { uploaded: "Uploaded", processing: "Processing", parsed: "Parsed", failed: "Failed" };

export function DocumentsPage() {
  const client = useQueryClient();
  const [type, setType] = useState("");
  const [status, setStatus] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [selected, setSelected] = useState<DocumentDetail | null>(null);
  const [viewerUrl, setViewerUrl] = useState("");
  const query = useMemo(() => {
    const params = new URLSearchParams();
    if (type) params.set("doc_type", type);
    if (status) params.set("status", status);
    return params.toString() ? `?${params}` : "";
  }, [type, status]);
  const documents = useQuery({ queryKey: ["documents", query], queryFn: () => api.documents(query) });
  const upload = useMutation({
    mutationFn: () => {
      if (!file) throw new Error("Choose a file first.");
      return api.uploadDocument(file);
    },
    onSuccess: () => { setFile(null); client.invalidateQueries({ queryKey: ["documents"] }); },
  });
  const retry = useMutation({
    mutationFn: async (id: string) => {
      const jobs = await api.jobs();
      const job = jobs.find((candidate) => candidate.document_id === id && ["failed", "dead"].includes(candidate.status));
      if (!job) throw new Error("No failed job is available to retry.");
      return api.retryJob(job.id);
    },
    onSuccess: () => { client.invalidateQueries({ queryKey: ["documents"] }); void refreshSelected(); },
  });

  useEffect(() => {
    if (!selected) return;
    let active = true;
    void api.documentFile(selected.id).then((url) => { if (active) setViewerUrl(url); });
    return () => { active = false; if (viewerUrl) URL.revokeObjectURL(viewerUrl); };
  }, [selected?.id]);

  const open = async (row: DocumentRow) => setSelected(await api.document(row.id));
  const refreshSelected = async () => { if (selected) setSelected(await api.document(selected.id)); };

  return <div>
    <h1 className="text-2xl font-semibold">Documents</h1>
    <p className="mt-1 text-sm text-[#8fa5a1]">Secure repository for shipment PDFs and images. Phase 3 stores text only; structured extraction is deferred.</p>
    <div className="mt-4 rounded-xl border border-white/10 bg-white/[.04] p-4">
      <div className="flex flex-wrap items-center gap-3">
        <input type="file" accept=".pdf,.png,.jpg,.jpeg,application/pdf,image/png,image/jpeg" onChange={(event) => setFile(event.target.files?.[0] || null)} aria-label="Document file" />
        <button className="rounded-md bg-indigo-600 px-3 py-2 text-sm font-semibold text-white disabled:opacity-50" disabled={!file || upload.isPending} onClick={() => upload.mutate()}>{upload.isPending ? "Uploading…" : "Upload document"}</button>
        {file && <span className="text-xs text-[#8fa5a1]">{file.name}</span>}
      </div>
      {upload.isError && <p className="mt-2 text-sm text-red-300">{(upload.error as Error).message}</p>}
      {upload.isSuccess && <p className="mt-2 text-sm text-emerald-300">Uploaded and queued for processing.</p>}
    </div>
    <div className="mt-4 flex flex-wrap gap-2">
      <select className="rounded-md border bg-white/[.04] px-2 py-1 text-sm" value={type} onChange={(event) => setType(event.target.value)} aria-label="Document type">
        <option value="">All types</option><option value="commercial_invoice">Commercial invoice</option><option value="bill_of_lading">Bill of lading</option><option value="packing_list">Packing list</option><option value="other">Other</option>
      </select>
      <select className="rounded-md border bg-white/[.04] px-2 py-1 text-sm" value={status} onChange={(event) => setStatus(event.target.value)} aria-label="Document status">
        <option value="">All statuses</option><option value="uploaded">Uploaded</option><option value="processing">Processing</option><option value="parsed">Parsed</option><option value="failed">Failed</option>
      </select>
    </div>
    <div className="mt-4 grid gap-4 lg:grid-cols-[1fr_1.25fr]">
      <div className="overflow-hidden rounded-xl border border-white/10 bg-white/[.04]">
        <table className="w-full text-left text-sm"><thead className="bg-white/[.04] text-xs uppercase text-[#8fa5a1]"><tr><th className="px-3 py-2">File</th><th className="px-3 py-2">Type</th><th className="px-3 py-2">Status</th></tr></thead><tbody>
          {(documents.data || []).map((row) => <tr key={row.id} className="cursor-pointer border-t hover:bg-white/[.06]" onClick={() => void open(row)}><td className="px-3 py-3"><p className="font-medium">{row.original_filename}</p><p className="text-xs text-[#8fa5a1]">{new Date(row.created_at).toLocaleString()}</p></td><td className="px-3 py-3">{row.doc_type}</td><td className="px-3 py-3"><span className={`rounded-full px-2 py-1 text-xs ${row.status === "failed" ? "bg-red-400/15 text-red-200" : row.status === "parsed" ? "bg-emerald-400/15 text-emerald-200" : "bg-amber-400/15 text-amber-200"}`}>{statusLabels[row.status] || row.status}</span></td></tr>)}
          {(documents.data || []).length === 0 && <tr><td colSpan={3} className="px-3 py-8 text-center text-sm text-[#8fa5a1]">No documents match these filters.</td></tr>}
        </tbody></table>
      </div>
      <div className="rounded-xl border border-white/10 bg-white/[.04] p-4">
        {!selected && <p className="text-sm text-[#8fa5a1]">Select a document to inspect its viewer, processing stage, and page text.</p>}
        {selected && <>
          <div className="flex items-start justify-between gap-3"><div><h2 className="font-semibold">{selected.original_filename}</h2><p className="text-xs text-[#8fa5a1]">{selected.status_message}</p></div>{selected.status === "failed" && <button className="rounded-md border px-2 py-1 text-xs" onClick={() => { retry.mutate(selected.id); void refreshSelected(); }}>Retry</button>}</div>
          <div className="mt-3 flex items-center gap-1 text-xs">{["uploaded", "processing", "parsed"].map((stage, index) => <span key={stage} className={`rounded px-2 py-1 ${selected.status === stage || (selected.status === "parsed" && index < 2) ? "bg-indigo-400/15 text-indigo-200" : "bg-white/10 text-[#8fa5a1]"}`}>{stage === "processing" ? "parsing / OCR" : stage}{index < 2 && " →"}</span>)}{selected.status === "failed" && <span className="rounded bg-red-400/15 px-2 py-1 text-red-200">failed</span>}</div>
          {viewerUrl && (selected.mime_type === "application/pdf" ? <iframe className="mt-4 h-72 w-full rounded border" src={viewerUrl} title="Document viewer" sandbox="allow-same-origin" /> : <img className="mt-4 max-h-72 w-full rounded border object-contain" src={viewerUrl} alt={selected.original_filename} />)}
          <div className="mt-4 space-y-2">{selected.pages.map((page) => <div key={page.page_no} className="rounded border border-white/10 p-3"><div className="flex justify-between text-xs font-semibold text-[#8fa5a1]"><span>Page {page.page_no} · {page.text_source}</span><span>{page.ocr_confidence === null ? "Digital text" : `OCR ${page.ocr_confidence.toFixed(1)}%`}</span></div><pre className="mt-2 max-h-40 overflow-auto whitespace-pre-wrap text-xs text-slate-200">{page.text || "No text recovered on this page."}</pre></div>)}</div>
        </>}
      </div>
    </div>
  </div>;
}
