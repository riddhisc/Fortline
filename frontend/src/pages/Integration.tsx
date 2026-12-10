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
          <p className="mt-1 text-sm text-[#8fa5a1]">
            Carrier sync status, retries, and a Break it toggle for the simulator.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={breakIt}
              onChange={(event) => toggle.mutate(event.target.checked)}
              aria-label="Break it"
            />
            Break it
          </label>
          <button className="rounded-md bg-indigo-600 px-3 py-2 text-sm font-semibold text-white" type="button" onClick={() => sync.mutate()} disabled={sync.isPending}>
            {sync.isPending ? "Syncing…" : "Run sync"}
          </button>
        </div>
      </div>
      <p className="mt-2 text-xs text-[#8fa5a1]">Mode: {mode.data?.mode || "…"}</p>
      <div className="mt-4 rounded-xl border border-[#5de68f]/20 bg-[#102b27] p-4 text-white">
        <div className="flex flex-wrap items-center justify-between gap-3"><div><p className="text-xs uppercase tracking-[.16em] text-[#5de68f]">Parent system</p><h2 className="mt-1 text-lg font-semibold">Portline</h2></div><span className={`rounded-full px-2 py-1 text-xs ${portline.data?.reachable ? "bg-[#5de68f]/15 text-[#5de68f]" : "bg-red-400/15 text-red-200"}`}>{portline.isLoading ? "Checking…" : portline.data?.reachable ? "Connected" : "Unreachable"}</span></div>
        <div className="mt-3 grid gap-3 text-xs text-slate-300 sm:grid-cols-4"><span>Contract<br /><b className="text-white">{String(portline.data?.contract_version?.schema_version || "—")}</b></span><span>Key<br /><b className="text-white">{portline.data?.key_configured ? "Configured" : "Missing"}</b></span><span>Dead letters<br /><b className="text-white">{portline.data?.dead_letter_count ?? "—"}</b></span><span>Circuit<br /><b className="text-white">{portline.data?.circuit_breaker || "—"}</b></span></div>
        {portline.data?.error && <p className="mt-3 text-xs text-red-200">{portline.data.error}</p>}
      </div>
      <div className="mt-4 rounded-xl border border-white/10 bg-white/[.04] p-4"><p className="text-xs font-semibold uppercase tracking-wide text-[#8fa5a1]">Admin tools</p><h2 className="mt-1 font-semibold">Run scenario</h2><div className="mt-3 flex flex-wrap gap-2">{["happy-export", "late-truck", "import-pickup", "customs-hold"].map((name) => <button key={name} className="rounded-md border px-3 py-2 text-xs font-semibold" disabled={scenario.isPending || !portline.data?.reachable} onClick={() => scenario.mutate(name)}>{name}</button>)}</div>{!portline.data?.reachable && <p className="mt-3 text-xs text-red-300">Portline unreachable. Start with <code>scripts\dev-stack.ps1</code>.</p>}{scenario.isError && <p className="mt-3 text-xs text-red-300">{(scenario.error as Error).message}</p>}</div>
      <div className="mt-4 rounded-xl border border-amber-400/25 bg-amber-400/10 p-4"><p className="text-xs font-semibold uppercase tracking-wide text-amber-300">Test tool</p><p className="mt-1 text-sm text-amber-100">Use <code>python tools/fault_injector.py --help</code> to send wrong-key, expired, malformed, missing-field, and unknown-schema webhook cases. Secrets are read from .env and never displayed.</p></div>
      <div className="mt-4 grid gap-3 sm:grid-cols-3">
        <Card label="Last success" value={data?.last_success_at ? new Date(data.last_success_at).toLocaleString() : "None yet"} />
        <Card label="Recent successes" value={String(data?.recent_successes ?? "—")} />
        <Card label="Recent failures" value={String(data?.recent_failures ?? "—")} />
      </div>
      {sync.isError && <p className="mt-3 text-sm text-red-300">{(sync.error as Error).message}</p>}
      <div className="mt-4 overflow-auto rounded-xl border border-white/10 bg-white/[.04]">
        <table className="w-full text-left text-sm">
          <thead className="bg-white/[.04] text-xs uppercase text-[#8fa5a1]">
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
              <tr key={run.id} className="border-t border-white/[.06]">
                <td className="px-3 py-2 font-mono text-xs">{run.shipment_reference}</td>
                <td className="px-3 py-2 tabular-nums">{run.attempt_no}</td>
                <td className="px-3 py-2 tabular-nums">{run.retry_count}</td>
                <td className="px-3 py-2">{run.status}</td>
                <td className="px-3 py-2 tabular-nums">{run.duration_ms} ms</td>
                <td className="px-3 py-2 text-xs text-[#8fa5a1]">{run.error_message}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {data && data.runs.length === 0 && <p className="p-4 text-sm text-[#8fa5a1]">No sync attempts yet. Load demo data, then sync.</p>}
      </div>
    </div>
  );
}

function Card({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-xl border border-white/10 bg-white/[.04] p-4">
      <p className="text-xs uppercase tracking-wide text-[#8fa5a1]">{label}</p>
      <p className="mt-1 text-lg font-semibold tabular-nums">{value}</p>
    </div>
  );
}
