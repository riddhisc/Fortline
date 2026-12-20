import { fetchWithWake } from "./wake";

export class ApiError extends Error {
  readonly status?: number;
  readonly retryAfterSeconds: number;

  constructor(message: string, status?: number, retryAfterSeconds = 0) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.retryAfterSeconds = retryAfterSeconds;
  }
}

export function getRetryAfterSeconds(response: Response): number {
  const value = Number(response.headers.get("Retry-After"));
  return Number.isFinite(value) && value > 0 ? Math.ceil(value) : 0;
}

const API_BASE_URL = (import.meta.env.VITE_API_URL || "").replace(/\/$/, "");
const TOKEN_KEY = "nexus.access_token";
const REFRESH_KEY = "nexus.refresh_token";

/** Fired when the API says the visitor is not signed in; the App shows the sign-in screen. */
export const AUTH_REQUIRED_EVENT = "fortline:auth-required";

const apiUrl = (path: string) => `${API_BASE_URL}/api/v1${path}`;

/**
 * Cookie sessions keep the refresh token in an HttpOnly cookie and the access token in memory, so
 * page scripts cannot steal a long-lived credential. They need the SPA and API to be same-site:
 * same origin (no VITE_API_URL), or sibling subdomains with VITE_COOKIE_AUTH=true. Cross-site
 * deployments (two *.onrender.com services) keep the stored-token flow, because browsers block
 * third-party cookies.
 */
const COOKIE_AUTH = import.meta.env.VITE_COOKIE_AUTH === "true" || !API_BASE_URL;
const CREDENTIALS: RequestCredentials = COOKIE_AUTH ? "include" : "same-origin";
const authHeaders = (): Record<string, string> => ({
  "Content-Type": "application/json",
  ...(COOKIE_AUTH ? { "X-Auth-Mode": "cookie" } : {}),
});

let memoryToken: string | null = null;
const getAccessToken = () => (COOKIE_AUTH ? memoryToken : localStorage.getItem(TOKEN_KEY));
function setAccessToken(token: string | null) {
  if (COOKIE_AUTH) memoryToken = token;
  else if (token) localStorage.setItem(TOKEN_KEY, token);
  else localStorage.removeItem(TOKEN_KEY);
}
// Tokens left behind by earlier builds are removed once cookie sessions are in use.
if (COOKIE_AUTH && typeof localStorage !== "undefined") {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(REFRESH_KEY);
}

async function readJson(response: Response): Promise<any> {
  const text = await response.text();
  if (!text) return null;
  try {
    return JSON.parse(text);
  } catch {
    return undefined; // body was not JSON (for example an HTML page from the wrong host)
  }
}

