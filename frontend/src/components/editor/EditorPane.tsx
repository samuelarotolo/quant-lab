"use client";

import { useEffect } from "react";
import { ConflictDialog } from "@/components/editor/ConflictDialog";
import { MonacoEditor } from "@/components/editor/MonacoEditor";
import { FileIcon } from "@/components/files/fileIcons";
import { NotebookViewer } from "@/components/notebook/NotebookViewer";
import { useFileStore } from "@/lib/stores/fileStore";
import styles from "./editor.module.css";

function isNotebook(path: string): boolean {
  return path.toLowerCase().endsWith(".ipynb");
}

function tabLabel(path: string): string {
  return path.split("/").pop() ?? path;
}

export function EditorPane() {
  const projectId = useFileStore((state) => state.projectId);
  const openTabs = useFileStore((state) => state.openTabs);
  const activePath = useFileStore((state) => state.activePath);
  const setActive = useFileStore((state) => state.setActive);
  const closeTab = useFileStore((state) => state.closeTab);
  const editContent = useFileStore((state) => state.editContent);
  const saveTab = useFileStore((state) => state.saveTab);
  const saveError = useFileStore((state) => state.saveError);
  const clearSaveError = useFileStore((state) => state.clearSaveError);

  const activeTab = openTabs.find((tab) => tab.path === activePath) ?? null;

  // Global ⌘S / Ctrl+S — Monaco handles it when focused; this covers the rest.
  useEffect(() => {
    const handler = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "s") {
        event.preventDefault();
        const { activePath: current } = useFileStore.getState();
        if (current) void useFileStore.getState().saveTab(current);
      }
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, []);

  return (
    <div className={styles.editorPane}>
      <div className={styles.tabBar} role="tablist" aria-label="Open files">
        {openTabs.length === 0 && <span className={styles.tabBarEmpty}>no file open</span>}
        {openTabs.map((tab) => (
          <div
            key={tab.path}
            className={styles.tab}
            data-active={tab.path === activePath}
            role="tab"
            aria-selected={tab.path === activePath}
          >
            <button
              type="button"
              className={styles.tabButton}
              onClick={() => setActive(tab.path)}
              title={tab.path}
            >
              <FileIcon path={tab.path} />
              <span className={styles.tabName}>{tabLabel(tab.path)}</span>
              {tab.dirty && <span className={styles.dirtyDot} aria-label="unsaved changes" />}
            </button>
            <button
              type="button"
              className={styles.tabClose}
              onClick={() => closeTab(tab.path)}
              aria-label={`Close ${tabLabel(tab.path)}`}
            >
              ×
            </button>
          </div>
        ))}
      </div>

      {saveError && (
        <div className={styles.saveError} role="alert">
          <span>{saveError}</span>
          <button type="button" className={styles.saveErrorDismiss} onClick={clearSaveError}>
            dismiss
          </button>
        </div>
      )}

      <div className={styles.editorHost}>
        {!activeTab && (
          <div className={styles.editorEmpty}>
            <p className={styles.editorEmptyGlyph} aria-hidden="true">
              ◱
            </p>
            <p className={styles.editorEmptyTitle}>No file open</p>
            <p className={styles.editorEmptyBody}>
              Pick a file from the explorer. <kbd>⌘S</kbd> saves with optimistic version checks.
            </p>
          </div>
        )}

        {activeTab && activeTab.isBinary && (
          <div className={styles.editorEmpty}>
            <p className={styles.editorEmptyGlyph} aria-hidden="true">
              ▦
            </p>
            <p className={styles.editorEmptyTitle}>Binary file</p>
            <p className={styles.editorEmptyBody}>
              <code>{activeTab.path}</code> ({activeTab.mime || "unknown type"}) can&apos;t be edited
              here yet.
            </p>
          </div>
        )}

        {activeTab && !activeTab.isBinary && isNotebook(activeTab.path) && projectId && (
          <NotebookViewer
            path={activeTab.path}
            content={activeTab.content}
            projectId={projectId}
          />
        )}

        {activeTab && !activeTab.isBinary && !isNotebook(activeTab.path) && (
          <MonacoEditor
            path={activeTab.path}
            value={activeTab.content}
            onChange={(content) => editContent(activeTab.path, content)}
            onSave={() => void saveTab(activeTab.path)}
          />
        )}
      </div>

      <ConflictDialog />
    </div>
  );
}
