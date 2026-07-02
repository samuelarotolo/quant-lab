"use client";

import { useEffect, useRef, useState } from "react";
import type { Terminal } from "@xterm/xterm";
import { cancelExecution, executionEventsUrl, startExecution } from "@/lib/api";
import { subscribe, type SSESubscription } from "@/lib/sse";
import { useRunStore } from "@/lib/stores/runStore";
import type { ExecutionKind, RunCompletedEvent, RunOutputDeltaEvent } from "@/lib/types";
import "@xterm/xterm/css/xterm.css";
import styles from "./terminal.module.css";

type Props = {
  projectId: string;
};

/** xterm needs CRLF; process output usually arrives with bare LF. */
function toCrlf(text: string): string {
  return text.replace(/\r?\n/g, "\r\n");
}

const XTERM_THEME = {
  background: "#111318",
  foreground: "#dfe3e8",
  cursor: "#3ee68a",
  selectionBackground: "#1f3a2c",
  black: "#181b21",
  red: "#e06c60",
  green: "#56e39f",
  yellow: "#d3b673",
  blue: "#8fb8ff",
  magenta: "#c792ea",
  cyan: "#7fd1e8",
  white: "#dfe3e8",
  brightBlack: "#4a5060",
};

export function RunTerminal({ projectId }: Props) {
  const containerRef = useRef<HTMLDivElement>(null);
  const termRef = useRef<Terminal | null>(null);
  const writtenLengthRef = useRef(0);
  const runSubRef = useRef<SSESubscription | null>(null);

  const activeRunId = useRunStore((state) => state.activeRunId);
  const runStatus = useRunStore((state) => state.runStatus);
  const clear = useRunStore((state) => state.clear);

  const [command, setCommand] = useState("");
  const [kind, setKind] = useState<ExecutionKind>("python");

  useEffect(() => {
    let isDisposed = false;
    let unsubscribeStore: (() => void) | null = null;
    let resizeObserver: ResizeObserver | null = null;

    (async () => {
      const [{ Terminal: XTerm }, { FitAddon }] = await Promise.all([
        import("@xterm/xterm"),
        import("@xterm/addon-fit"),
      ]);
      const host = containerRef.current;
      if (isDisposed || !host) return;

      const term = new XTerm({
        convertEol: false,
        cursorBlink: false,
        disableStdin: true,
        fontFamily: "JetBrains Mono, ui-monospace, SFMono-Regular, monospace",
        fontSize: 12,
        lineHeight: 1.35,
        theme: XTERM_THEME,
        scrollback: 20000,
      });
      const fitAddon = new FitAddon();
      term.loadAddon(fitAddon);
      term.open(host);
      fitAddon.fit();
      termRef.current = term;

      // Replay whatever is already buffered, then follow the store.
      const initial = useRunStore.getState();
      let lastClearSeq = initial.clearSeq;
      term.write(toCrlf(initial.buffer));
      writtenLengthRef.current = initial.buffer.length;

      unsubscribeStore = useRunStore.subscribe((state) => {
        if (state.clearSeq !== lastClearSeq) {
          lastClearSeq = state.clearSeq;
          term.reset();
          writtenLengthRef.current = 0;
        }
        if (state.buffer.length > writtenLengthRef.current) {
          term.write(toCrlf(state.buffer.slice(writtenLengthRef.current)));
          writtenLengthRef.current = state.buffer.length;
        }
      });

      resizeObserver = new ResizeObserver(() => {
        try {
          fitAddon.fit();
        } catch {
          // container may be mid-collapse; ignore
        }
      });
      resizeObserver.observe(host);
    })();

    return () => {
      isDisposed = true;
      unsubscribeStore?.();
      resizeObserver?.disconnect();
      termRef.current?.dispose();
      termRef.current = null;
    };
  }, []);

  // Close any run subscription on unmount.
  useEffect(() => {
    return () => {
      runSubRef.current?.unsubscribe();
      runSubRef.current = null;
    };
  }, []);

  const handleRun = async () => {
    const trimmed = command.trim();
    if (!trimmed || activeRunId) return;
    try {
      const { id } = await startExecution(projectId, trimmed, kind);
      useRunStore.getState().startRun(id);
      runSubRef.current = subscribe(executionEventsUrl(id), {
        "run.output.delta": (data) => {
          const event = data as RunOutputDeltaEvent;
          const chunk =
            event.stream === "stderr" ? `\x1b[38;5;203m${event.chunk}\x1b[0m` : event.chunk;
          useRunStore.getState().write(chunk);
        },
        "run.completed": (data) => {
          const event = data as RunCompletedEvent;
          useRunStore.getState().finishRun(event.exit_code, event.status);
          runSubRef.current?.unsubscribe();
          runSubRef.current = null;
        },
      });
      setCommand("");
    } catch {
      useRunStore.getState().write("\r\n\x1b[38;5;203m[failed to start run]\x1b[0m\r\n");
    }
  };

  const handleCancel = () => {
    if (!activeRunId) return;
    cancelExecution(activeRunId).catch(() => {
      useRunStore.getState().write("\r\n\x1b[38;5;203m[failed to cancel run]\x1b[0m\r\n");
    });
  };

  const handleCommandKeyDown = (event: React.KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "Enter") {
      event.preventDefault();
      void handleRun();
    }
  };

  return (
    <div className={styles.terminal}>
      <header className={styles.terminalHeader}>
        <div className={styles.terminalHeaderLeft}>
          <span className={styles.terminalTitle}>output</span>
          <span className={styles.runDot} data-status={runStatus} aria-hidden="true" />
          {activeRunId && <span className={styles.runId}>run {activeRunId}</span>}
        </div>
        <div className={styles.terminalControls}>
          <select
            className={styles.kindSelect}
            value={kind}
            onChange={(event) => setKind(event.target.value as ExecutionKind)}
            aria-label="Execution kind"
            disabled={Boolean(activeRunId)}
          >
            <option value="python">python</option>
            <option value="shell">shell</option>
          </select>
          <input
            className={styles.commandInput}
            value={command}
            onChange={(event) => setCommand(event.target.value)}
            onKeyDown={handleCommandKeyDown}
            placeholder={kind === "python" ? "src/backtest.py" : "ls -la"}
            aria-label="Command to run"
            disabled={Boolean(activeRunId)}
          />
          {activeRunId ? (
            <button type="button" className={styles.cancelRunButton} onClick={handleCancel}>
              ■ cancel
            </button>
          ) : (
            <button
              type="button"
              className={styles.runButton}
              onClick={() => void handleRun()}
              disabled={!command.trim()}
            >
              ▶ run
            </button>
          )}
          <button type="button" className={styles.clearButton} onClick={clear} title="Clear terminal">
            clear
          </button>
        </div>
      </header>
      <div className={styles.terminalHost} ref={containerRef} />
    </div>
  );
}
