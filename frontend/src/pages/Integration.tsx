import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api";

export function IntegrationPage() {
  const queryClient = useQueryClient();
  const health = useQuery({ queryKey: ["health-runs"], queryFn: api.healthRuns });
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
  const data = health.data;
  const breakIt = mode.data?.break_it ?? false;

  return (
    <div>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold">Integration health</h1>
          <p className="mt-1 text-sm text-slate-500">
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
      <p className="mt-2 text-xs text-slate-500">Mode: {mode.data?.mode || "…"}</p>
      <div className="mt-4 grid gap-3 sm:grid-cols-3">
        <Card label="Last success" value={data?.last_success_at ? new Date(data.last_success_at).toLocaleString() : "None yet"} />
        <Card label="Recent successes" value={String(data?.recent_successes ?? "—")} />
        <Card label="Recent failures" value={String(data?.recent_failures ?? "—")} />
      </div>
      {sync.isError && <p className="mt-3 text-sm text-red-700">{(sync.error as Error).message}</p>}
      <div className="mt-4 overflow-auto rounded-xl border border-slate-200 bg-white">
        <table className="w-full text-left text-sm">
          <thead className="bg-slate-50 text-xs uppercase text-slate-500">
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
              <tr key={run.id} className="border-t border-slate-100">
                <td className="px-3 py-2 font-mono text-xs">{run.shipment_reference}</td>
                <td className="px-3 py-2 tabular-nums">{run.attempt_no}</td>
                <td className="px-3 py-2 tabular-nums">{run.retry_count}</td>
                <td className="px-3 py-2">{run.status}</td>
                <td className="px-3 py-2 tabular-nums">{run.duration_ms} ms</td>
                <td className="px-3 py-2 text-xs text-slate-500">{run.error_message}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {data && data.runs.length === 0 && <p className="p-4 text-sm text-slate-500">No sync attempts yet. Load demo data, then sync.</p>}
      </div>
    </div>
  );
}

function Card({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4">
      <p className="text-xs uppercase tracking-wide text-slate-500">{label}</p>
      <p className="mt-1 text-lg font-semibold tabular-nums">{value}</p>
    </div>
  );
}
