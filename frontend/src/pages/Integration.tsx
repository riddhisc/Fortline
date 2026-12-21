import { PortlineLink } from "../components/PortlineLink";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api";

export function IntegrationPage() {
  const queryClient = useQueryClient();
  const health = useQuery({ queryKey: ["health-runs"], queryFn: api.healthRuns });
  const portline = useQuery({ queryKey: ["portline-status"], queryFn: api.portlineStatus });
  const mode = useQuery({ queryKey: ["integration-mode"], queryFn: api.getMode });
  const sync = useMutation({
    mutationFn: () => api.sync(),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["health-runs"] }),
  });
  const toggle = useMutation({
    mutationFn: (breakIt: boolean) => api.setMode({ break_it: breakIt, mode: breakIt ? "error" : "ok" }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["integration-mode"] });
      queryClient.invalidateQueries({ queryKey: ["health-runs"] });
    },
  });
  const scenario = useMutation({
    mutationFn: (name: string) => api.runScenario(name),
    onSuccess: (result) => window.alert(`Created ${result.scenario}: ${result.job_ref}`),
  });
  const data = health.data;
  const breakIt = mode.data?.break_it ?? false;

  return (
    <div>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold">Integration health</h1>
          <p className="mt-1 text-sm text-muted">
            Carrier sync status and retries.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          {import.meta.env.DEV && (
            <label className="flex items-center gap-2 text-sm">
              <input
                type="checkbox"
                checked={breakIt}
                onChange={(event) => toggle.mutate(event.target.checked)}
                aria-label="Break it"
              />
              Break it
            </label>
          )}
          <button className="rounded-md bg-indigo-600 px-3 py-2 text-sm font-semibold text-white" type="button" onClick={() => sync.mutate()} disabled={sync.isPending}>
            {sync.isPending ? "Syncing..." : "Run sync"}
          </button>
        </div>
      </div>
      {import.meta.env.DEV && <p className="mt-2 text-xs text-muted">Mode: {mode.data?.mode || "..."}</p>}
      <div className="mt-4 rounded-xl border border-accent/25 bg-panel p-4 text-fg">
        <div className="flex flex-wrap items-center justify-between gap-3"><div><p className="text-xs uppercase tracking-[.16em] text-accent">Parent system</p><h2 className="mt-1 text-lg font-semibold">Portline</h2><p className="mt-1 text-xs"><PortlineLink>Open Portline</PortlineLink></p></div><span className={`rounded-full px-2 py-1 text-xs ${portline.data?.reachable ? "bg-accent/15 text-accent" : "bg-danger/15 text-danger"}`}>{portline.isLoading ? "Checking..." : portline.data?.reachable ? "Connected" : portline.isError ? "Unknown" : "Unreachable"}</span></div>
        <div className="mt-3 grid gap-3 text-xs text-fg/80 sm:grid-cols-4"><span>API version<br /><b className="text-fg">{String(portline.data?.contract_version?.schema_version || "n/a")}</b></span><span>API key<br /><b className="text-fg">{portline.data ? (portline.data.key_configured ? "Configured" : "Missing") : "n/a"}</b></span><span>Failed after retries<br /><b className="text-fg">{portline.data?.dead_letter_count ?? "n/a"}</b></span><span>Connection guard<br /><b className="text-fg">{portline.data?.circuit_breaker || "n/a"}</b></span></div>
        {portline.data?.error && <p className="mt-3 text-xs text-danger">{portline.data.error}</p>}
      </div>
      <div className="mt-4 rounded-xl border border-ink/10 bg-surface p-4"><p className="text-xs font-semibold uppercase tracking-wide text-muted">Admin tools</p><h2 className="mt-1 font-semibold">Run scenario</h2><div className="mt-3 flex flex-wrap gap-2">{["happy-export", "late-truck", "import-pickup", "customs-hold"].map((name) => <button key={name} className="rounded-md border px-3 py-2 text-xs font-semibold" disabled={scenario.isPending || !portline.data?.reachable} onClick={() => scenario.mutate(name)}>{name}</button>)}</div><p className="mt-3 text-xs text-muted">Scenarios create demo jobs in Portline for you. To create or inspect a job yourself, <PortlineLink>open Portline</PortlineLink>.</p>{portline.isError && <p className="mt-3 text-xs text-danger">{(portline.error as Error).message}</p>}{portline.data && !portline.data.reachable && <p className="mt-3 text-xs text-danger">{import.meta.env.DEV ? <>Portline unreachable. Start with <code>scripts\dev-stack.ps1</code>.</> : "Portline is not reachable from the MARITERA server. Check PORTLINE_BASE_URL and PORTLINE_API_KEY on the API service."}</p>}{scenario.isError && <p className="mt-3 text-xs text-danger">{(scenario.error as Error).message}</p>}</div>
      {import.meta.env.DEV && <div className="mt-4 rounded-xl border border-warn/30 bg-warn/10 p-4"><p className="text-xs font-semibold uppercase tracking-wide text-warn">Test tool</p><p className="mt-1 text-sm text-warn">Use <code>python tools/fault_injector.py --help</code> to send wrong-key, expired, malformed, missing-field, and unknown-schema webhook cases. Secrets are read from .env and never displayed.</p></div>}
      <div className="mt-4 grid gap-3 sm:grid-cols-3">
        <Card label="Last success" value={data?.last_success_at ? new Date(data.last_success_at).toLocaleString() : "None yet"} />
        <Card label="Recent successes" value={String(data?.recent_successes ?? "n/a")} />
        <Card label="Recent failures" value={String(data?.recent_failures ?? "n/a")} />
      </div>
      {sync.isError && <p className="mt-3 text-sm text-danger">{(sync.error as Error).message}</p>}
      <div className="mt-4 overflow-auto rounded-xl border border-ink/10 bg-surface">
        <table className="w-full text-left text-sm">
          <thead className="bg-surface text-xs uppercase text-muted">
            <tr>
              <th className="px-3 py-2">Shipment</th>
              <th className="px-3 py-2">Attempt</th>
              <th className="px-3 py-2">Retries</th>
              <th className="px-3 py-2">Status</th>
              <th className="px-3 py-2">Duration</th>
              <th className="px-3 py-2">Error</th>
            </tr>
          </thead>
          <tbody>
            {(data?.runs || []).map((run) => (
              <tr key={run.id} className="border-t border-ink/[.07]">
                <td className="px-3 py-2 font-mono text-xs">{run.shipment_reference}</td>
                <td className="px-3 py-2 tabular-nums">{run.attempt_no}</td>
                <td className="px-3 py-2 tabular-nums">{run.retry_count}</td>
                <td className="px-3 py-2">{run.status}</td>
                <td className="px-3 py-2 tabular-nums">{run.duration_ms} ms</td>
                <td className="px-3 py-2 text-xs text-muted">{run.error_message}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {data && data.runs.length === 0 && <p className="p-4 text-sm text-muted">No sync attempts yet. Load demo data, then sync.</p>}
      </div>
    </div>
  );
}

function Card({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-xl border border-ink/10 bg-surface p-4">
      <p className="text-xs uppercase tracking-wide text-muted">{label}</p>
      <p className="mt-1 text-lg font-semibold tabular-nums">{value}</p>
    </div>
  );
}
