import { useState } from "react";
import { login } from "../api";

export function LoginPage({ onSuccess }: { onSuccess: () => void }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await login(email.trim(), password);
      onSuccess();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto w-full max-w-sm">
      <form onSubmit={submit} className="signal-card p-6" aria-labelledby="signin-title">
        <p className="fortline-kicker">Fortline</p>
        <h1 id="signin-title" className="mt-2 text-2xl font-semibold tracking-tight">Sign in</h1>
        <p className="mt-1 text-sm text-muted">Use the account set up for this workspace.</p>
        <label htmlFor="signin-email" className="mt-5 block text-xs font-semibold text-muted">Email</label>
        <input id="signin-email" type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} className="mt-1 w-full rounded-md border px-3 py-2 text-sm" />
        <label htmlFor="signin-password" className="mt-4 block text-xs font-semibold text-muted">Password</label>
        <input id="signin-password" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} className="mt-1 w-full rounded-md border px-3 py-2 text-sm" />
        {error && <p className="mt-3 text-sm text-danger" role="alert">{error}</p>}
        <button type="submit" disabled={busy} className="mt-5 w-full rounded-md bg-indigo-600 px-3 py-2 text-sm font-semibold text-white disabled:opacity-60">{busy ? "Signing in…" : "Sign in"}</button>
      </form>
    </div>
  );
}
