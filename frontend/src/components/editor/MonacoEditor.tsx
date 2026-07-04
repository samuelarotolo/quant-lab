"use client";

import Editor, { type Monaco, type OnMount } from "@monaco-editor/react";
import { extensionOf } from "@/components/files/fileIcons";
import styles from "./editor.module.css";

const LANGUAGE_BY_EXTENSION: Record<string, string> = {
  py: "python",
  md: "markdown",
  json: "json",
  ipynb: "json",
  ts: "typescript",
  tsx: "typescript",
  js: "javascript",
  jsx: "javascript",
  yml: "yaml",
  yaml: "yaml",
  sh: "shell",
  toml: "ini",
  html: "html",
  css: "css",
  sql: "sql",
};

export function languageForPath(path: string): string {
  return LANGUAGE_BY_EXTENSION[extensionOf(path)] ?? "plaintext";
}

/** Monaco theme matching src/styles/tokens.css (Monaco requires hex). */
export function defineQuantLabTheme(monaco: Monaco) {
  monaco.editor.defineTheme("quantlab-dark", {
    base: "vs-dark",
    inherit: true,
    rules: [
      { token: "comment", foreground: "5c6370", fontStyle: "italic" },
      { token: "keyword", foreground: "56e39f" },
      { token: "string", foreground: "d3b673" },
      { token: "number", foreground: "7fd1e8" },
      { token: "type", foreground: "8fb8ff" },
      { token: "function", foreground: "b8e986" },
    ],
    colors: {
      "editor.background": "#111318",
      "editor.foreground": "#e2e5e9",
      "editor.lineHighlightBackground": "#191c23",
      "editorLineNumber.foreground": "#4a5060",
      "editorLineNumber.activeForeground": "#8a93a5",
      "editorCursor.foreground": "#3ee68a",
      "editor.selectionBackground": "#1f3a2c",
      "editorIndentGuide.background1": "#22262f",
      "editorWidget.background": "#161920",
      "editorWidget.border": "#2a2f3a",
      "editorGutter.background": "#111318",
      "scrollbarSlider.background": "#2a2f3a80",
      "scrollbarSlider.hoverBackground": "#3a4150",
    },
  });
}

type Props = {
  path: string;
  value: string;
  onChange: (content: string) => void;
  onSave: () => void;
};

export function MonacoEditor({ path, value, onChange, onSave }: Props) {
  const handleMount: OnMount = (editor, monaco) => {
    editor.addCommand(monaco.KeyMod.CtrlCmd | monaco.KeyCode.KeyS, () => {
      onSave();
    });
  };

  return (
    <Editor
      path={path}
      language={languageForPath(path)}
      value={value}
      theme="quantlab-dark"
      beforeMount={defineQuantLabTheme}
      onMount={handleMount}
      onChange={(next) => onChange(next ?? "")}
      loading={<div className={styles.editorLoading}>loading editor…</div>}
      options={{
        fontFamily: "JetBrains Mono, ui-monospace, SFMono-Regular, monospace",
        fontSize: 13,
        lineHeight: 20,
        minimap: { enabled: false },
        scrollBeyondLastLine: false,
        renderLineHighlight: "line",
        padding: { top: 8 },
        automaticLayout: true,
        tabSize: 4,
        wordWrap: "off",
        smoothScrolling: true,
        cursorBlinking: "phase",
        fixedOverflowWidgets: true,
      }}
    />
  );
}
