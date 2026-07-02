import { create } from "zustand";

export type RunStatus = "idle" | "running" | "done" | "error";

interface RunState {
  activeRunId: string | null;
  runStatus: RunStatus;
  /** Accumulated terminal output; RunTerminal writes incrementally from it. */
  buffer: string;
  /** Bumped on clear so the terminal knows to reset. */
  clearSeq: number;
  isDrawerOpen: boolean;

  write: (chunk: string) => void;
  clear: () => void;
  setDrawerOpen: (open: boolean) => void;
  startRun: (runId: string) => void;
  finishRun: (exitCode: number, status: string) => void;
  setActiveRun: (runId: string | null) => void;
}

export const useRunStore = create<RunState>((set) => ({
  activeRunId: null,
  runStatus: "idle",
  buffer: "",
  clearSeq: 0,
  isDrawerOpen: false,

  write: (chunk) =>
    set((state) => ({
      buffer: state.buffer + chunk,
      isDrawerOpen: true,
    })),

  clear: () => set((state) => ({ buffer: "", clearSeq: state.clearSeq + 1 })),

  setDrawerOpen: (open) => set({ isDrawerOpen: open }),

  startRun: (runId) =>
    set((state) => ({
      activeRunId: runId,
      runStatus: "running",
      isDrawerOpen: true,
      buffer: `${state.buffer}\r\n\x1b[38;5;242m── run ${runId} started ──\x1b[0m\r\n`,
    })),

  finishRun: (exitCode, status) =>
    set((state) => ({
      activeRunId: null,
      runStatus: exitCode === 0 ? "done" : "error",
      buffer: `${state.buffer}\r\n\x1b[38;5;242m── ${status} (exit ${exitCode}) ──\x1b[0m\r\n`,
    })),

  setActiveRun: (runId) => set({ activeRunId: runId }),
}));
