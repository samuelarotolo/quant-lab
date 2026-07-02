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
  label: string;
  trigger: string;
  created_at: string;
}

/* ---------- Agent ---------- */

export interface AgentSession {
  id: string;
  title: string;
  model: string;
  status: string;
  created_at: string;
}

export interface TextBlock {
  type: "text";
  text: string;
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

export type ContentBlock = TextBlock | ToolUseBlock | ToolResultBlock;

export type MessageRole = "user" | "assistant";

export interface AgentMessage {
  id: string;
  seq: number;
  role: MessageRole;
  content: ContentBlock[];
  created_at: string;
}

/* ---------- Agent SSE events ---------- */

export type TurnStartedEvent = Record<string, never>;

export interface MessageDeltaEvent {
  text: string;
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
  usage?: Record<string, number>;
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

/* ---------- Data providers ---------- */

export interface DataProvider {
  name: string;
  configured: boolean;
  requires_paid_key: boolean;
  schemas: string[];
  hint: string;
}
