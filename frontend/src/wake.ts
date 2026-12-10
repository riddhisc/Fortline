/**
 * Free hosting puts idle services to sleep and starts them on the next request, which takes up to a
 * minute. Ask both servers to start as soon as the site opens, in parallel, so they are ready by the
 * time the visitor has clicked "View demo".
 */
const trimSlash = (url: string) => url.replace(/\/$/, "");
const API_URL = trimSlash(import.meta.env.VITE_API_URL || "");
const PORTLINE_URL = trimSlash(import.meta.env.VITE_PORTLINE_URL || "");

const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

async function ping(url: string, crossOriginBlind: boolean, attempts = 20): Promise<void> {
  for (let attempt = 0; attempt < attempts; attempt += 1) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 65_000);
    try {
      // "no-cors" lets us wake a service that does not allow this site; any reply means it is up.
      const response = await fetch(url, { mode: crossOriginBlind ? "no-cors" : "cors", cache: "no-store", signal: controller.signal });
      if (crossOriginBlind || response.ok) return;
    } catch {
      /* still starting (or briefly unreachable): try again */
    } finally {
      clearTimeout(timer);
    }
    await sleep(4_000);
  }
}

let started = false;

export function wakeServers(): void {
  if (started) return;
  started = true;
  if (API_URL) void ping(`${API_URL}/health`, false);
  if (PORTLINE_URL) void ping(`${PORTLINE_URL}/health`, true);
}
