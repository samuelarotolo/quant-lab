/** Shared API types for the quant-lab backend contract. */

/* ---------- Auth ---------- */

export interface AuthMe {
  authenticated: boolean;
}

/* ---------- Projects ---------- */

export interface Project {
  id: string;
  name: string;
  slug: string;
  settings: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

/* ---------- Files ---------- */

export interface FileMeta {
  path: string;
  size_bytes: number;
  mime: string;
  version: number;
  updated_by: string;
  updated_at: string;
}

export interface FileTreeResponse {
  tree: FileMeta[];
}

export interface FileContent {
  path: string;
  content: string;
  version: number;
  mime: string;
}

export interface FileSaveResult {
  path: string;
  version: number;
}

export interface FileVersionEntry {
  version: number;
  created_by: string;
  created_at: string;
  deleted: boolean;
}

export interface FileConflictDetail {
  current_version: number;
  current_content: string;
}

/* ---------- Snapshots ---------- */

export interface Snapshot {
  id: string;
  label: string | null;
  trigger: string;
  file_count: number;
  created_at: string;
}

export type SnapshotDiffStatus = "added" | "removed" | "modified";

export interface SnapshotDiffEntry {
  path: string;
  status: SnapshotDiffStatus;
}

export interface SnapshotDiff {
  snapshot: Snapshot;
  against: string;
  entries: SnapshotDiffEntry[];
}

export interface SnapshotFileContent {
  path: string;
  binary: boolean;
  size_bytes: number;
  content: string | null;
}

/* ---------- Agent ---------- */

export interface AgentSession {
  id: string;
  title: string;
  model: string;
  status: string;
  created_at: string;
}

export interface TokenUsage {
  input_tokens?: number;
  output_tokens?: number;
  cache_read_input_tokens?: number;
  cache_creation_input_tokens?: number;
}

export interface TextBlock {
  type: "text";
  text: string;
}

export interface ThinkingBlock {
  type: "thinking";
  thinking: string;
}

export interface ToolUseBlock {
  type: "tool_use";
  id: string;
  name: string;
  input: Record<string, unknown>;
}

export interface ToolResultBlock {
  type: "tool_result";
  tool_use_id: string;
  content: unknown;
}

export type ContentBlock = TextBlock | ThinkingBlock | ToolUseBlock | ToolResultBlock;

export type MessageRole = "user" | "assistant";

export interface AgentMessage {
  id: string;
  seq: number;
  role: MessageRole;
  content: ContentBlock[];
  token_usage?: TokenUsage | null;
  created_at: string;
}

/* ---------- Agent SSE events ---------- */

export type TurnStartedEvent = Record<string, never>;

export interface MessageDeltaEvent {
  text: string;
}

export interface ThinkingDeltaEvent {
  text: string;
}

export interface TurnProgressEvent {
  iteration: number;
  max: number;
}

export interface ToolCallStartedEvent {
  tool_call_id: string;
  tool_use_id: string;
  tool_name: string;
  input: Record<string, unknown>;
}

export interface ToolCallOutputDeltaEvent {
  tool_call_id: string;
  chunk: string;
}

export interface ToolCallCompletedEvent {
  tool_call_id: string;
  status: string;
  output: string;
}

export interface FilesChangedEvent {
  paths: string[];
}

export interface TurnCompletedEvent {
  usage?: TokenUsage | null;
}

/* ---------- Notebooks ---------- */

export interface NotebookOutput {
  output_type: "stream" | "display_data" | "execute_result" | "error";
  name?: string;
  text?: string | string[];
  data?: Record<string, string | string[] | object>;
  ename?: string;
  evalue?: string;
  traceback?: string[];
}

export interface NotebookCell {
  cell_type: "code" | "markdown" | "raw";
  source: string | string[];
  execution_count?: number | null;
  outputs?: NotebookOutput[];
}

export interface NotebookDocument {
  cells: NotebookCell[];
  nbformat: number;
}

export interface TurnErrorEvent {
  message: string;
}

/* ---------- Executions ---------- */

export type ExecutionKind = "python" | "shell";

export interface ExecutionCreated {
  id: string;
}

export interface RunOutputDeltaEvent {
  stream: "stdout" | "stderr";
  chunk: string;
}

export interface RunCompletedEvent {
  exit_code: number;
  status: string;
}

/* ---------- Data providers & catalog ---------- */

export interface DataProvider {
  name: string;
  configured: boolean;
  requires_paid_key: boolean;
  schemas: string[];
  hint: string;
}

export interface CatalogDataset {
  id: string;
  provider: string;
  symbol: string;
  schema: string;
  granularity: string | null;
  partition_key: string;
  start_ts: string | null;
  end_ts: string | null;
  row_count: number;
  s3_key: string;
  fetched_at: string;
}

/* ---------- Copilot ---------- */

export interface TradeLogSummary {
  id: string;
  name: string;
  original_filename: string;
  column_mapping: Record<string, string> | null;
  row_count: number;
  is_mapped: boolean;
  meta: Record<string, unknown>;
  created_at: string;
}

export interface TradeLogUploadResponse extends TradeLogSummary {
  columns: string[];
  sample: Record<string, string>[];
  suggested_mapping: Record<string, string>;
}

export interface PercentileSet {
  p5: number;
  p25: number;
  p50: number;
  p75: number;
  p95: number;
}

export interface MonteCarloResult {
  method: string;
  n_sims: number;
  total_pnl: PercentileSet;
  max_drawdown: PercentileSet;
  frac_profitable: number;
}

export interface CopilotReport {
  version: number;
  seed: number;
  n_sims: number;
  metrics: Record<string, number | null>;
  grade: {
    letter: string;
    score: number;
    subscores: Record<string, number>;
    notes: string[];
  };
  regimes: {
    reference_symbol?: string;
    by_regime?: Record<string, Record<string, number | null>>;
    error?: string;
  } | null;
  monte_carlo: { plain: MonteCarloResult; regime_aware: MonteCarloResult };
  correlations: { feature: string; pearson_r: number; p_value: number; n: number }[];
  prop_firm: {
    ruleset: Record<string, number | string>;
    n_sims: number;
    p_pass: number;
    p_bust: number;
    p_timeout: number;
    days_to_pass: PercentileSet | null;
    expected_payout_given_pass: number;
    payout_given_pass: PercentileSet | null;
    ev_per_attempt: number;
    caveats: string[];
  };
}

export interface CopilotAnalysis {
  id: string;
  trade_log_id: string;
  params: Record<string, unknown>;
  seed: number;
  status: "queued" | "running" | "succeeded" | "failed";
  error: string | null;
  result?: CopilotReport | null;
  created_at: string;
  finished_at: string | null;
}

export interface CatalogPreview {
  dataset: CatalogDataset;
  columns: string[];
  rows: (string | number | null)[][];
  total_rows: number;
  size_bytes: number;
}
