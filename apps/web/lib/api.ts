/**
 * API client for the Falsify control plane.
 * Contract: docs/FRONTEND.md + services/api/src/falsify_api/app.py
 * - Base URL: NEXT_PUBLIC_API_URL || http://127.0.0.1:8000
 * - credentials: "include" (session cookie)
 * - Mutations send X-CSRF-Token from the falsify_csrf cookie
 * - Every request sends X-Tenant-Id from localStorage when set; TanStack
 *   query keys on pages include the tenant id.
 */
import type {
  Agent,
  AgentVersion,
  ApiKeyRow,
  AuditEvent,
  Comparison,
  CreatedApiKey,
  Environment,
  Evidence,
  ExperimentDetail,
  ExperimentListItem,
  ExportResponse,
  Me,
  Member,
  OverviewResponse,
  RegressionSuite,
  ReplayRecordedResponse,
  ReplayReexecuteResponse,
  Scenario,
  ScenarioVersion,
  SessionResponse,
  TrialDetail,
  TrialEventsResponse,
  Trial,
} from "./types";

export const API_BASE: string =
  process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";

export const TENANT_STORAGE_KEY = "falsify_tenant_id";
export const TOKEN_STORAGE_KEY = "falsify_token";

export class ApiError extends Error {
  status: number;
  code: string;
  details: Record<string, unknown>;
  requestId: string;

  constructor(
    status: number,
    code: string,
    message: string,
    details: Record<string, unknown> = {},
    requestId = "",
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
    this.requestId = requestId;
  }
}

function readCookie(name: string): string {
  if (typeof document === "undefined") return "";
  const match = document.cookie.match(
    new RegExp(`(?:^|;\\s*)${name}=([^;]*)`),
  );
  return match ? decodeURIComponent(match[1]) : "";
}

export function getStoredTenantId(): string {
  if (typeof window === "undefined") return "";
  return window.localStorage.getItem(TENANT_STORAGE_KEY) || "";
}

export function storeTenantId(tenantId: string): void {
  if (typeof window === "undefined") return;
  if (tenantId) {
    window.localStorage.setItem(TENANT_STORAGE_KEY, tenantId);
  }
}

export function storeToken(token: string): void {
  if (typeof window === "undefined") return;
  if (token) window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
}

export function clearStoredSession(): void {
  if (typeof window === "undefined") return;
  window.localStorage.removeItem(TENANT_STORAGE_KEY);
  window.localStorage.removeItem(TOKEN_STORAGE_KEY);
}

interface ErrorEnvelope {
  code?: string;
  message?: string;
  request_id?: string;
  details?: Record<string, unknown>;
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const method = (init.method || "GET").toUpperCase();
  const headers = new Headers(init.headers || undefined);
  if (init.body && typeof init.body === "string") {
    if (!headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }
  }
  const tenantId = getStoredTenantId();
  if (tenantId) headers.set("X-Tenant-Id", tenantId);
  if (method !== "GET" && method !== "HEAD") {
    const csrf = readCookie("falsify_csrf");
    if (csrf) headers.set("X-CSRF-Token", csrf);
  }

  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      ...init,
      method,
      headers,
      credentials: "include",
    });
  } catch {
    throw new ApiError(
      0,
      "network_error",
      `Could not reach the Falsify API at ${API_BASE}. Is the backend running?`,
    );
  }

  const text = await response.text();
  let parsed: unknown = null;
  if (text) {
    try {
      parsed = JSON.parse(text);
    } catch {
      parsed = null;
    }
  }

  if (!response.ok) {
    const envelope = (parsed || {}) as ErrorEnvelope;
    throw new ApiError(
      response.status,
      envelope.code || "request_failed",
      envelope.message || `Request failed (${response.status})`,
      envelope.details || {},
      envelope.request_id || "",
    );
  }
  return parsed as T;
}

function get<T>(path: string): Promise<T> {
  return request<T>(path, { method: "GET" });
}

function post<T>(path: string, body?: unknown): Promise<T> {
  return request<T>(path, {
    method: "POST",
    body: body === undefined ? undefined : JSON.stringify(body),
  });
}

/** Human-readable detail lines from a validation error, if present. */
export function errorDetails(err: unknown): string[] {
  if (!(err instanceof ApiError)) return [];
  const raw = err.details?.errors;
  if (Array.isArray(raw)) {
    return raw.map((e) =>
      typeof e === "string"
        ? e
        : (() => {
            const o = e as Record<string, unknown>;
            const loc = Array.isArray(o.loc) ? o.loc.join(".") : "";
            const msg = typeof o.msg === "string" ? o.msg : JSON.stringify(o);
            return loc ? `${loc}: ${msg}` : msg;
          })(),
    );
  }
  return [];
}

