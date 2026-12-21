import { useQuery } from "@tanstack/react-query";
import { ArrowUpRight, CheckCircle2, CircleAlert, FileText, MoveRight, ShipWheel, Sparkles } from "lucide-react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Link } from "react-router-dom";
import { api } from "../api";
import { chartColors, useTheme } from "../theme";

export function DashboardPage() {
  const summary = useQuery({ queryKey: ["dashboard"], queryFn: api.dashboard });
  const data = summary.data;
  const { theme } = useTheme();
  const cc = chartColors(theme);

  return (
    <div className="mx-auto max-w-[1500px]">
      <section className="fortline-hero p-6 md:p-10">
        <div className="relative z-10 grid gap-10 lg:grid-cols-[1.15fr_.85fr] lg:items-end">
          <div>
            <div className="fortline-kicker flex items-center gap-2"><span className="status-dot" /> MARITERA operations / live workspace</div>
            <h1 className="fortline-display mt-6 max-w-3xl text-fg">Keep every shipment<br /><em>in motion.</em></h1>
            <p className="mt-6 max-w-xl text-base leading-7 text-fg/80 md:text-lg">One place to follow your imports, exports and documents, along with the updates that move cargo from port to customer.</p>
            <div className="mt-8 flex flex-wrap gap-3">
              <Link to="/exceptions" className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-4 py-3 text-sm font-bold text-white transition hover:brightness-110">Open exception desk <ArrowUpRight size={16} /></Link>
              <Link to="/documents" className="inline-flex items-center gap-2 rounded-xl border border-ink/15 bg-surface px-4 py-3 text-sm font-semibold text-fg transition hover:bg-ink/[.07]">Browse documents <FileText size={16} /></Link>
            </div>
          </div>
          <div className="fortline-terminal route-visual relative z-10 p-4 md:p-5">
            <div className="mb-3 flex items-center justify-between text-[10px] uppercase tracking-[.18em] text-muted"><span>Live routes / 06 vessels</span><span className="text-accent">tracking</span></div>
            <div className="route-board" aria-label="Animated shipment routes between ports">
              <div className="route-line route-line-a" /><div className="route-line route-line-b" /><div className="route-line route-line-c" />
              <span className="port-node port-node-a"><i /> Nhava Sheva</span><span className="port-node port-node-b"><i /> Rotterdam</span><span className="port-node port-node-c"><i /> Singapore</span>
              <span className="ship ship-a" role="img" aria-label="Vessel in transit">🚢</span><span className="ship ship-b" role="img" aria-label="Vessel in transit">🚢</span><span className="ship ship-c" role="img" aria-label="Vessel in transit">🚢</span>
            </div>
            <div className="mt-4 grid grid-cols-3 gap-2 text-[10px] uppercase tracking-wider text-muted"><span><b className="text-fg">03</b> ocean</span><span><b className="text-fg">02</b> rail</span><span><b className="text-fg">01</b> road</span></div>
          </div>
        </div>
      </section>

      <section className="route-story mt-5 grid gap-4 md:grid-cols-[1.1fr_.9fr]">
          <div className="signal-card p-5 md:p-7"><p className="fortline-kicker">How it works</p><h2 className="mt-3 max-w-xl text-2xl font-semibold tracking-tight text-fg md:text-3xl">Follow every shipment from the origin port to the final mile.</h2><p className="mt-4 max-w-2xl text-sm leading-6 text-muted">MARITERA keeps your shipments, vessels, carriers, paperwork and problems in one place, so your team can step in before a delay reaches the customer.</p></div>
        <div className="signal-card grid grid-cols-3 divide-x divide-ink/[.08] p-5"><div className="pr-3"><p className="text-2xl font-semibold text-accent">01</p><p className="mt-2 text-xs leading-5 text-muted">Origin &amp; booking</p><p className="mt-1 text-[11px] leading-4 text-muted/80">Booked and waiting at the origin port</p></div><div className="px-3"><p className="text-2xl font-semibold text-accent">02</p><p className="mt-2 text-xs leading-5 text-muted">In transit</p><p className="mt-1 text-[11px] leading-4 text-muted/80">On its way by sea, rail or road</p></div><div className="pl-3"><p className="text-2xl font-semibold text-accent">03</p><p className="mt-2 text-xs leading-5 text-muted">Delivered</p><p className="mt-1 text-[11px] leading-4 text-muted/80">Handed over to the customer</p></div></div>
      </section>

      {summary.isLoading && <p className="mt-6 text-sm text-muted">Loading your dashboard...</p>}
      {summary.isError && <p className="mt-6 rounded-xl border border-danger/25 bg-danger/10 p-4 text-sm text-danger">{(summary.error as Error).message}</p>}
      {data && <>
        <div className="mt-6 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <Metric icon={<CircleAlert size={17} />} label="Open exceptions" value={String(data.kpis.open_exceptions)} tone="mint" />
          <Metric icon={<Sparkles size={17} />} label="High severity" value={String(data.kpis.high_severity)} />
          <Metric icon={<ShipWheel size={17} />} label="Shipments watched" value={String(data.kpis.shipments)} />
          <Metric icon={<CheckCircle2 size={17} />} label="Sync failures" value={String(data.kpis.sync_failures)} />
        </div>
        <div className="mt-6 grid gap-5 xl:grid-cols-[1.15fr_.85fr]">
          <section className="signal-card p-5 md:p-6">
            <div className="flex items-start justify-between"><div><p className="fortline-kicker">Open issues</p><h2 className="mt-2 text-xl font-semibold tracking-tight text-fg">What needs attention</h2></div><Link to="/exceptions" className="text-muted transition hover:text-accent"><ArrowUpRight size={18} /></Link></div>
            <div className="signal-grid mt-6 h-64 rounded-xl p-2"><ResponsiveContainer width="100%" height="100%"><BarChart data={data.exceptions_by_rule}><CartesianGrid stroke={cc.grid} vertical={false} /><XAxis dataKey="rule_code" hide /><YAxis allowDecimals={false} stroke={cc.tick} axisLine={false} tickLine={false} /><Tooltip contentStyle={{ background: cc.tipBg, border: `1px solid ${cc.tipBorder}`, borderRadius: 12, color: cc.tipText }} /><Bar dataKey="count" fill={cc.bar} radius={[5, 5, 0, 0]} /></BarChart></ResponsiveContainer></div>
            <div className="mt-4 grid gap-2 sm:grid-cols-2">{data.exceptions_by_rule.map((row) => <div key={row.rule_code} className="flex items-center justify-between border-b border-ink/[.08] py-2 text-xs"><span className="text-muted">{row.rule_code}</span><span className="font-semibold text-fg">{row.count}</span></div>)}</div>
          </section>
          <section className="signal-card p-5 md:p-6">
            <div className="flex items-start justify-between"><div><p className="fortline-kicker">Port by port</p><h2 className="mt-2 text-xl font-semibold tracking-tight text-fg">Delays by port</h2></div><span className="rounded-full border border-ink/10 px-2 py-1 text-[10px] uppercase tracking-wider text-muted">Live</span></div>
            <div className="mt-6 h-64"><ResponsiveContainer width="100%" height="100%"><BarChart data={data.delays_by_port} layout="vertical"><CartesianGrid stroke={cc.grid} horizontal={false} /><XAxis type="number" allowDecimals={false} stroke={cc.tick} axisLine={false} tickLine={false} /><YAxis type="category" dataKey="port" width={60} stroke={cc.tickStrong} axisLine={false} tickLine={false} /><Tooltip contentStyle={{ background: cc.tipBg, border: `1px solid ${cc.tipBorder}`, borderRadius: 12, color: cc.tipText }} /><Bar dataKey="late_count" fill={cc.warn} radius={[0, 5, 5, 0]} name="Late" /></BarChart></ResponsiveContainer></div>
            <div className="mt-3 rounded-xl border border-ink/[.08] bg-ink/[.03] p-3 text-xs text-muted"><span className="text-accent">→</span> Open the exception desk to work through these.</div>
          </section>
        </div>
        <section className="signal-card mt-5 p-5 md:p-6">
          <div className="flex flex-wrap items-end justify-between gap-3"><div><p className="fortline-kicker">Latest activity</p><h2 className="mt-2 text-xl font-semibold tracking-tight text-fg">Recent movement</h2></div><Link to="/ask" className="inline-flex items-center gap-1 text-xs font-semibold text-accent">Ask MARITERA <MoveRight size={14} /></Link></div>
          <div className="mt-4 grid gap-1 md:grid-cols-3">{data.recent_activity.map((row) => <div key={`${row.timestamp}-${row.event_type}`} className="rounded-xl border border-ink/[.07] px-3 py-3"><div className="flex items-center gap-2 text-xs text-fg"><span className="h-1.5 w-1.5 rounded-full bg-accent-solid" />{row.event_type}</div><p className="mt-2 text-[11px] text-muted">{row.actor} · {new Date(row.timestamp).toLocaleString()}</p></div>)}{data.recent_activity.length === 0 && <p className="text-sm text-muted">No activity yet.</p>}</div>
        </section>
      </>}
    </div>
  );
}

function Metric({ icon, label, value, tone }: { icon: React.ReactNode; label: string; value: string; tone?: "mint" }) {
  return <div className="signal-card p-4"><div className={`flex items-center gap-2 text-xs ${tone === "mint" ? "text-accent" : "text-muted"}`}>{icon}<span className="uppercase tracking-[.12em]">{label}</span></div><p className="mt-3 text-3xl font-semibold tracking-tight text-fg">{value}</p></div>;
}
