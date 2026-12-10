import { NavLink, Navigate, Route, Routes } from "react-router-dom";
import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Activity, AlertTriangle, ArrowUpRight, Bot, Boxes, FileText, LayoutDashboard, PlugZap, Route as RouteIcon, Moon, Settings2, ShieldCheck, Sun } from "lucide-react";
import { AUTH_REQUIRED_EVENT, api, logout, needsSignInUpfront } from "./api";
import { AccountMenu } from "./components/AccountMenu";
import { LoginPage } from "./pages/Login";
import { useTheme } from "./theme";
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
  const { theme, toggle } = useTheme();
  const queryClient = useQueryClient();
  const [authRequired, setAuthRequired] = useState(needsSignInUpfront);
  useEffect(() => {
    const open = () => setAuthRequired(true);
    window.addEventListener(AUTH_REQUIRED_EVENT, open);
    return () => window.removeEventListener(AUTH_REQUIRED_EVENT, open);
  }, []);
  const health = useQuery({
    queryKey: ["server-health"],
    queryFn: api.health,
    retry: false,
    refetchIntervalInBackground: true,
    refetchInterval: (query) => (query.state.status === "error" ? 4000 : false),
  });
  const pending = useQuery({ queryKey: ["actions"], queryFn: api.actions, enabled: health.isSuccess });
  const pendingCount = (pending.data || []).filter((action) => action.status === "pending").length;

  const themeToggle = (
    <button type="button" onClick={toggle} className="theme-toggle" aria-label={theme === "dark" ? "Switch to light theme" : "Switch to dark theme"} title={theme === "dark" ? "Switch to light theme" : "Switch to dark theme"}>{theme === "dark" ? <Sun size={15} /> : <Moon size={15} />}<span className="hidden sm:inline">{theme === "dark" ? "Light" : "Dark"}</span></button>
  );
  const afterLogin = () => { setAuthRequired(false); queryClient.clear(); };

  // Signed out: show only the sign-in page, with no sidebar, top bar or workspace content.
  if (authRequired) return <LoginPage onSuccess={afterLogin} />;

  return (
    <div className="fortline-shell flex min-h-screen">
      <aside className="fortline-sidebar hidden w-64 shrink-0 flex-col p-5 text-fg/90 md:flex">
        <div className="brand-lockup px-2">
          <span className="brand-mark"><span /></span>
          <span>
            <p className="text-lg font-semibold tracking-tight text-fg">Fortline</p>
            <p className="text-[10px] uppercase tracking-[0.2em] text-muted">Logistics intelligence</p>
          </span>
        </div>
        <div className="mt-10 px-2 text-[10px] font-semibold uppercase tracking-[0.2em] text-muted">Workspace</div>
        <nav className="mt-3 flex flex-col gap-1" aria-label="Primary">
          {links.map(([to, label, Icon]) => (
            <NavLink
              key={to}
              to={to}
              end={to === "/"}
              className={({ isActive }) =>
                `fortline-nav-item rounded-xl px-3 py-2.5 text-sm ${isActive ? "is-active" : "text-fg/80"}`
              }
            >
              <Icon size={16} strokeWidth={1.8} />
              <span>{label}</span>
              {to === "/approvals" && pendingCount > 0 && <span className="ml-auto rounded-full bg-accent-solid px-1.5 text-[10px] font-bold text-on-accent">{pendingCount}</span>}
            </NavLink>
          ))}
        </nav>
        <div className="mt-auto rounded-2xl border border-ink/10 bg-surface p-4">
          <div className="flex items-center gap-2 text-xs font-semibold text-fg"><span className={`status-dot${health.isSuccess ? "" : " is-starting"}`} /> {health.isSuccess ? "System online" : "Starting up…"}</div>
          <p className="mt-2 text-xs leading-5 text-muted">{health.isSuccess ? "Your workspace is watching shipments, documents, and carrier signals." : "Waking the server. This can take up to a minute."}</p>
          <NavLink to="/integrations" className="mt-3 flex items-center gap-1 text-xs font-semibold text-accent">Integration health <ArrowUpRight size={13} /></NavLink>
        </div>
      </aside>
      <div className="min-w-0 flex-1">
        <header className="fortline-topbar flex items-center justify-between px-4 py-3 md:px-8">
          <nav className="flex gap-3 overflow-auto text-sm md:hidden" aria-label="Primary mobile">
            {links.slice(0, 5).map(([to, label]) => (
              <NavLink key={to} to={to} className="whitespace-nowrap text-muted">
                {label}
              </NavLink>
            ))}
          </nav>
          <div className="hidden items-center gap-3 md:flex"><span className="text-xs uppercase tracking-[0.18em] text-muted">Import · export · control</span><span className="h-4 w-px bg-ink/10" /><span className="text-sm font-medium text-fg/90">Operations workspace</span></div>
          <div className="flex items-center gap-3"><span className="hidden rounded-full border border-accent/25 bg-accent/10 px-2.5 py-1 text-[10px] font-semibold uppercase tracking-wider text-accent sm:inline-flex">Demo data</span>{themeToggle}<button type="button" onClick={logout} className="theme-toggle" title="Sign out">Sign out</button><AccountMenu /></div>
        </header>
        <main className="fortline-main p-4 md:p-8">
          {health.isLoading && (
            <p className="mb-4 rounded-md bg-warn/10 px-3 py-2 text-sm text-warn">Waking the server. This can take about 30 seconds.</p>
          )}
          {health.isError && (
            <div
              role="status"
              aria-live="polite"
              className="mb-4 flex flex-col gap-3 rounded-xl border border-warn/30 bg-warn/10 p-4 text-sm text-warn md:flex-row md:items-center md:justify-between"
            >
              <div>
                <p className="font-semibold text-fg">{import.meta.env.DEV ? "Fortline API is offline" : "Waking up the Fortline server…"}</p>
                {import.meta.env.DEV ? (
                  <p className="mt-1 text-xs text-warn/90">
                    The web app cannot reach <code className="rounded bg-ink/10 px-1 py-0.5">/health</code>. Start the local stack with{" "}
                    <code className="rounded bg-ink/10 px-1.5 py-0.5">scripts/dev.ps1</code> (Windows) or{" "}
                    <code className="rounded bg-ink/10 px-1.5 py-0.5">./scripts/dev.sh</code> (Linux/macOS). Retrying automatically every 4s.
                  </p>
                ) : (
                  <p className="mt-1 text-xs text-warn/90">
                    The server sleeps when it has been idle and is starting now. This usually takes under a minute, and this page keeps retrying by itself every 4 seconds.
                  </p>
                )}
              </div>
              <button
                type="button"
                onClick={() => health.refetch()}
                disabled={health.isFetching}
                className="shrink-0 rounded-lg border border-warn/40 bg-warn/15 px-3 py-1.5 text-xs font-semibold text-fg hover:bg-warn/25 disabled:opacity-50"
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
