"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { Group, Panel, Separator, usePanelRef } from "react-resizable-panels";
import { AuthGuard } from "@/components/auth/AuthGuard";
import { ChatPane } from "@/components/chat/ChatPane";
import { DataCatalogPanel } from "@/components/data/DataCatalogPanel";
import { EditorPane } from "@/components/editor/EditorPane";
import { FileExplorer } from "@/components/files/FileExplorer";
import { SnapshotsPanel } from "@/components/snapshots/SnapshotsPanel";
import { RunTerminal } from "@/components/terminal/RunTerminal";
import { fetchProject } from "@/lib/api";
import { useFileStore } from "@/lib/stores/fileStore";
import { useRunStore } from "@/lib/stores/runStore";
import { useSessionStore } from "@/lib/stores/sessionStore";
import styles from "./workspace.module.css";

type WorkspaceProps = {
  projectId: string;
};

function Workspace({ projectId }: WorkspaceProps) {
  const [projectName, setProjectName] = useState<string | null>(null);
  const [isSnapshotsOpen, setIsSnapshotsOpen] = useState(false);
  const [isCatalogOpen, setIsCatalogOpen] = useState(false);
  const isTurnRunning = useSessionStore((state) => state.turnRunning);
  const isDrawerOpen = useRunStore((state) => state.isDrawerOpen);
  const setDrawerOpen = useRunStore((state) => state.setDrawerOpen);
  const terminalPanelRef = usePanelRef();

  useEffect(() => {
    void useFileStore.getState().init(projectId);
    fetchProject(projectId)
      .then((project) => setProjectName(project.name))
      .catch(() => setProjectName(null));
  }, [projectId]);

  // Keep the collapsible terminal drawer in sync with the run store
  // (runs auto-open it when output arrives).
  useEffect(() => {
    const panel = terminalPanelRef.current;
    if (!panel) return;
    if (isDrawerOpen && panel.isCollapsed()) {
      panel.expand();
    } else if (!isDrawerOpen && !panel.isCollapsed()) {
      panel.collapse();
    }
  }, [isDrawerOpen, terminalPanelRef]);

  return (
    <div className={styles.workspace}>
      <header className={styles.topbar}>
        <div className={styles.topbarLeft}>
          <Link href="/projects" className={styles.backLink}>
            ◂ projects
          </Link>
          <span className={styles.divider} aria-hidden="true" />
          <span className={styles.projectName}>{projectName ?? projectId}</span>
        </div>
        <div className={styles.topbarRight}>
          {isTurnRunning && (
            <span className={styles.agentBusy}>
              <span className={styles.agentBusyDot} aria-hidden="true" /> agent active
            </span>
          )}
          <button
            type="button"
            className={styles.drawerToggle}
            data-open={isCatalogOpen}
            onClick={() => setIsCatalogOpen(true)}
            aria-haspopup="dialog"
          >
            ⛁ data
          </button>
          <button
            type="button"
            className={styles.drawerToggle}
            data-open={isSnapshotsOpen}
            onClick={() => setIsSnapshotsOpen(true)}
            aria-haspopup="dialog"
          >
            ⧗ snapshots
          </button>
          <button
            type="button"
            className={styles.drawerToggle}
            data-open={isDrawerOpen}
            onClick={() => setDrawerOpen(!isDrawerOpen)}
            aria-pressed={isDrawerOpen}
          >
            ▤ terminal
          </button>
        </div>
      </header>

      {isSnapshotsOpen && (
        <SnapshotsPanel projectId={projectId} onClose={() => setIsSnapshotsOpen(false)} />
      )}

      {isCatalogOpen && <DataCatalogPanel onClose={() => setIsCatalogOpen(false)} />}

      <div className={styles.panels}>
        <Group orientation="horizontal" className={styles.groupFill}>
          <Panel id="chat" defaultSize="40%" minSize="24%" className={styles.panelFill}>
            <ChatPane projectId={projectId} />
          </Panel>
          <Separator className={styles.separator} />
          <Panel id="right" minSize="32%" className={styles.panelFill}>
            <Group orientation="vertical" className={styles.groupFill}>
              <Panel id="workbench" minSize="25%" className={styles.panelFill}>
                <Group orientation="horizontal" className={styles.groupFill}>
                  <Panel id="explorer" defaultSize="24%" minSize="12%" maxSize="45%" className={styles.panelFill}>
                    <FileExplorer />
                  </Panel>
                  <Separator className={styles.separator} />
                  <Panel id="editor" className={styles.panelFill}>
                    <EditorPane />
                  </Panel>
                </Group>
              </Panel>
              <Separator className={styles.separator} />
              <Panel
                id="terminal"
                panelRef={terminalPanelRef}
                collapsible
                defaultSize="32%"
                minSize="12%"
                className={styles.panelFill}
              >
                <RunTerminal projectId={projectId} />
              </Panel>
            </Group>
          </Panel>
        </Group>
      </div>
    </div>
  );
}

export default function WorkspacePage() {
  const params = useParams<{ projectId: string }>();

  return (
    <AuthGuard>
      <Workspace projectId={params.projectId} />
    </AuthGuard>
  );
}
