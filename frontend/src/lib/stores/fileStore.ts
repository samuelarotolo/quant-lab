import { create } from "zustand";
import { fetchFile, fetchFileTree, FileConflictError, saveFile } from "@/lib/api";
import type { FileMeta } from "@/lib/types";

export interface OpenTab {
  path: string;
  content: string;
  version: number;
  mime: string;
  dirty: boolean;
  isBinary: boolean;
}

export interface ConflictState {
  path: string;
  localContent: string;
  currentVersion: number;
  currentContent: string;
}

interface FileState {
  projectId: string | null;
  tree: FileMeta[];
  isTreeLoading: boolean;
  treeError: string | null;
  openTabs: OpenTab[];
  activePath: string | null;
  conflict: ConflictState | null;
  saveError: string | null;

  init: (projectId: string) => Promise<void>;
  loadTree: () => Promise<void>;
  openFile: (path: string) => Promise<void>;
  closeTab: (path: string) => void;
  setActive: (path: string) => void;
  editContent: (path: string, content: string) => void;
  saveTab: (path: string) => Promise<void>;
  resolveConflictOverwrite: () => Promise<void>;
  resolveConflictTakeServer: () => void;
  dismissConflict: () => void;
  clearSaveError: () => void;
  reloadIfClean: (paths: string[]) => Promise<void>;
}

const TEXT_MIME_HINTS = ["text/", "application/json", "application/javascript", "application/xml"];
const BINARY_EXTENSIONS = [".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf", ".pkl", ".parquet", ".zip"];

function isBinaryFile(path: string, mime: string): boolean {
  const lower = path.toLowerCase();
  if (BINARY_EXTENSIONS.some((ext) => lower.endsWith(ext))) return true;
  if (!mime) return false;
  return !TEXT_MIME_HINTS.some((hint) => mime.startsWith(hint));
}

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : "Unexpected error";
}

export const useFileStore = create<FileState>((set, get) => ({
  projectId: null,
  tree: [],
  isTreeLoading: false,
  treeError: null,
  openTabs: [],
  activePath: null,
  conflict: null,
  saveError: null,

  init: async (projectId) => {
    set({
      projectId,
      tree: [],
      openTabs: [],
      activePath: null,
      conflict: null,
      saveError: null,
      treeError: null,
    });
    await get().loadTree();
  },

  loadTree: async () => {
    const { projectId } = get();
    if (!projectId) return;
    set({ isTreeLoading: true, treeError: null });
    try {
      const { tree } = await fetchFileTree(projectId);
      set({ tree, isTreeLoading: false });
    } catch (error: unknown) {
      set({ isTreeLoading: false, treeError: errorMessage(error) });
    }
  },

  openFile: async (path) => {
    const { projectId, openTabs, tree } = get();
    if (!projectId) return;

    const existing = openTabs.find((tab) => tab.path === path);
    if (existing) {
      set({ activePath: path });
      return;
    }

    const meta = tree.find((entry) => entry.path === path);
    const mime = meta?.mime ?? "";
    if (isBinaryFile(path, mime)) {
      const tab: OpenTab = {
        path,
        content: "",
        version: meta?.version ?? 0,
        mime,
        dirty: false,
        isBinary: true,
      };
      set((state) => ({ openTabs: [...state.openTabs, tab], activePath: path }));
      return;
    }

    try {
      const file = await fetchFile(projectId, path);
      const tab: OpenTab = {
        path: file.path,
        content: file.content,
        version: file.version,
        mime: file.mime,
        dirty: false,
        isBinary: false,
      };
      set((state) => ({ openTabs: [...state.openTabs, tab], activePath: path }));
    } catch (error: unknown) {
      set({ saveError: `Failed to open ${path}: ${errorMessage(error)}` });
    }
  },

  closeTab: (path) =>
    set((state) => {
      const remaining = state.openTabs.filter((tab) => tab.path !== path);
      let nextActive = state.activePath;
      if (state.activePath === path) {
        const closedIndex = state.openTabs.findIndex((tab) => tab.path === path);
        const neighbor = remaining[Math.min(closedIndex, remaining.length - 1)];
        nextActive = neighbor ? neighbor.path : null;
      }
      return { openTabs: remaining, activePath: nextActive };
    }),

  setActive: (path) => set({ activePath: path }),

  editContent: (path, content) =>
    set((state) => ({
      openTabs: state.openTabs.map((tab) =>
        tab.path === path ? { ...tab, content, dirty: true } : tab,
      ),
    })),

  saveTab: async (path) => {
    const { projectId, openTabs } = get();
    const tab = openTabs.find((entry) => entry.path === path);
    if (!projectId || !tab || tab.isBinary) return;

    try {
      const result = await saveFile(projectId, tab.path, tab.content, tab.version);
      set((state) => ({
        saveError: null,
        openTabs: state.openTabs.map((entry) =>
          entry.path === path ? { ...entry, version: result.version, dirty: false } : entry,
        ),
      }));
    } catch (error: unknown) {
      if (error instanceof FileConflictError) {
        set({
          conflict: {
            path,
            localContent: tab.content,
            currentVersion: error.conflict.current_version,
            currentContent: error.conflict.current_content,
          },
        });
        return;
      }
      set({ saveError: `Failed to save ${path}: ${errorMessage(error)}` });
    }
  },

  resolveConflictOverwrite: async () => {
    const { projectId, conflict } = get();
    if (!projectId || !conflict) return;
    try {
      // Retry with the server's current version so our content wins.
      const result = await saveFile(projectId, conflict.path, conflict.localContent, conflict.currentVersion);
      set((state) => ({
        conflict: null,
        saveError: null,
        openTabs: state.openTabs.map((tab) =>
          tab.path === conflict.path
            ? { ...tab, content: conflict.localContent, version: result.version, dirty: false }
            : tab,
        ),
      }));
    } catch (error: unknown) {
      if (error instanceof FileConflictError) {
        // Version moved again while the dialog was open — refresh the dialog.
        set({
          conflict: {
            ...conflict,
            currentVersion: error.conflict.current_version,
            currentContent: error.conflict.current_content,
          },
        });
        return;
      }
      set({ conflict: null, saveError: `Failed to overwrite ${conflict.path}: ${errorMessage(error)}` });
    }
  },

  resolveConflictTakeServer: () => {
    const { conflict } = get();
    if (!conflict) return;
    set((state) => ({
      conflict: null,
      openTabs: state.openTabs.map((tab) =>
        tab.path === conflict.path
          ? { ...tab, content: conflict.currentContent, version: conflict.currentVersion, dirty: false }
          : tab,
      ),
    }));
  },

  dismissConflict: () => set({ conflict: null }),

  clearSaveError: () => set({ saveError: null }),

  reloadIfClean: async (paths) => {
    const { projectId, openTabs } = get();
    if (!projectId) return;

    const toReload = openTabs.filter(
      (tab) => paths.includes(tab.path) && !tab.dirty && !tab.isBinary,
    );
    const reloaded = await Promise.all(
      toReload.map(async (tab) => {
        try {
          return await fetchFile(projectId, tab.path);
        } catch {
          return null; // file may have been deleted; tree refresh handles it
        }
      }),
    );

    set((state) => ({
      openTabs: state.openTabs.map((tab) => {
        const fresh = reloaded.find((file) => file !== null && file.path === tab.path);
        return fresh ? { ...tab, content: fresh.content, version: fresh.version, dirty: false } : tab;
      }),
    }));
  },
}));
