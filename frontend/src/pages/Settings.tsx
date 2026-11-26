import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type ImpactPreview } from "../api";

export function SettingsPage() {
  const queryClient = useQueryClient();
  const settings = useQuery({ queryKey: ["rules"], queryFn: api.settings });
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
      <p className="mt-1 text-sm text-slate-500">
        Per-rule thresholds with validation. Preview impact before saving.
      </p>
      <form
        className="mt-4 space-y-4 rounded-xl border border-slate-200 bg-white p-4"
        onSubmit={(event) => {
          event.preventDefault();
          save.mutate();
        }}
      >
        {(settings.data || []).map((row) => (
          <label key={row.key} className="block text-sm">
            <span className="font-medium">{row.key}</span>
            <span className="mt-0.5 block text-xs text-slate-500">{row.description}</span>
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
            {preview.isPending ? "Previewing…" : "Preview impact"}
          </button>
          <button className="rounded-md bg-indigo-600 px-3 py-2 text-sm font-semibold text-white" type="submit" disabled={save.isPending}>
            Save settings
          </button>
        </div>
        {message && <p className="text-sm text-slate-600">{message}</p>}
      </form>
      {impact && (
        <div className="mt-4 rounded-xl border border-slate-200 bg-white p-4 text-sm">
          <h2 className="font-semibold">Impact preview</h2>
          <p className="mt-1 text-slate-600">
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
            {impact.changes.length === 0 && <li className="text-slate-500">No rule counts would change.</li>}
          </ul>
        </div>
      )}
    </div>
  );
}
