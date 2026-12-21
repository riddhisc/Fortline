import { PortlineLink } from "../components/PortlineLink";
import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type ImpactPreview } from "../api";
import { UsersPanel } from "../components/UsersPanel";

export function SettingsPage() {
  const queryClient = useQueryClient();
  const settings = useQuery({ queryKey: ["rules"], queryFn: api.settings });
  const portline = useQuery({ queryKey: ["settings-portline"], queryFn: api.portlineStatus });
  const [values, setValues] = useState<Record<string, string>>({});
  const [message, setMessage] = useState("");
  const [impact, setImpact] = useState<ImpactPreview | null>(null);

  useEffect(() => {
    if (settings.data) {
      setValues(Object.fromEntries(settings.data.map((row) => [row.key, row.value])));
    }
  }, [settings.data]);

  const save = useMutation({
    mutationFn: () => api.saveSettings(values),
    onSuccess: () => {
      setMessage("Saved. The change is in the audit log. Run a scan to apply it.");
      queryClient.invalidateQueries({ queryKey: ["rules"] });
    },
    onError: (error: Error) => setMessage(error.message),
  });

  const preview = useMutation({
    mutationFn: () => api.impactPreview(values),
    onSuccess: setImpact,
    onError: (error: Error) => setMessage(error.message),
  });

  return (
    <div className="mx-auto max-w-2xl">
      <h1 className="text-2xl font-semibold">Settings</h1>
      <p className="mt-1 text-sm text-muted">
        Adjust when MARITERA flags an issue. Preview the impact before you save.
      </p>
      <section className="mt-4 rounded-xl border border-accent/25 bg-panel p-4 text-fg"><div className="flex items-center justify-between"><div><p className="text-xs uppercase tracking-wide text-accent">Portline connection · <PortlineLink>Open Portline</PortlineLink></p><p className="mt-1 text-sm">{portline.data?.base_url || (portline.isError ? "Connection status unavailable" : "Loading connection...")}</p></div><span className="rounded-full bg-ink/10 px-2 py-1 text-xs">{portline.isLoading ? "Checking..." : portline.data?.reachable ? "Connected" : portline.isError ? "Unknown" : "Unreachable"}</span></div><div className="mt-3 grid gap-2 text-xs text-fg/80 sm:grid-cols-3"><span>API key<br /><b className="text-fg">{portline.data ? (portline.data.key_configured ? "Configured" : "Missing") : "n/a"}</b></span><span>Last sync<br /><b className="text-fg">{portline.data?.last_sync_at ? new Date(portline.data.last_sync_at).toLocaleString("en-IN", { timeZone: "Asia/Kolkata" }) : "None"}</b></span><span>Health<br /><b className="text-fg">{portline.data ? (portline.data.reachable ? "Passing" : "Unavailable") : "n/a"}</b></span></div>{portline.isError && <p className="mt-2 text-xs text-danger">{(portline.error as Error).message}</p>}{portline.data && !portline.data.reachable && <p className="mt-2 text-xs text-danger">{import.meta.env.DEV ? <>Portline unreachable. Start with <code>scripts\dev-stack.ps1</code>.</> : "Portline is not reachable from the Fortline server. Check PORTLINE_BASE_URL and PORTLINE_API_KEY on the API service."}</p>}</section>
      <UsersPanel />
      <form
        className="mt-4 space-y-4 rounded-xl border border-ink/10 bg-surface p-4"
        onSubmit={(event) => {
          event.preventDefault();
          save.mutate();
        }}
      >
        {(settings.data || []).map((row) => (
          <label key={row.key} className="block text-sm">
            <span className="font-medium">{row.key}</span>
            <span className="mt-0.5 block text-xs text-muted">{row.description}</span>
            <input
              className="mt-1 w-full rounded-md border px-2 py-1 font-mono text-sm"
              value={values[row.key] ?? ""}
              onChange={(event) => setValues({ ...values, [row.key]: event.target.value })}
              aria-label={row.key}
            />
          </label>
        ))}
        <div className="flex flex-wrap gap-2">
          <button className="rounded-md border px-3 py-2 text-sm font-semibold" type="button" onClick={() => preview.mutate()} disabled={preview.isPending}>
            {preview.isPending ? "Previewing..." : "Preview impact"}
          </button>
          <button className="rounded-md bg-indigo-600 px-3 py-2 text-sm font-semibold text-white" type="submit" disabled={save.isPending}>
            Save settings
          </button>
        </div>
        {message && <p className="text-sm text-fg/80">{message}</p>}
      </form>
      {impact && (
        <div className="mt-4 rounded-xl border border-ink/10 bg-surface p-4 text-sm">
          <h2 className="font-semibold">Impact preview</h2>
          <p className="mt-1 text-fg/80">
            Findings would move from {impact.before_total} to {impact.after_total} ({impact.delta_total >= 0 ? "+" : ""}
            {impact.delta_total}).
          </p>
          <ul className="mt-3 space-y-1">
            {impact.changes.map((row) => (
              <li key={row.rule_code} className="flex justify-between font-mono text-xs">
                <span>{row.rule_code}</span>
                <span>
                  {row.before} → {row.after} ({row.delta >= 0 ? "+" : ""}
                  {row.delta})
                </span>
              </li>
            ))}
            {impact.changes.length === 0 && <li className="text-muted">No rule counts would change.</li>}
          </ul>
        </div>
      )}
    </div>
  );
}
