/**
 * Thin typed fetch helpers for the quant-lab backend.
 * All calls are same-origin relative paths (Caddy fronts both services).
 */
import type {
  AgentMessage,
  AgentSession,
  AuthMe,
  CatalogDataset,
  CatalogPreview,
  CopilotAnalysis,
  DataProvider,
  ExecutionCreated,
  ExecutionKind,
  FileConflictDetail,
  FileContent,
  FileSaveResult,
  FileTreeResponse,
  FileVersionEntry,
  Project,
  Snapshot,
  SnapshotDiff,
  SnapshotFileContent,
  TradeLogSummary,
  TradeLogUploadResponse,
} from "@/lib/types";

export class ApiError extends Error {
  readonly status: number;
  readonly detail: unknown;

  constructor(status: number, detail: unknown, message?: string) {
    super(message ?? `API error ${status}`);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

export class FileConflictError extends ApiError {
  readonly conflict: FileConflictDetail;

  constructor(conflict: FileConflictDetail) {
    super(409, conflict, "File version conflict");
    this.name = "FileConflictError";
    this.conflict = conflict;
  }
}

interface RequestOptions {
  method?: string;
  body?: unknown;
  headers?: Record<string, string>;
}

async function request<T>(url: string, options: RequestOptions = {}): Promise<T> {
  const { method = "GET", body, headers = {} } = options;
  const init: RequestInit = {
    method,
    cache: "no-store",
    headers: body !== undefined ? { "Content-Type": "application/json", ...headers } : headers,
  };
  if (body !== undefined) {
    init.body = JSON.stringify(body);
  }

  const res = await fetch(url, init);
  if (!res.ok) {
    let detail: unknown = null;
    try {
      const parsed: unknown = await res.json();
      detail =
        parsed !== null && typeof parsed === "object" && "detail" in parsed
          ? (parsed as { detail: unknown }).detail
          : parsed;
    } catch {
      // non-JSON error body; keep detail null
    }
    throw new ApiError(res.status, detail);
  }
  if (res.status === 204) {
    return undefined as T;
  }
  return (await res.json()) as T;
}

/* ---------- Auth ---------- */

export const login = (password: string): Promise<{ ok: boolean }> =>
  request("/api/auth/login", { method: "POST", body: { password } });

export const logout = (): Promise<{ ok: boolean }> =>
  request("/api/auth/logout", { method: "POST" });

export const fetchMe = (): Promise<AuthMe> => request("/api/auth/me");

/* ---------- Projects ---------- */

export const fetchProjects = (): Promise<Project[]> => request("/api/projects");

export const createProject = (name: string): Promise<Project> =>
  request("/api/projects", { method: "POST", body: { name } });

export const fetchProject = (id: string): Promise<Project> =>
  request(`/api/projects/${id}`);

export const updateProject = (id: string, patch: Partial<Pick<Project, "name" | "settings">>): Promise<Project> =>
  request(`/api/projects/${id}`, { method: "PATCH", body: patch });

export const deleteProject = (id: string): Promise<void> =>
  request(`/api/projects/${id}`, { method: "DELETE" });

/* ---------- Files ---------- */

export const fetchFileTree = (projectId: string): Promise<FileTreeResponse> =>
  request(`/api/projects/${projectId}/files/tree`);

export const fetchFile = (projectId: string, path: string): Promise<FileContent> =>
  request(`/api/projects/${projectId}/files?path=${encodeURIComponent(path)}`);

/**
 * Save a file with optimistic concurrency. Pass `version` to send If-Match;
 * omit it to force-write/create. Throws FileConflictError on 409.
 */
export async function saveFile(
  projectId: string,
  path: string,
  content: string,
  version?: number,
): Promise<FileSaveResult> {
  const headers: Record<string, string> = {};
  if (version !== undefined) {
    headers["If-Match"] = String(version);
  }
  try {
    return await request<FileSaveResult>(
      `/api/projects/${projectId}/files?path=${encodeURIComponent(path)}`,
      { method: "PUT", body: { content }, headers },
    );
  } catch (error: unknown) {
    if (error instanceof ApiError && error.status === 409 && isConflictDetail(error.detail)) {
      throw new FileConflictError(error.detail);
    }
    throw error;
  }
}

function isConflictDetail(detail: unknown): detail is FileConflictDetail {
  return (
    detail !== null &&
    typeof detail === "object" &&
    "current_version" in detail &&
    "current_content" in detail
  );
}

export const deleteFile = (projectId: string, path: string, version?: number): Promise<void> => {
  const headers: Record<string, string> = {};
  if (version !== undefined) {
    headers["If-Match"] = String(version);
  }
  return request(`/api/projects/${projectId}/files?path=${encodeURIComponent(path)}`, {
    method: "DELETE",
    headers,
  });
};

export const fetchFileVersions = (projectId: string, path: string): Promise<FileVersionEntry[]> =>
  request(`/api/projects/${projectId}/files/versions?path=${encodeURIComponent(path)}`);

/* ---------- Snapshots ---------- */

export const fetchSnapshots = (projectId: string): Promise<Snapshot[]> =>
  request(`/api/projects/${projectId}/snapshots`);

export const createSnapshot = (projectId: string, label: string): Promise<Snapshot> =>
  request(`/api/projects/${projectId}/snapshots`, { method: "POST", body: { label } });

export const restoreSnapshot = (
  projectId: string,
  snapshotId: string,
): Promise<{ restored: boolean; changed_paths: string[] }> =>
  request(`/api/projects/${projectId}/snapshots/${snapshotId}/restore`, { method: "POST" });

export const fetchSnapshotDiff = (
  projectId: string,
  snapshotId: string,
  against: string = "head",
): Promise<SnapshotDiff> =>
  request(
    `/api/projects/${projectId}/snapshots/${snapshotId}/diff?against=${encodeURIComponent(against)}`,
  );

export const fetchSnapshotFile = (
  projectId: string,
  snapshotId: string,
  path: string,
): Promise<SnapshotFileContent> =>
  request(
    `/api/projects/${projectId}/snapshots/${snapshotId}/file?path=${encodeURIComponent(path)}`,
  );

/* ---------- Agent sessions ---------- */

export const fetchAgentSessions = (projectId: string): Promise<AgentSession[]> =>
  request(`/api/projects/${projectId}/agent/sessions`);

export const createAgentSession = (projectId: string, title?: string): Promise<AgentSession> =>
  request(`/api/projects/${projectId}/agent/sessions`, {
    method: "POST",
    body: title !== undefined ? { title } : {},
  });

export const fetchSessionMessages = (sessionId: string): Promise<AgentMessage[]> =>
  request(`/api/agent/sessions/${sessionId}/messages`);

export const sendSessionMessage = (sessionId: string, text: string): Promise<{ ok: boolean }> =>
  request(`/api/agent/sessions/${sessionId}/messages`, { method: "POST", body: { text } });

export const cancelSession = (sessionId: string): Promise<void> =>
  request(`/api/agent/sessions/${sessionId}/cancel`, { method: "POST" });

export const agentEventsUrl = (sessionId: string): string =>
  `/api/agent/sessions/${sessionId}/events`;

/* ---------- Executions ---------- */

export const startExecution = (
  projectId: string,
  command: string,
  kind: ExecutionKind,
): Promise<ExecutionCreated> =>
  request(`/api/projects/${projectId}/executions`, { method: "POST", body: { command, kind } });

export const cancelExecution = (runId: string): Promise<void> =>
  request(`/api/executions/${runId}/cancel`, { method: "POST" });

export const executionEventsUrl = (runId: string): string => `/api/executions/${runId}/events`;

/* ---------- Data providers ---------- */

export const fetchDataProviders = (): Promise<DataProvider[]> => request("/api/data/providers");

export const fetchCatalog = (filters?: {
  provider?: string;
  symbol?: string;
  schema?: string;
}): Promise<CatalogDataset[]> => {
  const params = new URLSearchParams();
  if (filters?.provider) params.set("provider", filters.provider);
  if (filters?.symbol) params.set("symbol", filters.symbol);
  if (filters?.schema) params.set("schema", filters.schema);
  const qs = params.toString();
  return request(`/api/data/catalog${qs ? `?${qs}` : ""}`);
};

export const fetchCatalogPreview = (datasetId: string, limit = 50): Promise<CatalogPreview> =>
  request(`/api/data/catalog/${datasetId}/preview?limit=${limit}`);

export const evictDataset = (datasetId: string): Promise<{ evicted: boolean }> =>
  request(`/api/data/catalog/${datasetId}`, { method: "DELETE" });

/* ---------- Copilot ---------- */

export async function uploadTradeLog(file: File): Promise<TradeLogUploadResponse> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch("/api/copilot/trade-logs", {
    method: "POST",
    body: form,
    cache: "no-store",
  });
  if (!res.ok) {
    let detail: unknown = null;
    try {
      detail = ((await res.json()) as { detail?: unknown }).detail;
    } catch {
      // keep null
    }
    throw new ApiError(res.status, detail);
  }
  return (await res.json()) as TradeLogUploadResponse;
}

export const fetchTradeLogs = (): Promise<TradeLogSummary[]> => request("/api/copilot/trade-logs");

export const setTradeLogMapping = (
  logId: string,
  mapping: Record<string, string>,
): Promise<TradeLogSummary> =>
  request(`/api/copilot/trade-logs/${logId}/mapping`, { method: "PUT", body: { mapping } });

export const createCopilotAnalysis = (
  logId: string,
  body: { seed?: number; n_sims?: number; regime_symbol?: string; ruleset?: Record<string, unknown> },
): Promise<CopilotAnalysis> =>
  request(`/api/copilot/trade-logs/${logId}/analyses`, { method: "POST", body });

export const fetchCopilotAnalyses = (logId: string): Promise<CopilotAnalysis[]> =>
  request(`/api/copilot/trade-logs/${logId}/analyses`);

export const fetchCopilotAnalysis = (analysisId: string): Promise<CopilotAnalysis> =>
  request(`/api/copilot/analyses/${analysisId}`);
