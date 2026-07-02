"use client";

import { useMemo, useState } from "react";
import { FileIcon, FolderIcon } from "@/components/files/fileIcons";
import { useFileStore } from "@/lib/stores/fileStore";
import type { FileMeta } from "@/lib/types";
import styles from "./files.module.css";

interface TreeNode {
  name: string;
  path: string;
  children: TreeNode[];
  meta: FileMeta | null;
}

/** Build a folder hierarchy from the backend's flat file list. */
function buildTree(files: FileMeta[]): TreeNode[] {
  const root: TreeNode = { name: "", path: "", children: [], meta: null };

  for (const file of files) {
    const segments = file.path.split("/").filter(Boolean);
    let node = root;
    let currentPath = "";
    segments.forEach((segment, index) => {
      currentPath = currentPath ? `${currentPath}/${segment}` : segment;
      const isLeaf = index === segments.length - 1;
      let child = node.children.find((entry) => entry.name === segment);
      if (!child) {
        child = { name: segment, path: currentPath, children: [], meta: isLeaf ? file : null };
        node.children = [...node.children, child];
      } else if (isLeaf) {
        child.meta = file;
      }
      node = child;
    });
  }

  const sortNodes = (nodes: TreeNode[]): TreeNode[] =>
    [...nodes]
      .sort((a, b) => {
        const aIsFolder = a.children.length > 0 || a.meta === null;
        const bIsFolder = b.children.length > 0 || b.meta === null;
        if (aIsFolder !== bIsFolder) return aIsFolder ? -1 : 1;
        return a.name.localeCompare(b.name);
      })
      .map((node) => ({ ...node, children: sortNodes(node.children) }));

  return sortNodes(root.children);
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes}b`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)}k`;
  return `${(bytes / (1024 * 1024)).toFixed(1)}m`;
}

type NodeRowProps = {
  node: TreeNode;
  depth: number;
  expanded: Set<string>;
  onToggle: (path: string) => void;
  onOpenFile: (path: string) => void;
  activePath: string | null;
};

function NodeRow({ node, depth, expanded, onToggle, onOpenFile, activePath }: NodeRowProps) {
  const isFolder = node.children.length > 0 || node.meta === null;
  const isOpen = expanded.has(node.path);
  const indent = { paddingLeft: `calc(${depth} * var(--space-3) + var(--space-2))` };

  if (isFolder) {
    return (
      <li>
        <button
          type="button"
          className={styles.row}
          style={indent}
          onClick={() => onToggle(node.path)}
          aria-expanded={isOpen}
        >
          <FolderIcon isOpen={isOpen} />
          <span className={styles.rowName}>{node.name}</span>
        </button>
        {isOpen && (
          <ul className={styles.nodeList}>
            {node.children.map((child) => (
              <NodeRow
                key={child.path}
                node={child}
                depth={depth + 1}
                expanded={expanded}
                onToggle={onToggle}
                onOpenFile={onOpenFile}
                activePath={activePath}
              />
            ))}
          </ul>
        )}
      </li>
    );
  }

  return (
    <li>
      <button
        type="button"
        className={styles.row}
        style={indent}
        data-active={activePath === node.path}
        onClick={() => onOpenFile(node.path)}
        title={node.path}
      >
        <FileIcon path={node.path} />
        <span className={styles.rowName}>{node.name}</span>
        {node.meta && <span className={styles.rowSize}>{formatBytes(node.meta.size_bytes)}</span>}
      </button>
    </li>
  );
}

export function FileExplorer() {
  const tree = useFileStore((state) => state.tree);
  const isTreeLoading = useFileStore((state) => state.isTreeLoading);
  const treeError = useFileStore((state) => state.treeError);
  const activePath = useFileStore((state) => state.activePath);
  const openFile = useFileStore((state) => state.openFile);
  const loadTree = useFileStore((state) => state.loadTree);

  const [expanded, setExpanded] = useState<Set<string>>(new Set());

  const nodes = useMemo(() => buildTree(tree), [tree]);

  const handleToggle = (path: string) => {
    setExpanded((previous) => {
      const next = new Set(previous);
      if (next.has(path)) {
        next.delete(path);
      } else {
        next.add(path);
      }
      return next;
    });
  };

  return (
    <div className={styles.explorer}>
      <header className={styles.explorerHeader}>
        <span className={styles.explorerTitle}>files</span>
        <button
          type="button"
          className={styles.refreshButton}
          onClick={() => void loadTree()}
          title="Refresh file tree"
        >
          ⟳
        </button>
      </header>

      <div className={styles.explorerBody}>
        {isTreeLoading && tree.length === 0 && <p className={styles.explorerNote}>loading…</p>}
        {treeError && (
          <p className={styles.explorerError} role="alert">
            {treeError}
          </p>
        )}
        {!isTreeLoading && !treeError && tree.length === 0 && (
          <div className={styles.explorerEmpty}>
            <p className={styles.explorerEmptyGlyph} aria-hidden="true">
              ▢
            </p>
            <p className={styles.explorerNote}>
              No files yet. Ask the agent to scaffold the project.
            </p>
          </div>
        )}
        <ul className={styles.nodeList}>
          {nodes.map((node) => (
            <NodeRow
              key={node.path}
              node={node}
              depth={0}
              expanded={expanded}
              onToggle={handleToggle}
              onOpenFile={(path) => void openFile(path)}
              activePath={activePath}
            />
          ))}
        </ul>
      </div>
    </div>
  );
}