export const api = {
  // Auth
  login: (email: string, password: string, tenantId?: string) =>
    post<SessionResponse>("/v1/auth/login", {
      email,
      password,
      ...(tenantId ? { tenant_id: tenantId } : {}),
    }),
  signup: (input: {
    email: string;
    password: string;
    name?: string;
    workspace_name?: string;
  }) => post<SessionResponse>("/v1/auth/signup", input),
  logout: () => post<{ status: string }>("/v1/auth/logout"),
  me: () => get<Me>("/v1/auth/me"),

  // Overview / experiments
  overview: () => get<OverviewResponse>("/v1/overview"),
  listExperiments: () =>
    get<{ experiments: ExperimentListItem[]; total: number }>(
      "/v1/experiments?limit=100",
    ),
  getExperiment: (id: string) =>
    get<ExperimentDetail>(`/v1/experiments/${id}`),
  listExperimentTrials: (
    id: string,
    params: { limit?: number; offset?: number } = {},
  ) => {
    const qs = new URLSearchParams({
      limit: String(params.limit ?? 100),
      offset: String(params.offset ?? 0),
    });
    return get<{ trials: Trial[]; total: number }>(
      `/v1/experiments/${id}/trials?${qs.toString()}`,
    );
  },
  createExperiment: (payload: {
    name: string;
    agent_version_ids: string[];
    scenario_version_ids: string[];
    seeds: number[];
    replicates: number;
    limits: Record<string, unknown>;
    simulator: string;
  }) =>
    post<{
      id: string;
      status: string;
      planned_trials: number;
      manifest_digest: string;
      created_at: string | null;
    }>("/v1/experiments", payload),
  cancelExperiment: (id: string) =>
    post<{ id: string; status: string; cancel_requested: boolean }>(
      `/v1/experiments/${id}/cancel`,
    ),
  createExport: (id: string, format: "json" | "junit") =>
    post<ExportResponse>(`/v1/experiments/${id}/exports`, { format }),

  // Trials
  getTrial: (id: string) => get<TrialDetail>(`/v1/trials/${id}`),
  getTrialEvents: (id: string) =>
    get<TrialEventsResponse>(`/v1/trials/${id}/events?limit=500`),
  getTrialEvidence: (id: string) =>
    get<Evidence>(`/v1/trials/${id}/evidence`),
  replayTrial: (id: string, mode: "recorded" | "reexecute") =>
    post<ReplayRecordedResponse | ReplayReexecuteResponse>(
      `/v1/trials/${id}/replay`,
      { mode },
    ),
  cloneRegression: (id: string) =>
    post<ScenarioVersion>(`/v1/trials/${id}/clone-regression`),

  // Agents
  listAgents: () =>
    get<{ agents: Agent[]; total: number }>("/v1/agents?limit=100"),
  createAgent: (name: string, adapterKind: string) =>
    post<Agent>("/v1/agents", { name, adapter_kind: adapterKind }),
  createAgentVersion: (
    agentId: string,
    config: Record<string, unknown>,
    modelId: string | null,
  ) =>
    post<AgentVersion>(`/v1/agents/${agentId}/versions`, {
      config,
      model_id: modelId,
    }),

  // Environments / scenarios
  listEnvironments: () =>
    get<{ environments: Environment[] }>("/v1/environments"),
  listScenarios: () =>
    get<{ scenarios: Scenario[]; total: number }>("/v1/scenarios?limit=100"),
  createScenario: (spec: unknown) =>
    post<ScenarioVersion>("/v1/scenarios", { spec }),
  publishScenario: (scenarioId: string, versionNo?: number) =>
    post<ScenarioVersion>(`/v1/scenarios/${scenarioId}/publish`, {
      ...(versionNo !== undefined ? { version_no: versionNo } : {}),
    }),

  // Comparisons / regression / settings
  createComparison: (baselineId: string, candidateId: string, gate?: Record<string, unknown>) =>
    post<Comparison>("/v1/comparisons", {
      baseline_experiment_id: baselineId,
      candidate_experiment_id: candidateId,
      ...(gate && Object.keys(gate).length > 0 ? { gate } : {}),
    }),
  getComparison: (id: string) => get<Comparison>(`/v1/comparisons/${id}`),
  listRegressionSuites: () =>
    get<{ regression_suites: RegressionSuite[] }>("/v1/regression-suites"),
  createRegressionSuite: (name: string, scenarioVersionIds: string[]) =>
    post<RegressionSuite>("/v1/regression-suites", {
      name,
      scenario_version_ids: scenarioVersionIds,
    }),
  listApiKeys: () =>
    get<{ api_keys: ApiKeyRow[] }>("/v1/api-keys"),
  createApiKey: () => post<CreatedApiKey>("/v1/api-keys"),
  revokeApiKey: (id: string) =>
    post<{ id: string; revoked: boolean }>(`/v1/api-keys/${id}/revoke`),
  listMembers: (tenantId: string) =>
    get<{ members: Member[] }>(`/v1/tenants/${tenantId}/members`),
  addMember: (tenantId: string, email: string, role: string) =>
    post<Member>(`/v1/tenants/${tenantId}/members`, { email, role }),
  listAudit: () =>
    get<{ audit_events: AuditEvent[]; total: number }>("/v1/audit?limit=100"),
  seedDemo: () =>
    post<{ agents_created: number; scenarios_created: number; scenarios_skipped: number }>(
      "/v1/demo/seed",
    ),
};

/** Download an export artifact: POST already created it; this GETs the signed URL. */
export async function downloadArtifact(
  downloadUrl: string,
  filename: string,
): Promise<void> {
  const url = downloadUrl.startsWith("http")
    ? downloadUrl
    : `${API_BASE}${downloadUrl}`;
  const response = await fetch(url, { credentials: "include" });
  if (!response.ok) {
    throw new ApiError(
      response.status,
      "download_failed",
      `Download failed (${response.status})`,
    );
  }
  const blob = await response.blob();
  const objectUrl = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = objectUrl;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(objectUrl);
}
