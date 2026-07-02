import { create } from "zustand";
import type {
  AgentMessage,
  AgentSession,
  ToolCallCompletedEvent,
  ToolCallOutputDeltaEvent,
  ToolCallStartedEvent,
} from "@/lib/types";

export type ToolCallStatus = "running" | "success" | "error" | "cancelled";

export interface ToolCallState {
  id: string;
  toolUseId: string;
  name: string;
  input: Record<string, unknown>;
  status: ToolCallStatus;
  output: string;
}

interface SessionState {
  sessions: AgentSession[];
  activeSessionId: string | null;
  messages: AgentMessage[];
  streamingText: string;
  toolCalls: Record<string, ToolCallState>;
  toolCallOrder: string[];
  turnRunning: boolean;
  turnError: string | null;

  setSessions: (sessions: AgentSession[]) => void;
  setActiveSession: (id: string | null) => void;
  setMessages: (messages: AgentMessage[]) => void;
  appendLocalUserMessage: (text: string) => void;
  turnStarted: () => void;
  appendStreamText: (text: string) => void;
  toolCallStarted: (event: ToolCallStartedEvent) => void;
  toolCallOutput: (event: ToolCallOutputDeltaEvent) => void;
  toolCallCompleted: (event: ToolCallCompletedEvent) => void;
  turnCompleted: () => void;
  turnErrored: (message: string) => void;
  clearTurnError: () => void;
  reset: () => void;
}

function normalizeStatus(status: string): ToolCallStatus {
  if (status === "success" || status === "error" || status === "cancelled") {
    return status;
  }
  return status === "failed" ? "error" : "success";
}

const initialState = {
  sessions: [] as AgentSession[],
  activeSessionId: null as string | null,
  messages: [] as AgentMessage[],
  streamingText: "",
  toolCalls: {} as Record<string, ToolCallState>,
  toolCallOrder: [] as string[],
  turnRunning: false,
  turnError: null as string | null,
};

export const useSessionStore = create<SessionState>((set) => ({
  ...initialState,

  setSessions: (sessions) => set({ sessions }),

  setActiveSession: (id) =>
    set({
      activeSessionId: id,
      messages: [],
      streamingText: "",
      toolCalls: {},
      toolCallOrder: [],
      turnRunning: false,
      turnError: null,
    }),

  setMessages: (messages) => set({ messages }),

  appendLocalUserMessage: (text) =>
    set((state) => {
      const lastSeq = state.messages.length > 0 ? state.messages[state.messages.length - 1].seq : 0;
      const local: AgentMessage = {
        id: `local-${Date.now()}`,
        seq: lastSeq + 1,
        role: "user",
        content: [{ type: "text", text }],
        created_at: new Date().toISOString(),
      };
      return { messages: [...state.messages, local], turnError: null };
    }),

  turnStarted: () =>
    set({
      turnRunning: true,
      streamingText: "",
      toolCalls: {},
      toolCallOrder: [],
      turnError: null,
    }),

  appendStreamText: (text) => set((state) => ({ streamingText: state.streamingText + text })),

  toolCallStarted: (event) =>
    set((state) => ({
      toolCalls: {
        ...state.toolCalls,
        [event.tool_call_id]: {
          id: event.tool_call_id,
          toolUseId: event.tool_use_id,
          name: event.tool_name,
          input: event.input,
          status: "running",
          output: "",
        },
      },
      toolCallOrder: [...state.toolCallOrder, event.tool_call_id],
    })),

  toolCallOutput: (event) =>
    set((state) => {
      const existing = state.toolCalls[event.tool_call_id];
      if (!existing) return state;
      return {
        toolCalls: {
          ...state.toolCalls,
          [event.tool_call_id]: { ...existing, output: existing.output + event.chunk },
        },
      };
    }),

  toolCallCompleted: (event) =>
    set((state) => {
      const existing = state.toolCalls[event.tool_call_id];
      if (!existing) return state;
      return {
        toolCalls: {
          ...state.toolCalls,
          [event.tool_call_id]: {
            ...existing,
            status: normalizeStatus(event.status),
            output: event.output || existing.output,
          },
        },
      };
    }),

  turnCompleted: () =>
    set({ turnRunning: false, streamingText: "", toolCalls: {}, toolCallOrder: [] }),

  turnErrored: (message) => set({ turnRunning: false, turnError: message }),

  clearTurnError: () => set({ turnError: null }),

  reset: () => set({ ...initialState }),
}));
