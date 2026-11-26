import { FormEvent, useEffect, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { api, type Investigation, type Step } from "../api";
import { ClaimBadge } from "../components/ClaimBadge";

const SUGGESTIONS = [
  "Why were shipments through Mundra delayed this week?",
  "Which suppliers cause the most document mismatches?",
  "What needs attention today?",
  "Is shipment SHP-1001 consistent with its documents?",
];

export function AskPage() {
  const [question, setQuestion] = useState(SUGGESTIONS[0]);
  const [result, setResult] = useState<Investigation | null>(null);
  const [active, setActive] = useState<string | null>(null);
  const [notice, setNotice] = useState("");

  const prepare = useMutation({
    mutationFn: async () => {
      await api.seed();
      await api.scan();
    },
    onSuccess: () => setNotice("Demo data is loaded and the rules have been scanned."),
    onError: (error: Error) => setNotice(error.message),
  });

  const ask = useMutation({
    mutationFn: (value: string) => api.investigate(value),
    onSuccess: (data) => {
      setResult(data);
      setActive(null);
    },
  });

  const draft = useMutation({
    mutationFn: (id: string) => api.proposeInvestigation(id),
    onSuccess: () => setNotice("Draft saved. Open Approvals to edit and approve it."),
  });

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "/" && document.activeElement?.tagName !== "INPUT" && document.activeElement?.tagName !== "TEXTAREA") {
        event.preventDefault();
        document.getElementById("question")?.focus();
      }
      if (event.key === "Escape") setActive(null);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    setResult(null);
    ask.mutate(question);
  }

  const drawer = findEvidence(result, active);

  return (
    <div className="mx-auto max-w-6xl">
      <div className="mb-4 flex items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Ask Fortline</h1>
          <p className="mt-1 text-sm text-slate-500">Confirmed claims cite rows. Hypotheses are labeled and never treated as facts.</p>
        </div>
        <button
          className="rounded-md border border-slate-300 bg-white px-3 py-2 text-sm font-medium"
          onClick={() => prepare.mutate()}
          disabled={prepare.isPending}
        >
          {prepare.isPending ? "Loading demo…" : "Load demo data"}
        </button>
      </div>
      {notice && <p className="mb-3 rounded-md bg-indigo-50 px-3 py-2 text-sm text-indigo-900">{notice}</p>}
      <form onSubmit={onSubmit} className="flex gap-2">
        <label className="sr-only" htmlFor="question">Question</label>
        <input
          id="question"
          value={question}
          onChange={(event) => setQuestion(event.target.value)}
          className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
        />
        <button className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white disabled:opacity-60" disabled={ask.isPending}>
          {ask.isPending ? "Asking…" : "Ask"}
        </button>
      </form>
      <div className="mt-3 flex flex-wrap gap-2">
        {SUGGESTIONS.map((item) => (
          <button key={item} className="rounded-full bg-white px-3 py-1 text-xs text-slate-600 ring-1 ring-slate-200" onClick={() => setQuestion(item)} type="button">
            {item}
          </button>
        ))}
      </div>
      {ask.isError && (
        <p className="mt-4 text-sm text-red-700">
          {(ask.error as Error).message}{" "}
          <button className="underline" onClick={() => ask.mutate(question)} type="button">Retry</button>
        </p>
      )}
      <div className="mt-6 grid gap-4 lg:grid-cols-2" aria-live="polite">
        <section className="rounded-xl border border-slate-200 bg-white p-4">
          <h2 className="text-xs font-semibold uppercase tracking-wide text-slate-500">Investigation trace</h2>
          <ol className="mt-3 space-y-2">
            {(result?.steps || []).map((step) => (
              <li key={step.step_no} className="flex items-center justify-between rounded-md bg-slate-50 px-3 py-2 text-sm">
                <span className="font-mono text-xs">{step.tool_name}</span>
                <span className="tabular-nums text-slate-500">{step.row_count} rows · {step.duration_ms} ms</span>
              </li>
            ))}
            {!result && <li className="text-sm text-slate-400">The trace appears here after you ask.</li>}
          </ol>
        </section>
        <section className="rounded-xl border border-slate-200 bg-white p-4">
          <h2 className="text-xs font-semibold uppercase tracking-wide text-slate-500">Answer</h2>
          {result ? (
            <div className="mt-3 space-y-3">
              <p className="text-sm font-medium">{result.summary}</p>
              {result.claims.map((claim) => (
                <ClaimBadge key={claim.text} claim={claim} onSelect={() => setActive(claim.evidence_refs[0] || null)} />
              ))}
              {result.limitations.length > 0 && (
                <ul className="list-disc pl-5 text-xs text-slate-500">
                  {result.limitations.map((item) => <li key={item}>{item}</li>)}
                </ul>
              )}
              {result.recommended_actions[0] && (
                <div className="rounded-lg border border-indigo-100 bg-indigo-50 p-3">
                  <p className="text-sm">{result.recommended_actions[0].reason}</p>
                  <button className="mt-2 rounded-md bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white" onClick={() => draft.mutate(result.id)} type="button">
                    Draft email
                  </button>
                </div>
              )}
            </div>
          ) : (
            <p className="mt-3 text-sm text-slate-400">Load the demo, then ask about Mundra.</p>
          )}
        </section>
      </div>
      {drawer && (
        <aside className="mt-4 rounded-xl border border-slate-200 bg-white p-4">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold">Evidence {active}</h2>
            <button className="text-xs text-slate-500" onClick={() => setActive(null)} type="button">Close</button>
          </div>
          <p className="mt-1 font-mono text-xs text-slate-500">{drawer.step.tool_name}</p>
          <pre className="mt-3 max-h-72 overflow-auto rounded-md bg-slate-950 p-3 text-xs text-slate-100">{JSON.stringify(drawer.row, null, 2)}</pre>
        </aside>
      )}
    </div>
  );
}

function findEvidence(result: Investigation | null, ref: string | null): { step: Step; row: Record<string, unknown> } | null {
  if (!result || !ref) return null;
  const match = /step(\d+):row(\d+)/.exec(ref);
  if (!match) return null;
  const step = result.steps.find((item) => item.step_no === Number(match[1]));
  if (!step) return null;
  return { step, row: step.rows[Number(match[2])] || {} };
}
