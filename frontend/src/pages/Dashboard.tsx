import { useQuery } from "@tanstack/react-query";
import { ArrowUpRight, CheckCircle2, CircleAlert, FileText, MoveRight, ShipWheel, Sparkles } from "lucide-react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Link } from "react-router-dom";
import { api } from "../api";

export function DashboardPage() {
  const summary = useQuery({ queryKey: ["dashboard"], queryFn: api.dashboard });
  const data = summary.data;

  return (
    <div className="mx-auto max-w-[1500px]">
      <section className="fortline-hero p-6 md:p-10">
        <div className="relative z-10 grid gap-10 lg:grid-cols-[1.15fr_.85fr] lg:items-end">
          <div>
            <div className="fortline-kicker flex items-center gap-2"><span className="status-dot" /> Fortline operations / live workspace</div>
            <h1 className="fortline-display mt-6 max-w-3xl text-white">Keep every shipment<br /><em>in motion.</em></h1>
            <p className="mt-6 max-w-xl text-base leading-7 text-slate-300 md:text-lg">One operating view for import, export, documents, and the signals that move cargo from port to customer.</p>
            <div className="mt-8 flex flex-wrap gap-3">
              <Link to="/exceptions" className="inline-flex items-center gap-2 rounded-xl bg-[#5de68f] px-4 py-3 text-sm font-bold text-[#0a1817] transition hover:bg-[#7af0a4]">Open exception desk <ArrowUpRight size={16} /></Link>
              <Link to="/documents" className="inline-flex items-center gap-2 rounded-xl border border-white/15 bg-white/[.04] px-4 py-3 text-sm font-semibold text-white transition hover:bg-white/[.08]">Browse documents <FileText size={16} /></Link>
            </div>
          </div>
          <div className="fortline-terminal route-visual relative z-10 p-4 md:p-5">
            <div className="mb-3 flex items-center justify-between text-[10px] uppercase tracking-[.18em] text-[#8fa5a1]"><span>Live routes / 06 vessels</span><span className="text-[#5de68f]">tracking</span></div>
            <div className="route-board" aria-label="Animated shipment routes between ports">
              <div className="route-line route-line-a" /><div className="route-line route-line-b" /><div className="route-line route-line-c" />
              <span className="port-node port-node-a"><i /> Nhava Sheva</span><span className="port-node port-node-b"><i /> Rotterdam</span><span className="port-node port-node-c"><i /> Singapore</span>
              <span className="ship ship-a" role="img" aria-label="Vessel in transit">🚢</span><span className="ship ship-b" role="img" aria-label="Vessel in transit">🚢</span><span className="ship ship-c" role="img" aria-label="Vessel in transit">🚢</span>
            </div>
            <div className="mt-4 grid grid-cols-3 gap-2 text-[10px] uppercase tracking-wider text-[#8fa5a1]"><span><b className="text-white">03</b> ocean</span><span><b className="text-white">02</b> rail</span><span><b className="text-white">01</b> road</span></div>
          </div>
        </div>
      </section>

      <section className="route-story mt-5 grid gap-4 md:grid-cols-[1.1fr_.9fr]">
        <div className="signal-card p-5 md:p-7"><p className="fortline-kicker">The movement layer</p><h2 className="mt-3 max-w-xl text-2xl font-semibold tracking-tight text-white md:text-3xl">From origin port to final mile, see the journey as it happens.</h2><p className="mt-4 max-w-2xl text-sm leading-6 text-[#8fa5a1]">Fortline brings shipments, vessels, carriers, paperwork, and exceptions into one moving picture—so your team can act before a delay becomes a customer problem.</p></div>
        <div className="signal-card grid grid-cols-3 divide-x divide-white/[.08] p-5"><div className="pr-3"><p className="text-2xl font-semibold text-[#5de68f]">01</p><p className="mt-2 text-xs leading-5 text-[#8fa5a1]">Origin &amp; booking</p></div><div className="px-3"><p className="text-2xl font-semibold text-[#5de68f]">02</p><p className="mt-2 text-xs leading-5 text-[#8fa5a1]">In transit</p></div><div className="pl-3"><p className="text-2xl font-semibold text-[#5de68f]">03</p><p className="mt-2 text-xs leading-5 text-[#8fa5a1]">Delivered</p></div></div>
      </section>

      {summary.isLoading && <p className="mt-6 text-sm text-[#8fa5a1]">Loading the operating picture…</p>}
      {summary.isError && <p className="mt-6 rounded-xl border border-red-400/20 bg-red-400/10 p-4 text-sm text-red-200">{(summary.error as Error).message}</p>}
      {data && <>
        <div className="mt-6 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <Metric icon={<CircleAlert size={17} />} label="Open exceptions" value={String(data.kpis.open_exceptions)} tone="mint" />
          <Metric icon={<Sparkles size={17} />} label="High severity" value={String(data.kpis.high_severity)} />
          <Metric icon={<ShipWheel size={17} />} label="Shipments watched" value={String(data.kpis.shipments)} />
          <Metric icon={<CheckCircle2 size={17} />} label="Sync failures" value={String(data.kpis.sync_failures)} />
        </div>
        <div className="mt-6 grid gap-5 xl:grid-cols-[1.15fr_.85fr]">
          <section className="signal-card p-5 md:p-6">
            <div className="flex items-start justify-between"><div><p className="fortline-kicker">Exception intelligence</p><h2 className="mt-2 text-xl font-semibold tracking-tight text-white">What needs attention</h2></div><Link to="/exceptions" className="text-[#8fa5a1] transition hover:text-[#5de68f]"><ArrowUpRight size={18} /></Link></div>
            <div className="signal-grid mt-6 h-64 rounded-xl p-2"><ResponsiveContainer width="100%" height="100%"><BarChart data={data.exceptions_by_rule}><CartesianGrid stroke="rgba(255,255,255,.08)" vertical={false} /><XAxis dataKey="rule_code" hide /><YAxis allowDecimals={false} stroke="#718887" axisLine={false} tickLine={false} /><Tooltip contentStyle={{ background: "#102320", border: "1px solid rgba(255,255,255,.12)", borderRadius: 12, color: "#e8efed" }} /><Bar dataKey="count" fill="#5de68f" radius={[5, 5, 0, 0]} /></BarChart></ResponsiveContainer></div>
            <div className="mt-4 grid gap-2 sm:grid-cols-2">{data.exceptions_by_rule.map((row) => <div key={row.rule_code} className="flex items-center justify-between border-b border-white/[.07] py-2 text-xs"><span className="text-[#8fa5a1]">{row.rule_code}</span><span className="font-semibold text-white">{row.count}</span></div>)}</div>
          </section>
          <section className="signal-card p-5 md:p-6">
            <div className="flex items-start justify-between"><div><p className="fortline-kicker">Network pulse</p><h2 className="mt-2 text-xl font-semibold tracking-tight text-white">Delays by port</h2></div><span className="rounded-full border border-white/10 px-2 py-1 text-[10px] uppercase tracking-wider text-[#8fa5a1]">Live</span></div>
            <div className="mt-6 h-64"><ResponsiveContainer width="100%" height="100%"><BarChart data={data.delays_by_port} layout="vertical"><CartesianGrid stroke="rgba(255,255,255,.08)" horizontal={false} /><XAxis type="number" allowDecimals={false} stroke="#718887" axisLine={false} tickLine={false} /><YAxis type="category" dataKey="port" width={60} stroke="#a8bfba" axisLine={false} tickLine={false} /><Tooltip contentStyle={{ background: "#102320", border: "1px solid rgba(255,255,255,.12)", borderRadius: 12, color: "#e8efed" }} /><Bar dataKey="late_count" fill="#f2b61b" radius={[0, 5, 5, 0]} name="Late" /></BarChart></ResponsiveContainer></div>
            <div className="mt-3 rounded-xl border border-white/[.07] bg-white/[.025] p-3 text-xs text-[#8fa5a1]"><span className="text-[#5de68f]">→</span> Use the exception desk to move from signal to action.</div>
          </section>
        </div>
        <section className="signal-card mt-5 p-5 md:p-6">
          <div className="flex flex-wrap items-end justify-between gap-3"><div><p className="fortline-kicker">Activity feed</p><h2 className="mt-2 text-xl font-semibold tracking-tight text-white">Recent movement</h2></div><Link to="/ask" className="inline-flex items-center gap-1 text-xs font-semibold text-[#5de68f]">Ask Fortline <MoveRight size={14} /></Link></div>
          <div className="mt-4 grid gap-1 md:grid-cols-3">{data.recent_activity.map((row) => <div key={`${row.timestamp}-${row.event_type}`} className="rounded-xl border border-white/[.06] px-3 py-3"><div className="flex items-center gap-2 text-xs text-white"><span className="h-1.5 w-1.5 rounded-full bg-[#5de68f]" />{row.event_type}</div><p className="mt-2 text-[11px] text-[#8fa5a1]">{row.actor} · {new Date(row.timestamp).toLocaleString()}</p></div>)}{data.recent_activity.length === 0 && <p className="text-sm text-[#8fa5a1]">No activity yet.</p>}</div>
        </section>
      </>}
    </div>
  );
}

function Metric({ icon, label, value, tone }: { icon: React.ReactNode; label: string; value: string; tone?: "mint" }) {
  return <div className="signal-card p-4"><div className={`flex items-center gap-2 text-xs ${tone === "mint" ? "text-[#5de68f]" : "text-[#8fa5a1]"}`}>{icon}<span className="uppercase tracking-[.12em]">{label}</span></div><p className="mt-3 text-3xl font-semibold tracking-tight text-white">{value}</p></div>;
}
