"use client";

import ReactMarkdown from "react-markdown";
import { ToolCallCard } from "@/components/chat/ToolCallCard";
import type { ToolCallState } from "@/lib/stores/sessionStore";
import styles from "./chat.module.css";

type Props = {
  streamingText: string;
  toolCalls: Record<string, ToolCallState>;
  toolCallOrder: string[];
};

/** The in-flight assistant turn: streamed markdown + live tool calls. */
export function StreamingMessage({ streamingText, toolCalls, toolCallOrder }: Props) {
  return (
    <article className={styles.message} data-role="assistant" aria-label="assistant is responding">
      <span className={styles.messageRole}>agent</span>
      <div className={styles.messageBody}>
        {toolCallOrder.map((id) => {
          const call = toolCalls[id];
          if (!call) return null;
          return (
            <ToolCallCard
              key={id}
              name={call.name}
              input={call.input}
              status={call.status}
              output={call.output}
              defaultOpen={call.status === "running"}
            />
          );
        })}
        {streamingText && (
          <div className={styles.markdown}>
            <ReactMarkdown>{streamingText}</ReactMarkdown>
          </div>
        )}
        <span className={styles.streamCursor} aria-hidden="true" />
      </div>
    </article>
  );
}
