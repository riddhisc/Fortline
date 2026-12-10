import { NavLink, Navigate, Route, Routes } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Activity, AlertTriangle, ArrowUpRight, Bot, Boxes, FileText, LayoutDashboard, PlugZap, Route as RouteIcon, Settings2, ShieldCheck } from "lucide-react";
import { api } from "./api";
import { ApprovalsPage } from "./pages/Approvals";
import { AskPage } from "./pages/Ask";
import { DashboardPage } from "./pages/Dashboard";
import { ExceptionsPage } from "./pages/Exceptions";
import { ImplementationPage } from "./pages/Implementation";
import { IntakePage } from "./pages/Intake";
import { IntegrationPage } from "./pages/Integration";
import { JourneyPage } from "./pages/Journey";
import { SettingsPage } from "./pages/Settings";
import { DocumentsPage } from "./pages/Documents";

const links = [
  ["/", "Overview", LayoutDashboard],
  ["/ask", "Ask Fortline", Bot],
  ["/exceptions", "Exception desk", AlertTriangle],
  ["/approvals", "Approvals", ShieldCheck],
  ["/documents", "Documents", FileText],
  ["/implementation", "Implementation", Boxes],
  ["/integrations", "Integrations", PlugZap],
  ["/journey", "Journey", RouteIcon],
  ["/settings", "Settings", Settings2],
  ["/intake", "Intake", Activity],
] as const;

export function App() {
  const health = useQuery({
    queryKey: ["server-health"],
    queryFn: api.health,
    retry: false,
    refetchIntervalInBackground: true,
    refetchInterval: (query) => (query.state.status === "error" ? 4000 : false),
  });
  const pending = useQuery({ queryKey: ["actions"], queryFn: api.actions, enabled: health.isSuccess });
  const pendingCount = (pending.data || []).filter((action) => action.status === "pending").length;

  return (
    <div className="fortline-shell flex min-h-screen">
      <aside className="fortline-sidebar hidden w-64 shrink-0 flex-col p-5 text-slate-200 md:flex">
        <div className="brand-lockup px-2">
          <span className="brand-mark"><span /></span>
          <span>
            <p className="text-lg font-semibold tracking-tight text-white">Fortline</p>
            <p className="text-[10px] uppercase tracking-[0.2em] text-[#8fa5a1]">Logistics intelligence</p>
          </span>
        </div>
        <div className="mt-10 px-2 text-[10px] font-semibold uppercase tracking-[0.2em] text-[#8fa5a1]">Workspace</div>
        <nav className="mt-3 flex flex-col gap-1" aria-label="Primary">
          {links.map(([to, label, Icon]) => (
            <NavLink
              key={to}
              to={to}
              end={to === "/"}
              className={({ isActive }) =>
                `fortline-nav-item rounded-xl px-3 py-2.5 text-sm ${isActive ? "is-active" : "text-slate-300"}`
              }
            >
              <Icon size={16} strokeWidth={1.8} />
              <span>{label}</span>
              {to === "/approvals" && pendingCount > 0 && <span className="ml-auto rounded-full bg-[#5de68f] px-1.5 text-[10px] font-bold text-[#0b1a18]">{pendingCount}</span>}
            </NavLink>
          ))}
        </nav>
        <div className="mt-auto rounded-2xl border border-white/10 bg-white/[0.04] p-4">
          <div className="flex items-center gap-2 text-xs font-semibold text-white"><span className="status-dot" /> System online</div>
          <p className="mt-2 text-xs leading-5 text-[#8fa5a1]">Your workspace is watching shipments, documents, and carrier signals.</p>
          <NavLink to="/integrations" className="mt-3 flex items-center gap-1 text-xs font-semibold text-[#5de68f]">Integration health <ArrowUpRight size={13} /></NavLink>
        </div>
      </aside>
      <div className="min-w-0 flex-1">
        <header className="fortline-topbar flex items-center justify-between px-4 py-3 md:px-8">
          <nav className="flex gap-3 overflow-auto text-sm md:hidden" aria-label="Primary mobile">
            {links.slice(0, 5).map(([to, label]) => (
              <NavLink key={to} to={to} className="whitespace-nowrap text-[#8fa5a1]">
                {label}
              </NavLink>
            ))}
          </nav>
          <div className="hidden items-center gap-3 md:flex"><span className="text-xs uppercase tracking-[0.18em] text-[#8fa5a1]">Import · export · control</span><span className="h-4 w-px bg-white/10" /><span className="text-sm font-medium text-slate-200">Operations workspace</span></div>
          <div className="flex items-center gap-3"><span className="hidden rounded-full border border-[#5de68f]/20 bg-[#5de68f]/10 px-2.5 py-1 text-[10px] font-semibold uppercase tracking-wider text-[#5de68f] sm:inline-flex">Demo data</span><span className="avatar">FA</span></div>
        </header>
        <main className="fortline-main p-4 md:p-8">
          {health.isLoading && (
            <p className="mb-4 rounded-md bg-amber-400/10 px-3 py-2 text-sm text-amber-100">Waking the server. This can take about 30 seconds.</p>
          )}
          {health.isError && (
            <div
              role="status"
              aria-live="polite"
              className="mb-4 flex flex-col gap-3 rounded-xl border border-amber-400/30 bg-amber-950/40 p-4 text-sm text-amber-100 md:flex-row md:items-center md:justify-between"
            >
              <div>
                <p className="font-semibold text-white">Fortline API is offline</p>
                <p className="mt-1 text-xs text-amber-200/90">
                  The web app cannot reach <code className="rounded bg-black/30 px-1 py-0.5">/health</code>. Start the local stack with{" "}
                  <code className="rounded bg-black/30 px-1.5 py-0.5">scripts/dev.ps1</code> (Windows) or{" "}
                  <code className="rounded bg-black/30 px-1.5 py-0.5">./scripts/dev.sh</code> (Linux/macOS). Retrying automatically every 4s.
                </p>
              </div>
              <button
                type="button"
                onClick={() => health.refetch()}
                disabled={health.isFetching}
                className="shrink-0 rounded-lg border border-amber-300/40 bg-amber-400/20 px-3 py-1.5 text-xs font-semibold text-white hover:bg-amber-400/30 disabled:opacity-50"
              >
                {health.isFetching ? "Retrying..." : "Retry now"}
              </button>
            </div>
          )}
          <Routes>
            <Route path="/" element={<DashboardPage />} />
            <Route path="/ask" element={<AskPage />} />
            <Route path="/exceptions" element={<ExceptionsPage />} />
            <Route path="/approvals" element={<ApprovalsPage />} />
            <Route path="/implementation" element={<ImplementationPage />} />
            <Route path="/integrations" element={<IntegrationPage />} />
            <Route path="/journey" element={<JourneyPage />} />
            <Route path="/integration" element={<Navigate to="/integrations" replace />} />
            <Route path="/settings" element={<SettingsPage />} />
            <Route path="/rules" element={<Navigate to="/settings" replace />} />
            <Route path="/intake" element={<IntakePage />} />
            <Route path="/documents" element={<DocumentsPage />} />
          </Routes>
        </main>
      </div>
    </div>
  );
}
