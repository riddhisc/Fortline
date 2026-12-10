/**
 * Free hosting (Render) puts idle services to sleep after ~15 minutes and takes about a minute to
 * start them again. This module wakes both servers as soon as the site opens and keeps one shared
 * "is the API up yet?" state that the sign-in screen and the API client both use, so a click on
 * "Sign in" / "View demo" waits for the server instead of failing with a network error.
 */
const trimSlash = (url: string) => url.replace(/\/$/, "");
const API_URL = trimSlash(import.meta.env.VITE_API_URL || "");
const PORTLINE_URL = trimSlash(import.meta.env.VITE_PORTLINE_URL || "");

const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

export type WakeStatus = "ready" | "waking";
export interface WakeState { status: WakeStatus; startedAt: number | null }

// With no VITE_API_URL (local dev, docker-compose) the API is same-origin and never sleeps.
let state: WakeState = { status: API_URL ? "waking" : "ready", startedAt: API_URL ? Date.now() : null };
const listeners = new Set<() => void>();
let readyResolvers: Array<(ok: boolean) => void> = [];

function setState(next: WakeState) {
  state = next;
  listeners.forEach((fn) => fn());
}

export const getWakeState = () => state;

export function subscribeWake(fn: () => void): () => void {
  listeners.add(fn);
  return () => { listeners.delete(fn); };
}

function markReady() {
  if (state.status === "ready") return;
  setState({ status: "ready", startedAt: state.startedAt });
  readyResolvers.forEach((resolve) => resolve(true));
  readyResolvers = [];
}

/** Call when a real request failed in a way that means the server is asleep again. */
export function markAsleep() {
  if (!API_URL || state.status === "waking") return;
  setState({ status: "waking", startedAt: Date.now() });
  started = false;
  wakeServers();
}

/** Resolves true once the API answers /health, or false if it is still down after `maxMs`. */
export function waitForApi(maxMs = 120_000): Promise<boolean> {
  if (state.status === "ready") return Promise.resolve(true);
  return new Promise((resolve) => {
    const timer = setTimeout(() => {
      readyResolvers = readyResolvers.filter((r) => r !== done);
      resolve(false);
    }, maxMs);
    const done = (ok: boolean) => { clearTimeout(timer); resolve(ok); };
    readyResolvers.push(done);
  });
}

async function ping(url: string, crossOriginBlind: boolean, onUp?: () => void, attempts = 40): Promise<void> {
  for (let attempt = 0; attempt < attempts; attempt += 1) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 65_000);
    try {
      // "no-cors" lets us wake a service that does not allow this site; any reply means it is up.
      const response = await fetch(url, { mode: crossOriginBlind ? "no-cors" : "cors", cache: "no-store", signal: controller.signal });
      if (crossOriginBlind || response.ok) { onUp?.(); return; }
    } catch {
      /* still starting (or briefly unreachable): try again */
    } finally {
      clearTimeout(timer);
    }
    await sleep(3_000);
  }
}

let started = false;

export function wakeServers(): void {
  if (started) return;
  started = true;
  if (API_URL) void ping(`${API_URL}/health`, false, markReady);
  if (PORTLINE_URL) void ping(`${PORTLINE_URL}/health`, true);
}

const RETRYABLE_STATUS = new Set([502, 503, 504]);

/**
 * fetch() that survives a cold start: waits for the API to be up first, and retries when the host
 * answers 502/503/504 or the connection fails (Render's start-up page has no CORS headers, so the
 * browser reports it as a network error).
 */
export async function fetchWithWake(input: string, init?: RequestInit, retries = 4): Promise<Response> {
  let lastError: unknown;
  for (let attempt = 0; attempt <= retries; attempt += 1) {
    await waitForApi();
    try {
      const response = await fetch(input, init);
      if (!RETRYABLE_STATUS.has(response.status) || attempt === retries) return response;
      markAsleep();
    } catch (error) {
      lastError = error;
      if (attempt === retries) break;
      markAsleep();
    }
    await sleep(2_000);
  }
  throw lastError ?? new Error("The server did not respond.");
}
