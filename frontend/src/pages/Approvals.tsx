import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type Action } from "../api";

export function ApprovalsPage() {
  const queryClient = useQueryClient();
  const actions = useQuery({ queryKey: ["actions"], queryFn: api.actions });
  const audit = useQuery({ queryKey: ["audit"], queryFn: api.audit });
  const [tab, setTab] = useState<"pending" | "audit">("pending");
  const [current, setCurrent] = useState<Action | null>(null);
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [confirm, setConfirm] = useState(false);
  const [toast, setToast] = useState("");

  function open(action: Action) {
    setCurrent(action);
    setSubject(action.draft_subject);
    setBody(action.draft_body);
    setConfirm(false);
  }

  const approve = useMutation({
    mutationFn: () =>
      api.approve(current!.id, {
        draft_subject: subject,
        draft_body: body,
        idempotency_key: `approve-${current!.id}`,
      }),
    onSuccess: () => {
      setToast("Simulated send recorded. No email left the system.");
      setConfirm(false);
      setCurrent(null);
      queryClient.invalidateQueries({ queryKey: ["actions"] });
      queryClient.invalidateQueries({ queryKey: ["audit"] });
    },
  });

  const reject = useMutation({
    mutationFn: () => api.reject(current!.id, "Not sending this draft"),
    onSuccess: () => {
      setCurrent(null);
      queryClient.invalidateQueries({ queryKey: ["actions"] });
    },
  });

  const pending = (actions.data || []).filter((action) => action.status === "pending");
  const history = (actions.data || []).filter((action) => action.status !== "pending");

  return (
    <div>
      <h1 className="text-2xl font-semibold">Approvals</h1>
      <p className="mt-1 text-sm text-[#8fa5a1]">Nothing is sent until a person approves it. Approve simulates the send.</p>
      {toast && <p className="mt-3 rounded-md bg-emerald-400/10 px-3 py-2 text-sm text-emerald-100">{toast}</p>}
      <div className="mt-4 flex gap-2 text-sm">
        <button className={tab === "pending" ? "rounded-md bg-white/15 px-3 py-1 text-white" : "rounded-md bg-white/[.04] px-3 py-1"} onClick={() => setTab("pending")} type="button">Pending ({pending.length})</button>
        <button className={tab === "audit" ? "rounded-md bg-white/15 px-3 py-1 text-white" : "rounded-md bg-white/[.04] px-3 py-1"} onClick={() => setTab("audit")} type="button">Audit trail</button>
      </div>
      {tab === "audit" ? (
        <ul className="mt-4 space-y-2">
          {(audit.data || []).map((row) => (
            <li key={row.id} className="rounded-lg border border-white/10 bg-white/[.04] px-3 py-2 text-sm">
              <span className="font-mono text-xs text-[#8fa5a1]">{row.timestamp}</span>
              <span className="ml-2 font-medium">{row.event_type}</span>
              <span className="ml-2 text-[#8fa5a1]">{row.actor}</span>
            </li>
          ))}
        </ul>
      ) : (
        <div className="mt-4 grid gap-4 lg:grid-cols-[0.8fr_1.2fr]">
          <div className="space-y-2">
            {pending.length === 0 && <p className="text-sm text-[#8fa5a1]">No pending drafts. Ask Fortline and draft an email, or open an exception from the API.</p>}
            {pending.map((action) => (
              <button key={action.id} className="block w-full rounded-lg border border-white/10 bg-white/[.04] px-3 py-2 text-left" onClick={() => open(action)} type="button">
                <span className="text-xs font-semibold uppercase text-indigo-300">{action.action_type}</span>
                <p className="text-sm">{action.draft_subject}</p>
              </button>
            ))}
            {history.length > 0 && <h2 className="pt-2 text-xs font-semibold uppercase text-[#8fa5a1]">History</h2>}
            {history.map((action) => (
              <p key={action.id} className="text-sm text-[#8fa5a1]">{action.status}: {action.draft_subject}</p>
            ))}
          </div>
          <div className="rounded-xl border border-white/10 bg-white/[.04] p-4">
            {current ? (
              <>
                <label className="text-xs font-semibold text-[#8fa5a1]" htmlFor="subject">Subject</label>
                <input id="subject" className="mt-1 w-full rounded-md border px-2 py-1 text-sm" value={subject} onChange={(event) => setSubject(event.target.value)} />
                <label className="mt-3 block text-xs font-semibold text-[#8fa5a1]" htmlFor="body">Body</label>
                <textarea id="body" className="mt-1 h-64 w-full rounded-md border px-2 py-1 text-sm" value={body} onChange={(event) => setBody(event.target.value)} />
                <div className="mt-3 flex justify-end gap-2">
                  <button className="rounded-md border px-3 py-1.5 text-sm" type="button" onClick={() => reject.mutate()}>Reject</button>
                  <button className="rounded-md bg-indigo-600 px-3 py-1.5 text-sm font-semibold text-white disabled:opacity-50" type="button" disabled={!subject.trim() || !body.trim()} onClick={() => setConfirm(true)}>Approve</button>
                </div>
              </>
            ) : (
              <p className="text-sm text-[#8fa5a1]">Select a pending draft.</p>
            )}
          </div>
        </div>
      )}
      {confirm && (
        <div className="fixed inset-0 flex items-center justify-center bg-slate-900/40 p-4" role="dialog" aria-modal="true" aria-labelledby="approve-title">
          <div className="w-full max-w-md rounded-xl border border-white/10 bg-[#0d1b19] p-5 shadow-xl">
            <h2 id="approve-title" className="text-lg font-semibold">Approve this draft?</h2>
            <p className="mt-2 text-sm text-slate-300">This simulates sending. No email leaves the system.</p>
            <div className="mt-4 flex justify-end gap-2">
              <button className="rounded-md border px-3 py-1.5 text-sm" type="button" onClick={() => setConfirm(false)}>Cancel</button>
              <button className="rounded-md bg-indigo-600 px-3 py-1.5 text-sm font-semibold text-white" type="button" onClick={() => approve.mutate()}>Confirm</button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
