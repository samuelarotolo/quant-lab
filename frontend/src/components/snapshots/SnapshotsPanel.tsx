"use client";

import { useCallback, useEffect, useState } from "react";
import { DiffEditor } from "@monaco-editor/react";
import { defineQuantLabTheme, languageForPath } from "@/components/editor/MonacoEditor";
import {
  createSnapshot,
  fetchFile,
  fetchSnapshotDiff,
  fetchSnapshotFile,
  fetchSnapshots,
  restoreSnapshot,
} from "@/lib/api";
import { useFileStore } from "@/lib/stores/fileStore";
import type { Snapshot, SnapshotDiff, SnapshotDiffEntry } from "@/lib/types";
import styles from "./snapshots.module.css";

type Props = {
  projectId: string;
  onClose: () => void;
};

type DiffSides = {
  path: string;
  original: string;
  modified: string;
  isBinary: boolean;
};

function formatWhen(iso: string): string {
  const date = new Date(iso);
  return date.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

const TRIGGER_LABELS: Record<string, string> = {
  manual: "manual",
  pre_execution: "pre-run",
  post_execution: "post-run",
  agent_turn: "agent",
};

/** Timeline of project snapshots with per-file diff vs current tree + restore. */
export function SnapshotsPanel({ projectId, onClose }: Props) {
  const [snapshots, setSnapshots] = useState<Snapshot[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [label, setLabel] = useState("");
  const [diff, setDiff] = useState<SnapshotDiff | null>(null);
  const [sides, setSides] = useState<DiffSides | null>(null);
  const [isDiffLoading, setIsDiffLoading] = useState(false);
  const [confirmingId, setConfirmingId] = useState<string | null>(null);
  const [isBusy, setIsBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      setSnapshots(await fetchSnapshots(projectId));
      setError(null);
    } catch {
      setError("Failed to load snapshots.");
    }
  }, [projectId]);

  useEffect(() => {
    void load();
  }, [load]);

  const handleCreate = async () => {
    setIsBusy(true);
    try {
      await createSnapshot(projectId, label.trim() || "manual snapshot");
      setLabel("");
      setNotice("Snapshot created.");
      await load();
    } catch {
      setError("Failed to create snapshot.");
    } finally {
      setIsBusy(false);
    }
  };

  const handleShowDiff = async (snapshotId: string) => {
    setIsDiffLoading(true);
    setSides(null);
    setNotice(null);
    try {
      setDiff(await fetchSnapshotDiff(projectId, snapshotId));
      setError(null);
    } catch {
      setError("Failed to compute diff.");
    } finally {
      setIsDiffLoading(false);
    }
  };

  const handleSelectEntry = async (entry: SnapshotDiffEntry) => {
    if (!diff) return;
    setIsDiffLoading(true);
    try {
      let original = "";
      let modified = "";
      let isBinary = false;

      if (entry.status !== "added") {
        const snapFile = await fetchSnapshotFile(projectId, diff.snapshot.id, entry.path);
        isBinary = snapFile.binary;
        original = snapFile.content ?? "";
      }
      if (entry.status !== "removed") {
        try {
          const headFile = await fetchFile(projectId, entry.path);
          modified = headFile.content;
        } catch {
          modified = ""; // deleted at HEAD since the diff was computed
        }
      }
      setSides({ path: entry.path, original, modified, isBinary });
      setError(null);
    } catch {
      setError(`Failed to load contents for ${entry.path}.`);
    } finally {
      setIsDiffLoading(false);
    }
  };

  const handleRestore = async (snapshotId: string) => {
    if (confirmingId !== snapshotId) {
      setConfirmingId(snapshotId);
      return;
    }
    setConfirmingId(null);
    setIsBusy(true);
    try {
      const result = await restoreSnapshot(projectId, snapshotId);
      const files = useFileStore.getState();
      void files.loadTree();
      void files.reloadIfClean(result.changed_paths);
      setNotice(
        result.changed_paths.length === 0
          ? "Already at this snapshot — nothing to change."
          : `Restored — ${result.changed_paths.length} file(s) changed.`,
      );
      setDiff(null);
      setSides(null);
      await load();
    } catch {
      setError("Restore failed.");
    } finally {
      setIsBusy(false);
    }
  };

  return (
    <div className={styles.overlay} role="dialog" aria-label="Project snapshots">
      <div className={styles.panel}>
        <header className={styles.header}>
          <span className={styles.title}>snapshots</span>
          <div className={styles.createRow}>
            <input
              className={styles.labelInput}
              value={label}
              onChange={(event) => setLabel(event.target.value)}
              placeholder="label (optional)"
              aria-label="Snapshot label"
              disabled={isBusy}
            />
            <button
              type="button"
              className={styles.createButton}
              onClick={() => void handleCreate()}
              disabled={isBusy}
            >
              + snapshot now
            </button>
          </div>
          <button type="button" className={styles.closeButton} onClick={onClose} aria-label="Close">
            ×
          </button>
        </header>

        {error && (
          <p className={styles.errorBanner} role="alert">
            {error}
          </p>
        )}
        {notice && <p className={styles.notice}>{notice}</p>}

        <div className={styles.body}>
          <ul className={styles.timeline} aria-label="Snapshot timeline">
            {snapshots.length === 0 && <li className={styles.emptyNote}>no snapshots yet</li>}
            {snapshots.map((snapshot) => (
              <li
                key={snapshot.id}
                className={styles.timelineItem}
                data-active={diff?.snapshot.id === snapshot.id}
              >
                <div className={styles.itemTop}>
                  <span className={styles.triggerBadge} data-trigger={snapshot.trigger}>
                    {TRIGGER_LABELS[snapshot.trigger] ?? snapshot.trigger}
                  </span>
                  <span className={styles.itemWhen}>{formatWhen(snapshot.created_at)}</span>
                </div>
                <div className={styles.itemLabel}>
                  {snapshot.label || <span className={styles.itemLabelFaint}>unlabeled</span>}
                  <span className={styles.itemFiles}> · {snapshot.file_count} files</span>
                </div>
                <div className={styles.itemActions}>
                  <button
                    type="button"
                    className={styles.itemButton}
                    onClick={() => void handleShowDiff(snapshot.id)}
                  >
                    diff vs current
                  </button>
                  <button
                    type="button"
                    className={styles.itemButtonDanger}
                    data-confirming={confirmingId === snapshot.id}
                    onClick={() => void handleRestore(snapshot.id)}
                    onBlur={() => setConfirmingId(null)}
                    disabled={isBusy}
                  >
                    {confirmingId === snapshot.id ? "confirm restore" : "restore"}
                  </button>
                </div>
              </li>
            ))}
          </ul>

          <div className={styles.diffArea}>
            {!diff && !isDiffLoading && (
              <p className={styles.diffPlaceholder}>
                Pick a snapshot and “diff vs current” to inspect changes before restoring.
              </p>
            )}
            {isDiffLoading && <p className={styles.diffPlaceholder}>loading…</p>}

            {diff && !isDiffLoading && (
              <>
                <div className={styles.diffEntries}>
                  {diff.entries.length === 0 && (
                    <p className={styles.diffPlaceholder}>identical to the current tree</p>
                  )}
                  {diff.entries.map((entry) => (
                    <button
                      key={entry.path}
                      type="button"
                      className={styles.diffEntry}
                      data-status={entry.status}
                      data-active={sides?.path === entry.path}
                      onClick={() => void handleSelectEntry(entry)}
                      title={`${entry.status} — snapshot vs current`}
                    >
                      <span className={styles.diffStatus}>{entry.status[0].toUpperCase()}</span>
                      <span className={styles.diffPath}>{entry.path}</span>
                    </button>
                  ))}
                </div>

                {sides && !sides.isBinary && (
                  <div className={styles.diffEditorHost}>
                    <DiffEditor
                      original={sides.original}
                      modified={sides.modified}
                      language={languageForPath(sides.path)}
                      theme="quantlab-dark"
                      beforeMount={defineQuantLabTheme}
                      options={{
                        readOnly: true,
                        renderSideBySide: true,
                        minimap: { enabled: false },
                        fontSize: 12,
                        fontFamily: "JetBrains Mono, ui-monospace, SFMono-Regular, monospace",
                        scrollBeyondLastLine: false,
                        automaticLayout: true,
                      }}
                    />
                  </div>
                )}
                {sides?.isBinary && (
                  <p className={styles.diffPlaceholder}>
                    <code>{sides.path}</code> is binary — no text diff.
                  </p>
                )}
              </>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