async function startSession(path: string, body?: unknown, keepRefresh = true): Promise<void> {
  let response: Response;
  try {
    response = await fetchWithWake(apiUrl(path), {
      method: "POST",
      headers: authHeaders(),
      credentials: CREDENTIALS,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError("Cannot reach the MARITERA API after several tries. Please check your connection and try again.");
  }
  const data = await readJson(response);
  if (!response.ok) {
    throw new ApiError(
      data?.error?.message || `Sign-in failed (${response.status})`,
      response.status,
      response.status === 429 ? getRetryAfterSeconds(response) : 0,
    );
  }
  if (!data?.access_token) throw new ApiError("The server answered, but not like the MARITERA API. Check that VITE_API_URL points at the API service.");
  setAccessToken(data.access_token);
  // The shared demo account is not remembered: when its short access token expires the sign-in screen returns.
  if (!COOKIE_AUTH && keepRefresh && data.refresh_token) localStorage.setItem(REFRESH_KEY, data.refresh_token);
  else localStorage.removeItem(REFRESH_KEY);
}

/** Trade the refresh token (cookie or stored) for a new access token. False if there is none or it expired. */
let refreshing: Promise<boolean> | null = null;
function refreshSession(): Promise<boolean> {
  // Parallel 401s share one rotation, so a token is never presented twice.
  refreshing ??= doRefresh().finally(() => { refreshing = null; });
  return refreshing;
}

async function doRefresh(): Promise<boolean> {
  const refresh = COOKIE_AUTH ? null : localStorage.getItem(REFRESH_KEY);
  if (!COOKIE_AUTH && !refresh) return false;
  try {
    const response = await fetchWithWake(apiUrl("/auth/refresh"), {
      method: "POST",
      headers: authHeaders(),
      credentials: CREDENTIALS,
      body: JSON.stringify(refresh ? { refresh_token: refresh } : {}),
    });
    const data = await readJson(response);
    if (!response.ok || !data?.access_token) {
      localStorage.removeItem(REFRESH_KEY);
      return false;
    }
    setAccessToken(data.access_token);
    if (!COOKIE_AUTH && data.refresh_token) localStorage.setItem(REFRESH_KEY, data.refresh_token);
    return true;
  } catch {
    return false;
  }
}

/** Sign in with an email and password and keep the tokens for later requests. */
export const login = (email: string, password: string) => startSession("/auth/login", { email, password });

/** Open the demo workspace with a limited, passwordless demo account (only when the server enables it). */
export const demoLogin = () => startSession("/auth/demo-login", undefined, false);

/** Which extra sign-in choices the server offers. Unknown (offline or waking up) counts as "offer the demo". */
export async function authOptions(): Promise<{ demo_login: boolean }> {
  try {
    const response = await fetch(apiUrl("/auth/options"));
    const data = await readJson(response);
    if (response.ok && typeof data?.demo_login === "boolean") return { demo_login: data.demo_login };
  } catch {
    /* fall through */
  }
  return { demo_login: true };
}

/** On a deployed build (VITE_API_URL set) there is no auto-login, so no token means the sign-in screen. */
// With cookie sessions the page cannot see whether one exists; the first request finds out.
export const needsSignInUpfront = () => !COOKIE_AUTH && !getAccessToken();

export function logout() {
  const refresh = COOKIE_AUTH ? null : localStorage.getItem(REFRESH_KEY);
  // Revoke server-side too. The UI signs out immediately even if the server cannot be reached.
  if (COOKIE_AUTH || refresh) {
    void Promise.resolve(fetch(apiUrl("/auth/logout"), {
      method: "POST",
      headers: authHeaders(),
      credentials: CREDENTIALS,
      body: JSON.stringify(refresh ? { refresh_token: refresh } : {}),
      keepalive: true,
    })).catch(() => undefined);
  }
  setAccessToken(null);
  localStorage.removeItem(REFRESH_KEY);
  window.dispatchEvent(new Event(AUTH_REQUIRED_EVENT));
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  // Local dev and docker-compose serve the API from the same origin and ship the demo admin,
  // so sign in automatically there. A deployed build (VITE_API_URL set) shows the sign-in screen.
  const autoLogin = async () => {
    if (API_BASE_URL) return;
    try {
      await login("admin@nexus.local", "nexus-admin");
    } catch {
      /* fall through: the request below will report 401 and the sign-in screen opens */
    }
  };
  if (!getAccessToken() && !(COOKIE_AUTH && (await refreshSession()))) await autoLogin();

  const send = () => {
    const headers = new Headers(init.headers);
    const accessToken = getAccessToken();
    if (accessToken) headers.set("Authorization", `Bearer ${accessToken}`);
    if (init.body && !(init.body instanceof FormData)) headers.set("Content-Type", "application/json");
    return fetchWithWake(apiUrl(path), { ...init, headers });
  };

  const sendOrExplain = async () => {
    try {
      return await send();
    } catch {
      // fetch() only throws when no HTTP response arrived at all (server restarting or asleep, offline, blocked).
      throw new ApiError("Can't reach the MARITERA server after several tries. Check your connection and try again.");
    }
  };

  let response = await sendOrExplain();
  if (response.status === 401) {
    setAccessToken(null);
    if (!(await refreshSession())) await autoLogin();
    if (getAccessToken()) response = await sendOrExplain();
  }
  const data = await readJson(response);
  if (response.status === 401) {
    window.dispatchEvent(new Event(AUTH_REQUIRED_EVENT));
    throw new ApiError("Please sign in to continue.");
  }
  if (!response.ok) {
    throw new ApiError(
      data?.error?.message || `Request failed (${response.status})`,
      response.status,
      response.status === 429 ? getRetryAfterSeconds(response) : 0,
    );
  }
  if (data === undefined) {
    throw new ApiError("The server returned something that is not JSON. Check that VITE_API_URL points at the API service.");
  }
  return data as T;
}

export const api = {
  health: async () => {
    const response = await fetch(`${API_BASE_URL}/health`);
    if (!response.ok) throw new ApiError(`Health check failed (${response.status})`);
    return response.json() as Promise<{ status: string }>;
  },
  seed: () => request<{ shipments: number; seeded: boolean }>("/demo/seed", { method: "POST" }),
  scan: () => request<{ created: number; open_findings: number }>("/exceptions/scan", { method: "POST" }),
  dashboard: () => request<DashboardSummary>("/dashboard/summary"),
  exceptions: (query = "") => request<ExceptionRow[]>(`/exceptions${query}`),
  exceptionEvents: (id: string) => request<ExceptionEvent[]>(`/exceptions/${id}/events`),
  updateException: (id: string, body: { version: number; status?: string; assigned_to?: string; resolution_note?: string }) =>
    request<ExceptionRow>(`/exceptions/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  commentException: (id: string, body: string) =>
    request<ExceptionEvent>(`/exceptions/${id}/comments`, { method: "POST", body: JSON.stringify({ body }) }),
  exceptionStats: () => request<{ by_status: Record<string, number>; total: number }>("/exceptions/stats"),
  ruleConfigs: () => request<RuleConfig[]>("/config/rules"),
  saveRuleConfigs: (rules: RuleConfig[]) => request<RuleConfig[]>("/config/rules", { method: "PUT", body: JSON.stringify({ rules }) }),
  investigate: (question: string, voiceMeta?: Record<string, unknown>) =>
    request<Investigation>("/investigate", { method: "POST", body: JSON.stringify({ question, ...(voiceMeta ? { voice_meta: voiceMeta } : {}) }) }),
  investigation: (id: string) => request<Investigation>(`/investigations/${id}`),
  proposeInvestigation: (id: string) =>
    request<Action>(`/investigations/${id}/propose-action`, { method: "POST" }),
  proposeException: (id: string) =>
    request<Action>(`/exceptions/${id}/propose-action`, { method: "POST" }),
  actions: () => request<Action[]>("/actions"),
  approve: (id: string, body: { draft_subject: string; draft_body: string; idempotency_key: string }) =>
    request<Action>(`/actions/${id}/approve`, { method: "POST", body: JSON.stringify(body) }),
  reject: (id: string, reason: string) =>
    request<Action>(`/actions/${id}/reject`, { method: "POST", body: JSON.stringify({ reason }) }),
  audit: () => request<AuditRow[]>("/audit"),
  settings: () => request<RuleSetting[]>("/rule-settings"),
  saveSettings: (settings: Record<string, string>) =>
    request<RuleSetting[]>("/rule-settings", { method: "PUT", body: JSON.stringify({ settings }) }),
  impactPreview: (settings: Record<string, string>) =>
    request<ImpactPreview>("/rule-settings/impact", { method: "POST", body: JSON.stringify({ settings }) }),
  healthRuns: () => request<HealthSnapshot>("/integrations/health"),
  portlineStatus: () => request<PortlineStatus>("/integrations/portline/status"),
  runScenario: (scenario: string) => request<{ scenario: string; job_ref: string; created_through: string }>(`/integrations/portline/scenarios/${scenario}`, { method: "POST" }),
  journey: (jobRef: string) => request<Journey>(`/jobs/${encodeURIComponent(jobRef)}/journey`),
  me: () => request<Me>("/auth/me"),
  requestPickup: (id: string, body: { to_address: string }) =>
    request<{ job_ref: string; container_no: string; status: string }>(`/exceptions/${id}/request-pickup`, { method: "POST", body: JSON.stringify(body) }),
  users: () => request<UserRow[]>("/users"),
  createUser: (body: { email: string; full_name: string; role: string; password: string }) =>
    request<UserRow>("/users", { method: "POST", body: JSON.stringify(body) }),
  knownPortlineJobs: () => request<KnownPortlineJob[]>("/integrations/portline/jobs"),
  getMode: () => request<{ mode: string; break_it: boolean }>("/integration/mode"),
  setMode: (payload: { break_it?: boolean; mode?: string }) =>
    request<{ mode: string; break_it: boolean }>("/integration/mode", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  sync: (mode?: string) =>
    request<{ successes: number; attempts: number }>("/integrations/sync", {
      method: "POST",
      body: JSON.stringify(mode ? { mode } : {}),
    }),
  profiles: () => request<MappingProfile[]>("/mapping-profiles"),
  preview: (file: File, entityType = "shipments") => {
    const body = new FormData();
    body.set("file", file);
    body.set("entity_type", entityType);
    return request<Preview>("/implementation/preview", { method: "POST", body });
  },
  saveProfile: (payload: {
    name: string;
    customer_name: string;
    entity_type: string;
    column_map: Record<string, string>;
  }) => request<{ id: string }>("/mapping-profiles", { method: "POST", body: JSON.stringify(payload) }),
  runImplementation: (file: File, profileId: string) => {
    const body = new FormData();
    body.set("file", file);
    body.set("profile_id", profileId);
    return request<ImplementationReport>("/implementation/run", { method: "POST", body });
  },
  ingest: (entityType: string, file: File, columnMap?: Record<string, string>) => {
    const body = new FormData();
    body.set("file", file);
    if (columnMap) body.set("column_map", JSON.stringify(columnMap));
    return request<{ row_count: number; error_count: number; already_imported: boolean }>(
      `/ingest/${entityType}`,
      { method: "POST", body },
    );
  },
  documents: (query = "") => request<DocumentRow[]>(`/documents${query}`),
  document: (id: string) => request<DocumentDetail>(`/documents/${id}`),
  documentPage: (id: string, page: number) => request<DocumentPage>(`/documents/${id}/pages/${page}`),
  uploadDocument: (file: File, shipmentId?: string, docType?: string) => {
    const body = new FormData();
    body.set("file", file);
    if (shipmentId) body.set("shipment_id", shipmentId);
    if (docType) body.set("doc_type", docType);
    return request<DocumentRow>("/documents", { method: "POST", body });
  },
  documentFile: async (id: string) => {
    const token = localStorage.getItem(TOKEN_KEY);
    const response = await fetch(apiUrl(`/documents/${id}/file`), { headers: token ? { Authorization: `Bearer ${token}` } : {} });
    if (!response.ok) throw new ApiError(`Request failed (${response.status})`);
    return URL.createObjectURL(await response.blob());
  },
  jobs: () => request<JobRow[]>("/jobs"),
  retryJob: (id: string) => request<{ id: string; status: string }>(`/jobs/${id}/retry`, { method: "POST" }),
};

export type ExceptionRow = {
  id: string;
  reference_no: string;
  supplier: string;
  carrier: string;
  destination_port: string;
  rule_code: string;
  severity: string;
  status: string;
  evidence: { count?: number; items?: Record<string, unknown>[]; fortline?: Record<string, unknown>; portline?: Record<string, unknown> };
  detected_at: string;
  canonical_rule_code?: string;
  title?: string;
  summary?: string;
  version: number;
  assigned_to?: string | null;
};

export type Journey = {
  job_ref: string;
  legs: Array<{
    seq: number;
    mode: string;
    from_node: string;
    to_node: string;
    status: string;
    source_system: string;
    planned_start?: string | null;
    planned_end?: string | null;
    actual_start?: string | null;
    actual_end?: string | null;
    last_event_time?: string | null;
  }>;
  road_snapshot?: Record<string, unknown> | null;
  inbound_events?: Array<{ event_type: string; occurred_at: string }>;
};

export type ExceptionEvent = { id: string; event_type: string; body: string; payload: Record<string, unknown>; created_at: string };
export type RuleConfig = { id?: string; rule_code: string; enabled: boolean; severity: string; params: Record<string, unknown> };

export type DocumentJob = { id: string; stage: string; status: string; attempts: number; max_attempts: number; run_after: string; last_error: string };
export type DocumentPage = { page_no: number; text: string; text_source: string; ocr_confidence: number | null; width: number | null; height: number | null };
export type DocumentRow = {
  id: string; shipment_id: string | null; uploaded_by: string; doc_type: string; doc_type_source: string;
  original_filename: string; mime_type: string; size_bytes: number; sha256: string; page_count: number;
  status: string; status_message: string; version: number; created_at: string; updated_at: string; jobs: DocumentJob[];
};
export type DocumentDetail = DocumentRow & { pages: DocumentPage[] };
export type JobRow = DocumentJob & { document_id: string; locked_by: string | null; locked_at: string | null; duration_ms: number | null };
export type Me = { id: string; email: string; full_name: string; role: string; is_demo: boolean };
export type KnownPortlineJob = { job_ref: string; container_no: string | null };

export type Claim = {
  text: string;
  label: "confirmed" | "hypothesis";
  evidence_refs: string[];
  verified: boolean;
};

export type Step = {
  step_no: number;
  tool_name: string;
  tool_args: Record<string, unknown>;
  row_count: number;
  duration_ms: number;
  rows: Record<string, unknown>[];
};

export type Investigation = {
  id: string;
  question: string;
  summary: string;
  limitations: string[];
  recommended_actions: { type: string; reason: string }[];
  steps: Step[];
  claims: Claim[];
};

export type Action = {
  id: string;
  action_type: string;
  draft_subject: string;
  draft_body: string;
  status: string;
  evidence: Record<string, unknown> | null;
  reject_reason?: string | null;
};

export type AuditRow = {
  id: string;
  actor: string;
  event_type: string;
  entity_type: string;
  timestamp: string;
  payload: Record<string, unknown>;
};

export type RuleSetting = { key: string; value: string; description: string };

export type ImpactPreview = {
  before_total: number;
  after_total: number;
  delta_total: number;
  changes: { rule_code: string; before: number; after: number; delta: number }[];
};

export type HealthSnapshot = {
  connector: string;
  last_success_at: string | null;
  recent_attempts: number;
  recent_successes: number;
  recent_failures: number;
  mode?: string;
  break_it?: boolean;
  runs: {
    id: string;
    shipment_reference: string;
    attempt_no: number;
    retry_count: number;
    status: string;
    duration_ms: number;
    error_message: string;
    started_at: string;
  }[];
};
export type PortlineStatus = { reachable: boolean; health: Record<string, unknown> | null; contract_version: Record<string, unknown> | null; key_configured: boolean; base_url?: string; last_sync_at?: string | null; outbox_counts: Record<string, number>; dead_letter_count: number; circuit_breaker: string; error: string | null };

export type Preview = {
  headers: string[];
  suggested_map: Record<string, string>;
  canonical_fields: string[];
  required_fields: string[];
  sample_rows: Record<string, string>[];
};

export type ImplementationReport = {
  rows_accepted: number;
  rows_rejected: number;
  markdown: string;
  test_result: { exceptions_by_rule: Record<string, number> };
};

export type MappingProfile = {
  id: string;
  name: string;
  customer_name: string;
  entity_type: string;
  column_map: Record<string, string>;
};

export type DashboardSummary = {
  kpis: {
    open_exceptions: number;
    high_severity: number;
    shipments: number;
    sync_failures: number;
  };
  exceptions_by_rule: { rule_code: string; count: number }[];
  delays_by_port: { port: string; late_count: number; total_count: number }[];
  recent_activity: { event_type: string; actor: string; timestamp: string }[];
};

export type UserRow = { id: string; email: string; full_name: string; role: string; is_active: boolean };
