import { create } from "zustand";
import type {
  AgentMessage,
  AgentSession,
  TokenUsage,
  ToolCallCompletedEvent,
  ToolCallOutputDeltaEvent,
  ToolCallStartedEvent,
  TurnProgressEvent,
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
  streamingThinking: string;
  toolCalls: Record<string, ToolCallState>;
  toolCallOrder: string[];
  turnRunning: boolean;
  turnError: string | null;
  progress: TurnProgressEvent | null;
  lastTurnUsage: TokenUsage | null;

  setSessions: (sessions: AgentSession[]) => void;
  setActiveSession: (id: string | null) => void;
  setMessages: (messages: AgentMessage[]) => void;
  appendLocalUserMessage: (text: string) => void;
  turnStarted: () => void;
  appendStreamText: (text: string) => void;
  appendThinkingText: (text: string) => void;
  setProgress: (event: TurnProgressEvent) => void;
  toolCallStarted: (event: ToolCallStartedEvent) => void;
  toolCallOutput: (event: ToolCallOutputDeltaEvent) => void;
  toolCallCompleted: (event: ToolCallCompletedEvent) => void;
  iterationCompleted: () => void;
  turnCompleted: (usage?: TokenUsage | null) => void;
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
  streamingThinking: "",
  toolCalls: {} as Record<string, ToolCallState>,
  toolCallOrder: [] as string[],
  turnRunning: false,
  turnError: null as string | null,
  progress: null as TurnProgressEvent | null,
  lastTurnUsage: null as TokenUsage | null,
};

export const useSessionStore = create<SessionState>((set) => ({
  ...initialState,

  setSessions: (sessions) => set({ sessions }),

  setActiveSession: (id) =>
    set({
      activeSessionId: id,
      messages: [],
      streamingText: "",
      streamingThinking: "",
      toolCalls: {},
      toolCallOrder: [],
      turnRunning: false,
      turnError: null,
      progress: null,
      lastTurnUsage: null,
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
      streamingThinking: "",
      toolCalls: {},
      toolCallOrder: [],
      turnError: null,
      progress: null,
    }),

  appendStreamText: (text) => set((state) => ({ streamingText: state.streamingText + text })),

  appendThinkingText: (text) =>
    set((state) => ({ streamingThinking: state.streamingThinking + text })),

  setProgress: (event) =>
    set((state) => {
      // A new model iteration starts: streamed text/thinking from the previous
      // iteration is now represented by persisted tool cards; clear the
      // thinking buffer so it doesn't read as one endless monologue.
      if (state.progress && event.iteration > state.progress.iteration) {
        return { progress: event, streamingThinking: "" };
      }
      return { progress: event };
    }),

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

  // The finished iteration is now in the persisted transcript (ChatPane
  // refetches messages) — drop the live buffers so content isn't shown twice
  // and iterations don't concatenate into one unbroken blob.
  iterationCompleted: () =>
    set({
      streamingText: "",
      streamingThinking: "",
      toolCalls: {},
      toolCallOrder: [],
    }),

  turnCompleted: (usage) =>
    set((state) => ({
      turnRunning: false,
      streamingText: "",
      streamingThinking: "",
      toolCalls: {},
      toolCallOrder: [],
      progress: null,
      lastTurnUsage: usage ?? state.lastTurnUsage,
    })),

  turnErrored: (message) => set({ turnRunning: false, turnError: message }),

  clearTurnError: () => set({ turnError: null }),

  reset: () => set({ ...initialState }),
}));
