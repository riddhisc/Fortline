import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type ExceptionRow } from "../api";

const rank: Record<string, number> = { high: 0, medium: 1, low: 2 };

export function ExceptionsPage() {
  const [severity, setSeverity] = useState("");
  const [rule, setRule] = useState("");
  const [status, setStatus] = useState("open");
  const [crossSystem, setCrossSystem] = useState(false);
  const [comment, setComment] = useState("");
  const [selected, setSelected] = useState<ExceptionRow | null>(null);
  const queryClient = useQueryClient();
  const query = useQuery({
    queryKey: ["exceptions", severity, rule, status, crossSystem],
    queryFn: () => api.exceptions(`?status=${status}${severity ? `&severity=${severity}` : ""}${rule ? `&rule_code=${rule}` : ""}${crossSystem ? "&cross_system=true" : ""}`),
  });
  const stats = useQuery({ queryKey: ["exception-stats"], queryFn: api.exceptionStats });
  const events = useQuery({ queryKey: ["exception-events", selected?.id], queryFn: () => api.exceptionEvents(selected!.id), enabled: Boolean(selected) });
  const update = useMutation({ mutationFn: (nextStatus: string) => api.updateException(selected!.id, { version: selected!.version, status: nextStatus }), onSuccess: (row) => { setSelected(row); queryClient.invalidateQueries({ queryKey: ["exceptions"] }); queryClient.invalidateQueries({ queryKey: ["exception-stats"] }); } });
  const addComment = useMutation({ mutationFn: () => api.commentException(selected!.id, comment), onSuccess: () => { setComment(""); queryClient.invalidateQueries({ queryKey: ["exception-events", selected?.id] }); } });
  const rows = [...(query.data || [])].sort((a, b) => rank[a.severity] - rank[b.severity]);

  return (
    <div>
      <h1 className="text-2xl font-semibold">Exceptions</h1>
      <p className="mt-1 text-sm text-slate-500">Deterministic rules only. The model does not decide what is an exception.</p>
      <div className="mt-4 flex flex-wrap gap-2">
        <select className="rounded-md border bg-white px-2 py-1 text-sm" value={status} onChange={(event) => setStatus(event.target.value)} aria-label="Status">
          <option value="open">Open</option><option value="investigating">Investigating</option><option value="pending_info">Pending info</option><option value="resolved">Resolved</option><option value="dismissed">Dismissed</option>
        </select>
        <select className="rounded-md border bg-white px-2 py-1 text-sm" value={severity} onChange={(event) => setSeverity(event.target.value)} aria-label="Severity">
          <option value="">All severities</option>
          <option value="high">High</option>
          <option value="medium">Medium</option>
          <option value="low">Low</option>
        </select>
        <input className="rounded-md border bg-white px-2 py-1 text-sm" placeholder="Rule code" value={rule} onChange={(event) => setRule(event.target.value)} aria-label="Rule code" />
        <label className="flex items-center gap-2 rounded-md border bg-white px-2 py-1 text-sm"><input type="checkbox" checked={crossSystem} onChange={(event) => setCrossSystem(event.target.checked)} /> Cross-system</label>
        <span className="rounded-md bg-slate-100 px-2 py-1 text-xs text-slate-600">Total: {stats.data?.total ?? "—"}</span>
      </div>
      {query.isLoading && <p className="mt-6 text-sm text-slate-500">Loading exceptions…</p>}
      {query.isError && <p className="mt-6 text-sm text-red-700">{(query.error as Error).message}</p>}
      {query.data && rows.length === 0 && <p className="mt-6 text-sm text-slate-500">No open exceptions. Load demo data on Ask Fortline, then come back.</p>}
      <div className="mt-4 grid gap-4 lg:grid-cols-[1.4fr_1fr]">
        <div className="overflow-auto rounded-xl border border-slate-200 bg-white">
          <table className="w-full text-left text-sm">
            <thead className="bg-slate-50 text-xs uppercase text-slate-500">
              <tr>
                <th className="px-3 py-2">Severity</th>
                <th className="px-3 py-2">Shipment</th>
                <th className="px-3 py-2">Rule</th>
                <th className="px-3 py-2">Supplier</th>
                <th className="px-3 py-2">Status</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.id} className="cursor-pointer border-t border-slate-100 hover:bg-indigo-50" onClick={() => setSelected(row)}>
                  <td className="px-3 py-2"><Severity value={row.severity} /></td>
                  <td className="px-3 py-2 font-mono text-xs">{row.reference_no}</td>
                  <td className="px-3 py-2 text-xs">{row.rule_code}</td>
                  <td className="px-3 py-2">{row.supplier}</td>
                  <td className="px-3 py-2 text-xs">{row.status}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <aside className="rounded-xl border border-slate-200 bg-white p-4">
          {selected ? (
            <>
              <p className="font-mono text-xs text-slate-500">{selected.reference_no}</p>
              <h2 className="mt-1 text-lg font-semibold">{selected.rule_code}</h2>
              <p className="text-sm text-slate-500">{selected.carrier} · {selected.destination_port}</p>
              <div className="mt-3 flex gap-2">
                <button className="rounded bg-indigo-600 px-2 py-1 text-xs font-semibold text-white" onClick={() => update.mutate("investigating")}>Investigate</button>
                <button className="rounded border px-2 py-1 text-xs" onClick={() => update.mutate("resolved")}>Resolve</button>
                <button className="rounded border px-2 py-1 text-xs" onClick={() => update.mutate("dismissed")}>Dismiss</button>
              </div>
              <div className="mt-3 grid gap-2 sm:grid-cols-2"><Evidence title="Fortline evidence" value={selected.evidence?.fortline} /><Evidence title="Portline evidence" value={selected.evidence?.portline} /></div>
              <pre className="mt-3 max-h-48 overflow-auto rounded-md bg-slate-950 p-3 text-xs text-slate-100">{JSON.stringify(selected.evidence, null, 2)}</pre>
              <div className="mt-3 border-t pt-3">
                <p className="text-xs font-semibold uppercase text-slate-500">Timeline</p>
                <ul className="mt-2 space-y-1 text-xs text-slate-600">{(events.data || []).map((event) => <li key={event.id}><span className="font-semibold">{event.event_type}</span> — {event.body}</li>)}</ul>
                <div className="mt-2 flex gap-2"><input className="min-w-0 flex-1 rounded border px-2 py-1 text-xs" placeholder="Add comment" value={comment} onChange={(event) => setComment(event.target.value)} /><button className="rounded bg-slate-900 px-2 py-1 text-xs text-white" disabled={!comment || addComment.isPending} onClick={() => addComment.mutate()}>Comment</button></div>
              </div>
            </>
          ) : (
            <p className="text-sm text-slate-400">Select a row to see the evidence the rule stored.</p>
          )}
        </aside>
      </div>
    </div>
  );
}

function Evidence({ title, value }: { title: string; value: unknown }) {
  return <div className="rounded-md border border-slate-200 bg-slate-50 p-2"><p className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">{title}</p><pre className="mt-1 max-h-32 overflow-auto whitespace-pre-wrap text-[11px] text-slate-700">{value ? JSON.stringify(value, null, 2) : "No evidence recorded"}</pre></div>;
}

function Severity({ value }: { value: string }) {
  const tone = value === "high" ? "bg-red-100 text-red-800" : value === "medium" ? "bg-amber-100 text-amber-800" : "bg-slate-100 text-slate-700";
  return <span className={`rounded-full px-2 py-0.5 text-xs font-semibold uppercase ${tone}`}>{value}</span>;
}
