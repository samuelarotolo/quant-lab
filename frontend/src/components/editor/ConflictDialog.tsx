"use client";

import { useFileStore } from "@/lib/stores/fileStore";
import styles from "./editor.module.css";

/**
 * Shown when a PUT with If-Match returns 409: the file changed on the
 * server (usually the agent wrote it) while the local tab was dirty.
 */
export function ConflictDialog() {
  const conflict = useFileStore((state) => state.conflict);
  const resolveOverwrite = useFileStore((state) => state.resolveConflictOverwrite);
  const resolveTakeServer = useFileStore((state) => state.resolveConflictTakeServer);
  const dismiss = useFileStore((state) => state.dismissConflict);

  if (!conflict) return null;

  return (
    <div className={styles.conflictOverlay} role="dialog" aria-modal="true" aria-labelledby="conflict-heading">
      <div className={styles.conflictDialog}>
        <header className={styles.conflictHeader}>
          <h2 id="conflict-heading" className={styles.conflictTitle}>
            Version conflict
          </h2>
          <p className={styles.conflictSubtitle}>
            <code>{conflict.path}</code> changed on the server (now v{conflict.currentVersion}) while
            you were editing.
          </p>
        </header>

        <div className={styles.conflictColumns}>
          <section className={styles.conflictColumn} aria-label="Server version">
            <span className={styles.conflictColumnLabel}>server · v{conflict.currentVersion}</span>
            <pre className={styles.conflictPre}>{conflict.currentContent}</pre>
          </section>
          <section className={styles.conflictColumn} aria-label="Your local version">
            <span className={styles.conflictColumnLabel}>yours · unsaved</span>
            <pre className={styles.conflictPre}>{conflict.localContent}</pre>
          </section>
        </div>

        <footer className={styles.conflictActions}>
          <button type="button" className={styles.conflictGhost} onClick={dismiss}>
            cancel
          </button>
          <button type="button" className={styles.conflictTakeServer} onClick={resolveTakeServer}>
            take server
          </button>
          <button type="button" className={styles.conflictOverwrite} onClick={() => void resolveOverwrite()}>
            overwrite with mine
          </button>
        </footer>
      </div>
    </div>
  );
}
