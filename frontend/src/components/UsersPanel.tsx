import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api";

const ROLES = ["viewer", "analyst", "admin"] as const;

/** Admin-only: list the people who can sign in and add a new one. Hidden for other roles. */
export function UsersPanel() {
  const queryClient = useQueryClient();
  const me = useQuery({ queryKey: ["me"], queryFn: api.me, retry: false, staleTime: 5 * 60_000 });
  const isAdmin = me.data?.role === "admin" && !me.data?.is_demo;
  const users = useQuery({ queryKey: ["users"], queryFn: api.users, enabled: isAdmin });
  const [form, setForm] = useState({ email: "", full_name: "", role: "analyst", password: "" });
  const [message, setMessage] = useState("");

  const create = useMutation({
    mutationFn: () => api.createUser(form),
    onSuccess: (row) => {
      setMessage(`Added ${row.email}. Share the password with them securely.`);
      setForm({ email: "", full_name: "", role: "analyst", password: "" });
      queryClient.invalidateQueries({ queryKey: ["users"] });
    },
    onError: (error: Error) => setMessage(error.message),
  });

  if (!isAdmin) return null;

  return (
    <section className="mt-4 rounded-xl border border-ink/10 bg-surface p-4 text-sm" aria-label="Users">
      <h2 className="font-semibold">Users</h2>
      <p className="mt-0.5 text-xs text-muted">People who can sign in to MARITERA. Roles: viewer (read-only), analyst (works exceptions), admin (manages users).</p>
      <ul className="mt-3 divide-y divide-ink/10">
        {(users.data || []).map((u) => (
          <li key={u.id} className="flex items-center justify-between py-1.5">
            <span>
              <b>{u.full_name || u.email}</b>
              <span className="ml-2 text-xs text-muted">{u.email}</span>
            </span>
            <span className="rounded-full bg-ink/10 px-2 py-0.5 text-xs">{u.role}{u.is_active ? "" : " · inactive"}</span>
          </li>
        ))}
        {users.isLoading && <li className="py-1.5 text-xs text-muted">Loading…</li>}
        {users.isError && <li className="py-1.5 text-xs text-danger">{(users.error as Error).message}</li>}
      </ul>
      <form
        className="mt-3 grid gap-2 sm:grid-cols-2"
        onSubmit={(event) => { event.preventDefault(); setMessage(""); create.mutate(); }}
      >
        <input className="rounded-md border px-2 py-1" type="email" required placeholder="Email" aria-label="New user email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} />
        <input className="rounded-md border px-2 py-1" required placeholder="Full name" aria-label="New user name" value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} />
        <input className="rounded-md border px-2 py-1" type="password" required minLength={8} placeholder="Temporary password (8+ chars)" aria-label="New user password" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} />
        <select className="rounded-md border px-2 py-1" aria-label="New user role" value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}>
          {ROLES.map((r) => <option key={r} value={r}>{r}</option>)}
        </select>
        <button className="rounded-md bg-accent-solid px-3 py-2 font-semibold text-on-accent sm:col-span-2" type="submit" disabled={create.isPending}>
          {create.isPending ? "Adding…" : "Add user"}
        </button>
      </form>
      {message && <p className="mt-2 text-xs text-fg/80">{message}</p>}
    </section>
  );
}
