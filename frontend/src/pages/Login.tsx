import { useEffect, useState, useSyncExternalStore } from "react";
import { ApiError, authOptions, demoLogin, login } from "../api";
import { getWakeState, subscribeWake } from "../wake";

function Brand() {
  return (
    <div className="brand-lockup">
      <span className="brand-mark"><span /></span>
      <span>
        <p className="text-lg font-semibold tracking-tight">Fortline</p>
        <p className="text-[10px] uppercase tracking-[0.2em] text-muted">Logistics intelligence</p>
      </span>
    </div>
  );
}

function WakeBanner() {
  const wake = useSyncExternalStore(subscribeWake, getWakeState);
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    if (wake.status !== "waking") return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [wake.status]);
  if (wake.status !== "waking") return null;
  const seconds = wake.startedAt ? Math.max(0, Math.round((now - wake.startedAt) / 1000)) : 0;
  return (
    <p className="mt-5 rounded-md bg-accent/10 px-3 py-2 text-sm" role="status">
      Waking up the demo server ({seconds}s). The free host sleeps when idle and needs about a minute.
      You can click Sign in or View demo now; it will continue automatically when the server is ready.
    </p>
  );
}

export function LoginPage({ onSuccess }: { onSuccess: () => void }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState<"" | "signin" | "demo">("");
  const [retrySeconds, setRetrySeconds] = useState(0);
  const [demoAvailable, setDemoAvailable] = useState(true);

  useEffect(() => {
    if (retrySeconds <= 0) return undefined;
    const timer = setInterval(() => setRetrySeconds((seconds) => Math.max(0, seconds - 1)), 1000);
    return () => clearInterval(timer);
  }, [retrySeconds]);

  useEffect(() => {
    let cancelled = false;
    void authOptions().then((options) => { if (!cancelled) setDemoAvailable(options.demo_login); });
    return () => { cancelled = true; };
  }, []);

  async function run(kind: "signin" | "demo", action: () => Promise<void>) {
    setBusy(kind);
    setError("");
    try {
      await action();
      onSuccess();
    } catch (err) {
      setError((err as Error).message);
      if (err instanceof ApiError && err.retryAfterSeconds > 0) setRetrySeconds(err.retryAfterSeconds);
    } finally {
      setBusy("");
    }
  }

  function submit(event: React.FormEvent) {
    event.preventDefault();
    void run("signin", () => login(email.trim(), password));
  }

  return (
    <div className="fortline-shell min-h-screen lg:grid lg:grid-cols-[1.05fr_.95fr]">
      <aside className="signal-grid relative hidden flex-col justify-between overflow-hidden bg-panel p-12 lg:flex">
        <Brand />
        <div className="relative z-10 max-w-xl">
          <p className="fortline-kicker">Import · export · control</p>
          <h2 className="fortline-display mt-5">Keep every shipment <em>in motion.</em></h2>
          <p className="mt-5 max-w-md text-base leading-7 text-fg/80">
            One operating view for shipments, documents and the carrier signals that move cargo from port to customer.
          </p>
          <div className="route-board mt-8" aria-hidden="true">
            <div className="route-line route-line-a" /><div className="route-line route-line-b" /><div className="route-line route-line-c" />
            <span className="port-node port-node-a"><i /> Nhava Sheva</span>
            <span className="port-node port-node-b"><i /> Rotterdam</span>
            <span className="port-node port-node-c"><i /> Singapore</span>
            <span className="ship ship-a">🚢</span><span className="ship ship-b">🚢</span>
          </div>
        </div>
        <p className="relative z-10 text-xs text-muted">Demo workspace · synthetic data only</p>
      </aside>

      <main className="flex min-h-screen items-center justify-center p-6 lg:min-h-0">
        <div className="w-full max-w-sm">
          <div className="mb-8 lg:hidden"><Brand /></div>
          <h1 className="text-2xl font-semibold tracking-tight">Welcome back</h1>
          <p className="mt-1 text-sm text-muted">Sign in to your Fortline workspace.</p>

          <form onSubmit={submit} className="mt-7" aria-label="Sign in">
            <label htmlFor="signin-email" className="block text-xs font-semibold text-muted">Email</label>
            <input id="signin-email" type="email" autoComplete="username" required autoFocus placeholder="you@company.com" value={email} onChange={(e) => setEmail(e.target.value)} className="mt-1 w-full rounded-lg border px-3 py-2.5 text-sm" />

            <label htmlFor="signin-password" className="mt-4 block text-xs font-semibold text-muted">Password</label>
            <div className="relative mt-1">
              <input id="signin-password" type={showPassword ? "text" : "password"} autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} className="w-full rounded-lg border py-2.5 pl-3 pr-16 text-sm" />
              <button type="button" onClick={() => setShowPassword((v) => !v)} aria-pressed={showPassword} className="absolute inset-y-0 right-0 px-3 text-xs font-semibold text-accent" style={{ border: 0 }}>
                {showPassword ? "Hide" : "Show"}
              </button>
            </div>

            {error && <p className="mt-4 rounded-md bg-danger/10 px-3 py-2 text-sm text-danger" role="alert">{error}</p>}
            {retrySeconds > 0 && <p className="mt-2 text-sm text-muted" role="status">Try again in {retrySeconds}s.</p>}

            <button type="submit" disabled={busy !== "" || retrySeconds > 0} className="mt-6 w-full rounded-lg bg-indigo-600 px-3 py-2.5 text-sm font-semibold text-white disabled:opacity-60">
              {busy === "signin" ? "Signing in…" : "Sign in"}
            </button>
          </form>

          {demoAvailable && (
            <div className="mt-5">
              <div className="flex items-center gap-3 text-xs text-muted" aria-hidden="true">
                <span className="h-px flex-1 bg-ink/10" />or<span className="h-px flex-1 bg-ink/10" />
              </div>
              <button type="button" disabled={busy !== "" || retrySeconds > 0} onClick={() => void run("demo", demoLogin)} className="mt-5 w-full rounded-lg border border-ink/20 bg-surface px-3 py-2.5 text-sm font-semibold disabled:opacity-60">
                {busy === "demo" ? "Opening demo…" : "View demo"}
              </button>
              <p className="mt-2 text-center text-xs text-muted">No account needed. Explore the workspace with sample data.</p>
            </div>
          )}
          <WakeBanner />

          <p className="mt-8 border-t border-ink/10 pt-5 text-xs leading-5 text-muted">
            Accounts are created by your workspace administrator. If you don&rsquo;t have one yet, or you forgot your password, ask them to set it up or reset it for you.
          </p>
        </div>
      </main>
    </div>
  );
}
