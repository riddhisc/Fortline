import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api";

const PORTLINE_WEB_URL = (import.meta.env.VITE_PORTLINE_WEB_URL || "https://portline-web.onrender.com").replace(/\/$/, "");

function PortlineLink({ children }: { children: string }) {
  return <a href={PORTLINE_WEB_URL} target="_blank" rel="noopener noreferrer" className="font-semibold text-accent underline-offset-2 hover:underline">{children} ↗</a>;
}

const time = (value?: string | null) => value ? new Date(value).toLocaleString("en-IN", { timeZone: "Asia/Kolkata" }) : "Not recorded";

export function JourneyPage() {
  const [jobRef, setJobRef] = useState("");
  const [submitted, setSubmitted] = useState("");
  // Offer the jobs Fortline already knows about instead of a hard-coded reference that may not exist.
  const known = useQuery({ queryKey: ["known-portline-jobs"], queryFn: api.knownPortlineJobs });
  const jobs = known.data ?? [];
  useEffect(() => {
    if (!submitted && jobs.length > 0) { setJobRef(jobs[0].job_ref); setSubmitted(jobs[0].job_ref); }
  }, [jobs, submitted]);
  const query = useQuery({ queryKey: ["journey", submitted], queryFn: () => api.journey(submitted), enabled: Boolean(submitted), retry: false });
  const notFound = query.isError && /not exist|not found/i.test((query.error as Error).message);
  return <div>
    <h1 className="text-2xl font-semibold">Shipment journey</h1>
    <p className="mt-1 text-sm text-muted">Road, rail and ocean legs in one timeline. Times are shown in IST.</p>
    <form className="mt-5 flex max-w-xl gap-2" onSubmit={(event) => { event.preventDefault(); setSubmitted(jobRef.trim()); }}>
      <input className="min-w-0 flex-1 rounded-md border bg-surface px-3 py-2 text-sm" list="known-jobs" value={jobRef} onChange={(event) => setJobRef(event.target.value)} aria-label="Job reference" placeholder="JOB-2026-000101" />
      <datalist id="known-jobs">{jobs.map((job) => <option key={job.job_ref} value={job.job_ref}>{job.container_no || ""}</option>)}</datalist>
      <button className="rounded-md bg-indigo-600 px-3 py-2 text-sm font-semibold text-white" type="submit">Load journey</button>
    </form>
    {known.isSuccess && jobs.length === 0 && !submitted && <p className="mt-6 rounded-xl border border-dashed p-5 text-sm text-muted">No Portline jobs have synced yet. Create one in <PortlineLink>Portline</PortlineLink> or run a scenario from Integrations, then enter its job reference above.</p>}
    {query.isLoading && <p className="mt-6 text-sm text-muted">Loading Portline journey…</p>}
    {notFound && <div className="mt-6 rounded-xl border border-ink/15 bg-surface p-4 text-sm"><b>No such job.</b><br />{(query.error as Error).message}<br /><span className="text-xs text-muted">Check the reference, pick one from the list, or create a job in <PortlineLink>Portline</PortlineLink>.</span></div>}
    {query.isError && !notFound && <div className="mt-6 rounded-xl border border-danger/25 bg-danger/10 p-4 text-sm text-danger"><b>Portline journey unavailable.</b><br />{(query.error as Error).message}<br /><span className="text-xs">{import.meta.env.DEV ? <>Start with <code>scripts\dev-stack.ps1</code> and refresh.</> : "Please try again in a moment."}</span></div>}
    {query.data && <div className="mt-6 space-y-3">{query.data.legs.length === 0 && <p className="rounded-xl border border-dashed p-5 text-sm text-muted">No legs returned for this job.</p>}{query.data.legs.map((leg) => <article key={leg.seq} className="rounded-xl border border-ink/10 bg-surface p-4"><div className="flex flex-wrap items-center justify-between gap-2"><div><span className="rounded-full bg-info/10 px-2 py-1 text-xs font-semibold uppercase text-info">{leg.mode}</span><h2 className="mt-2 font-semibold">{leg.from_node} → {leg.to_node}</h2></div><span className="rounded-full bg-ink/10 px-2 py-1 text-xs text-fg/80">{leg.status}</span></div><div className="mt-3 flex flex-wrap gap-3 text-xs text-muted"><span>Source: <b className="text-fg/90">{leg.source_system}</b></span><span>Last event: <b className="text-fg/90">{time(leg.last_event_time || leg.actual_end || leg.actual_start)}</b></span></div></article>)}</div>}
  </div>;
}
