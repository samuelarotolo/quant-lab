"use client";

import { useState } from "react";
import styles from "./chat.module.css";

type Props = {
  isTurnRunning: boolean;
  isReady: boolean;
  onSend: (text: string) => void;
  onCancel: () => void;
};

export function MessageInput({ isTurnRunning, isReady, onSend, onCancel }: Props) {
  const [text, setText] = useState("");

  const canSend = isReady && !isTurnRunning && text.trim().length > 0;

  const send = () => {
    const trimmed = text.trim();
    if (!trimmed || !canSend) return;
    onSend(trimmed);
    setText("");
  };

  const handleKeyDown = (event: React.KeyboardEvent<HTMLTextAreaElement>) => {
    const isPlainEnter = event.key === "Enter" && !event.shiftKey && !event.metaKey && !event.ctrlKey;
    const isCmdEnter = event.key === "Enter" && (event.metaKey || event.ctrlKey);
    if (isPlainEnter || isCmdEnter) {
      event.preventDefault();
      send();
    }
  };

  return (
    <div className={styles.inputArea}>
      <textarea
        className={styles.inputTextarea}
        rows={3}
        value={text}
        placeholder={
          isTurnRunning ? "agent is working — wait or cancel…" : "Ask the agent… (Enter to send, Shift+Enter for newline)"
        }
        onChange={(event) => setText(event.target.value)}
        onKeyDown={handleKeyDown}
        disabled={isTurnRunning || !isReady}
        aria-label="Message to agent"
      />
      <div className={styles.inputActions}>
        <span className={styles.inputHint}>⏎ send · ⇧⏎ newline · ⌘⏎ send</span>
        {isTurnRunning ? (
          <button type="button" className={styles.cancelButton} onClick={onCancel}>
            ■ cancel
          </button>
        ) : (
          <button type="button" className={styles.sendButton} onClick={send} disabled={!canSend}>
            send ↵
          </button>
        )}
      </div>
    </div>
  );
}
