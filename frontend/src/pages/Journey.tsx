import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api";

const time = (value?: string | null) => value ? new Date(value).toLocaleString("en-IN", { timeZone: "Asia/Kolkata" }) : "Not recorded";

export function JourneyPage() {
  const [jobRef, setJobRef] = useState("JOB-2026-000047");
  const [submitted, setSubmitted] = useState(jobRef);
  const query = useQuery({ queryKey: ["journey", submitted], queryFn: () => api.journey(submitted), enabled: Boolean(submitted) });
  return <div>
    <h1 className="text-2xl font-semibold">Shipment journey</h1>
    <p className="mt-1 text-sm text-[#8fa5a1]">Road, rail, and ocean legs in one timeline. API timestamps stay UTC; this view renders IST.</p>
    <form className="mt-5 flex max-w-xl gap-2" onSubmit={(event) => { event.preventDefault(); setSubmitted(jobRef.trim()); }}>
      <input className="min-w-0 flex-1 rounded-md border bg-white/[.04] px-3 py-2 text-sm" value={jobRef} onChange={(event) => setJobRef(event.target.value)} aria-label="Job reference" placeholder="JOB-2026-000047" />
      <button className="rounded-md bg-indigo-600 px-3 py-2 text-sm font-semibold text-white" type="submit">Load journey</button>
    </form>
    {query.isLoading && <p className="mt-6 text-sm text-[#8fa5a1]">Loading Portline journey…</p>}
    {query.isError && <div className="mt-6 rounded-xl border border-red-400/25 bg-red-400/10 p-4 text-sm text-red-200"><b>Portline journey unavailable.</b><br />{(query.error as Error).message}<br /><span className="text-xs">Start with <code>scripts\dev-stack.ps1</code> and refresh.</span></div>}
    {query.data && <div className="mt-6 space-y-3">{query.data.legs.length === 0 && <p className="rounded-xl border border-dashed p-5 text-sm text-[#8fa5a1]">No legs returned for this job.</p>}{query.data.legs.map((leg) => <article key={leg.seq} className="rounded-xl border border-white/10 bg-white/[.04] p-4"><div className="flex flex-wrap items-center justify-between gap-2"><div><span className="rounded-full bg-indigo-400/10 px-2 py-1 text-xs font-semibold uppercase text-indigo-300">{leg.mode}</span><h2 className="mt-2 font-semibold">{leg.from_node} → {leg.to_node}</h2></div><span className="rounded-full bg-white/10 px-2 py-1 text-xs text-slate-300">{leg.status}</span></div><div className="mt-3 flex flex-wrap gap-3 text-xs text-[#8fa5a1]"><span>Source: <b className="text-slate-200">{leg.source_system}</b></span><span>Last event: <b className="text-slate-200">{time(leg.last_event_time || leg.actual_end || leg.actual_start)}</b></span></div></article>)}</div>}
  </div>;
}
