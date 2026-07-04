"use client";

import { useMemo, useState } from "react";
import ReactMarkdown from "react-markdown";
import { runInSandbox } from "@/lib/runExecution";
import { useRunStore } from "@/lib/stores/runStore";
import type { NotebookCell, NotebookDocument, NotebookOutput } from "@/lib/types";
import styles from "./notebook.module.css";

type Props = {
  path: string;
  /** Raw .ipynb file content (JSON). */
  content: string;
  projectId: string;
};

function joinSource(source: string | string[] | undefined): string {
  if (source === undefined) return "";
  return Array.isArray(source) ? source.join("") : source;
}

const ANSI_RX = /\x1b\[[0-9;]*m/g;

function stripAnsi(text: string): string {
  return text.replace(ANSI_RX, "");
}

function imageSource(data: Record<string, string | string[] | object>): string | null {
  const png = data["image/png"];
  if (typeof png === "string") return `data:image/png;base64,${png.trim()}`;
  if (Array.isArray(png)) return `data:image/png;base64,${png.join("").trim()}`;
  const svg = data["image/svg+xml"];
  if (typeof svg === "string" || Array.isArray(svg)) {
    const text = joinSource(svg as string | string[]);
    return `data:image/svg+xml;utf8,${encodeURIComponent(text)}`;
  }
  return null;
}

function CellOutput({ output }: { output: NotebookOutput }) {
  if (output.output_type === "stream") {
    return <pre className={styles.outputStream}>{joinSource(output.text)}</pre>;
  }
  if (output.output_type === "error") {
    const trace = (output.traceback ?? []).map(stripAnsi).join("\n");
    return (
      <pre className={styles.outputError}>
        {trace || `${output.ename}: ${output.evalue}`}
      </pre>
    );
  }
  // display_data / execute_result
  const data = output.data ?? {};
  const image = imageSource(data);
  if (image) {
    // data: URI from the notebook itself — next/image adds nothing here.
    // eslint-disable-next-line @next/next/no-img-element
    return <img className={styles.outputImage} src={image} alt="notebook output" />;
  }
  // Rendered pandas tables etc. arrive as text/html; show the plain-text
  // fallback instead of injecting markup (no sanitizer in this app).
  const plain = data["text/plain"];
  if (plain !== undefined) {
    return <pre className={styles.outputResult}>{joinSource(plain as string | string[])}</pre>;
  }
  return null;
}

function Cell({ cell }: { cell: NotebookCell }) {
  const source = joinSource(cell.source);
  if (cell.cell_type === "markdown") {
    return (
      <div className={styles.markdownCell}>
        <ReactMarkdown>{source}</ReactMarkdown>
      </div>
    );
  }
  if (cell.cell_type === "raw") {
    return <pre className={styles.rawCell}>{source}</pre>;
  }
  return (
    <div className={styles.codeCell}>
      <div className={styles.codeGutter}>[{cell.execution_count ?? " "}]</div>
      <div className={styles.codeMain}>
        <pre className={styles.codeSource}>{source}</pre>
        {(cell.outputs ?? []).map((output, index) => (
          <CellOutput key={index} output={output} />
        ))}
      </div>
    </div>
  );
}

/** Read-only .ipynb renderer with sandbox execution. */
export function NotebookViewer({ path, content, projectId }: Props) {
  const activeRunId = useRunStore((state) => state.activeRunId);
  const [runError, setRunError] = useState<string | null>(null);

  const notebook = useMemo<NotebookDocument | null>(() => {
    try {
      const parsed: unknown = JSON.parse(content);
      if (parsed !== null && typeof parsed === "object" && "cells" in parsed) {
        return parsed as NotebookDocument;
      }
      return null;
    } catch {
      return null;
    }
  }, [content]);

  const handleRun = async () => {
    setRunError(null);
    try {
      await runInSandbox(projectId, `-m quantlab.nbrun ${path}`, "python");
    } catch {
      setRunError("Failed to start the notebook run.");
    }
  };

  if (!notebook) {
    return (
      <div className={styles.notebookInvalid}>
        <p>Not a valid notebook file.</p>
        <pre className={styles.rawCell}>{content.slice(0, 2000)}</pre>
      </div>
    );
  }

  const codeCells = notebook.cells.filter((cell) => cell.cell_type === "code").length;

  return (
    <div className={styles.notebook}>
      <header className={styles.notebookHeader}>
        <span className={styles.notebookMeta}>
          {notebook.cells.length} cells · {codeCells} code · read-only render
        </span>
        <button
          type="button"
          className={styles.runNotebookButton}
          onClick={() => void handleRun()}
          disabled={Boolean(activeRunId)}
          title="Execute all cells in the sandbox and persist outputs"
        >
          {activeRunId ? "run in progress…" : "▶ run notebook"}
        </button>
      </header>
      {runError && (
        <p className={styles.notebookError} role="alert">
          {runError}
        </p>
      )}
      <div className={styles.cells}>
        {notebook.cells.map((cell, index) => (
          <Cell key={index} cell={cell} />
        ))}
      </div>
    </div>
  );
}
