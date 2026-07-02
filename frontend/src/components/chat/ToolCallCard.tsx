"use client";

import { useState } from "react";
import styles from "./chat.module.css";

export type ToolCallCardStatus = "running" | "success" | "error" | "cancelled" | "done";

type Props = {
  name: string;
  input: Record<string, unknown>;
  status: ToolCallCardStatus;
  output: string;
  defaultOpen?: boolean;
};

const STATUS_LABEL: Record<ToolCallCardStatus, string> = {
  running: "running",
  success: "ok",
  error: "error",
  cancelled: "cancelled",
  done: "done",
};

export function ToolCallCard({ name, input, status, output, defaultOpen = false }: Props) {
  const [isOpen, setIsOpen] = useState(defaultOpen);

  const inputJson = JSON.stringify(input, null, 2);
  const isRunning = status === "running";

  return (
    <div className={styles.toolCard} data-status={status}>
      <button
        type="button"
        className={styles.toolHeader}
        onClick={() => setIsOpen((open) => !open)}
        aria-expanded={isOpen}
      >
        <span
          className={isRunning ? styles.toolSpinner : styles.toolDot}
          data-status={status}
          aria-hidden="true"
        />
        <span className={styles.toolName}>{name}</span>
        <span className={styles.toolStatus}>{STATUS_LABEL[status]}</span>
        <span className={styles.toolChevron} data-open={isOpen} aria-hidden="true">
          ▸
        </span>
      </button>
      {isOpen && (
        <div className={styles.toolBody}>
          <div className={styles.toolSection}>
            <span className={styles.toolSectionLabel}>input</span>
            <pre className={styles.toolPre}>{inputJson}</pre>
          </div>
          {output && (
            <div className={styles.toolSection}>
              <span className={styles.toolSectionLabel}>output</span>
              <pre className={styles.toolPre}>{output}</pre>
            </div>
          )}
          {!output && isRunning && (
            <div className={styles.toolSection}>
              <span className={styles.toolSectionLabel}>output</span>
              <pre className={styles.toolPre}>
                <span className={styles.toolWaiting}>waiting for output…</span>
              </pre>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
