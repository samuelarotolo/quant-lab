/**
 * Shared manual-execution flow: start a sandbox run, stream its output into
 * the terminal drawer, refresh the file tree on changes, and clean up the
 * SSE subscription when the run completes.
 */
import { executionEventsUrl, startExecution } from "@/lib/api";
import { subscribe, type SSESubscription } from "@/lib/sse";
import { useFileStore } from "@/lib/stores/fileStore";
import { useRunStore } from "@/lib/stores/runStore";
import type {
  ExecutionKind,
  FilesChangedEvent,
  RunCompletedEvent,
  RunOutputDeltaEvent,
} from "@/lib/types";

const STDERR_OPEN = "\x1b[38;5;203m";
const ANSI_RESET = "\x1b[0m";

export async function runInSandbox(
  projectId: string,
  command: string,
  kind: ExecutionKind,
): Promise<SSESubscription | null> {
  if (useRunStore.getState().activeRunId) return null;

  const { id } = await startExecution(projectId, command, kind);
  useRunStore.getState().startRun(id);

  const sub: SSESubscription = subscribe(executionEventsUrl(id), {
    "run.output.delta": (data) => {
      const event = data as RunOutputDeltaEvent;
      const chunk =
        event.stream === "stderr" ? `${STDERR_OPEN}${event.chunk}${ANSI_RESET}` : event.chunk;
      useRunStore.getState().write(chunk);
    },
    "files.changed": (data) => {
      const event = data as FilesChangedEvent;
      const files = useFileStore.getState();
      void files.loadTree();
      void files.reloadIfClean(event.paths);
    },
    "run.completed": (data) => {
      const event = data as RunCompletedEvent;
      useRunStore.getState().finishRun(event.exit_code, event.status);
      sub.unsubscribe();
    },
  });
  return sub;
}
