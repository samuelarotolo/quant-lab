"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { AuthGuard } from "@/components/auth/AuthGuard";
import { createProject, fetchDataProviders, fetchProjects, logout } from "@/lib/api";
import type { DataProvider, Project } from "@/lib/types";
import styles from "./projects.module.css";

function formatDate(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
}

function ProjectsScreen() {
  const router = useRouter();
  const [projects, setProjects] = useState<Project[] | null>(null);
  const [providers, setProviders] = useState<DataProvider[]>([]);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [isDialogOpen, setIsDialogOpen] = useState(false);
  const [newName, setNewName] = useState("");
  const [isCreating, setIsCreating] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);

  const loadProjects = useCallback(async () => {
    try {
      const list = await fetchProjects();
      setProjects(list);
      setLoadError(null);
    } catch {
      setLoadError("Could not load projects. Is the backend running?");
      setProjects([]);
    }
  }, []);

  useEffect(() => {
    void loadProjects();
    fetchDataProviders()
      .then(setProviders)
      .catch(() => setProviders([]));
  }, [loadProjects]);

  const handleCreate = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const name = newName.trim();
    if (!name || isCreating) return;
    setIsCreating(true);
    setCreateError(null);
    try {
      const project = await createProject(name);
      router.push(`/projects/${project.id}`);
    } catch {
      setCreateError("Failed to create project.");
      setIsCreating(false);
    }
  };

  const handleLogout = async () => {
    try {
      await logout();
    } finally {
      router.replace("/login");
    }
  };

  return (
    <div className={styles.page}>
      <header className={styles.topbar}>
        <span className={styles.wordmark}>
          quant-lab<span className={styles.accent}>_</span>
        </span>
        <div className={styles.topbarActions}>
          <Link className={styles.ghostButton} href="/copilot">
            ⌁ copilot
          </Link>
          <button className={styles.newButton} type="button" onClick={() => setIsDialogOpen(true)}>
            + New project
          </button>
          <button className={styles.ghostButton} type="button" onClick={handleLogout}>
            log out
          </button>
        </div>
      </header>

      <main className={styles.main}>
        <div className={styles.headingRow}>
          <h1 className={styles.heading}>Projects</h1>
          {projects !== null && (
            <span className={styles.count}>
              {projects.length} {projects.length === 1 ? "workspace" : "workspaces"}
            </span>
          )}
        </div>

        {loadError && (
          <p className={styles.loadError} role="alert">
            {loadError}
          </p>
        )}

        {projects === null && <p className={styles.loading}>loading projects…</p>}

        {projects !== null && projects.length === 0 && !loadError && (
          <section className={styles.empty}>
            <p className={styles.emptyGlyph} aria-hidden="true">
              ∅
            </p>
            <h2 className={styles.emptyTitle}>No projects yet</h2>
            <p className={styles.emptyBody}>
              A project is an isolated research workspace: files, agent sessions, and sandbox runs.
            </p>
            <button className={styles.newButton} type="button" onClick={() => setIsDialogOpen(true)}>
              + Create your first project
            </button>
          </section>
        )}

        {projects !== null && projects.length > 0 && (
          <ul className={styles.grid}>
            {projects.map((project) => (
              <li key={project.id}>
                <Link className={styles.card} href={`/projects/${project.id}`}>
                  <span className={styles.cardName}>{project.name}</span>
                  <span className={styles.cardSlug}>~/{project.slug}</span>
                  <span className={styles.cardMeta}>
                    <span>updated {formatDate(project.updated_at)}</span>
                    <span className={styles.cardArrow} aria-hidden="true">
                      →
                    </span>
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </main>

      <footer className={styles.providerStrip}>
        <span className={styles.providerLabel}>data providers</span>
        {providers.length === 0 && <span className={styles.providerNone}>none reported</span>}
        {providers.map((provider) => (
          <span
            key={provider.name}
            className={styles.providerBadge}
            data-configured={provider.configured}
            title={provider.hint || (provider.requires_paid_key ? "requires paid key" : "")}
          >
            <span className={styles.providerDot} aria-hidden="true" />
            {provider.name}
            {provider.requires_paid_key && <span className={styles.paidMark}>$</span>}
          </span>
        ))}
      </footer>

      {isDialogOpen && (
        <div
          className={styles.overlay}
          role="dialog"
          aria-modal="true"
          aria-labelledby="new-project-heading"
        >
          <div className={styles.dialog}>
            <h2 id="new-project-heading" className={styles.dialogTitle}>
              New project
            </h2>
            <form onSubmit={handleCreate} className={styles.dialogForm}>
              <label className={styles.dialogLabel} htmlFor="project-name">
                name
              </label>
              <input
                id="project-name"
                className={styles.dialogInput}
                autoFocus
                value={newName}
                onChange={(event) => setNewName(event.target.value)}
                placeholder="eth-momentum-research"
                disabled={isCreating}
              />
              {createError && (
                <p className={styles.loadError} role="alert">
                  {createError}
                </p>
              )}
              <div className={styles.dialogActions}>
                <button
                  className={styles.ghostButton}
                  type="button"
                  onClick={() => {
                    setIsDialogOpen(false);
                    setCreateError(null);
                  }}
                  disabled={isCreating}
                >
                  cancel
                </button>
                <button className={styles.newButton} type="submit" disabled={!newName.trim() || isCreating}>
                  {isCreating ? "creating…" : "create"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}

export default function ProjectsPage() {
  return (
    <AuthGuard>
      <ProjectsScreen />
    </AuthGuard>
  );
}
