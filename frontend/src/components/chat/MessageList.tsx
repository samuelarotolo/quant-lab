"use client";

import { useMemo } from "react";
import ReactMarkdown from "react-markdown";
import { ToolCallCard } from "@/components/chat/ToolCallCard";
import type { AgentMessage, ContentBlock } from "@/lib/types";
import styles from "./chat.module.css";

type Props = {
  messages: AgentMessage[];
};

function toolResultToString(content: unknown): string {
  if (typeof content === "string") return content;
  if (Array.isArray(content)) {
    return content
      .map((block: unknown) => {
        if (block !== null && typeof block === "object" && "text" in block) {
          return String((block as { text: unknown }).text);
        }
        return JSON.stringify(block);
      })
      .join("\n");
  }
  if (content === null || content === undefined) return "";
  return JSON.stringify(content, null, 2);
}

/** Map tool_use_id → stringified tool_result content across all messages. */
function buildToolResultMap(messages: AgentMessage[]): Map<string, string> {
  const map = new Map<string, string>();
  for (const message of messages) {
    for (const block of message.content) {
      if (block.type === "tool_result") {
        map.set(block.tool_use_id, toolResultToString(block.content));
      }
    }
  }
  return map;
}

function renderBlock(
  block: ContentBlock,
  key: string,
  toolResults: Map<string, string>,
): React.ReactNode {
  if (block.type === "text") {
    if (!block.text.trim()) return null;
    return (
      <div key={key} className={styles.markdown}>
        <ReactMarkdown>{block.text}</ReactMarkdown>
      </div>
    );
  }
  if (block.type === "thinking") {
    if (!block.thinking.trim()) return null;
    return (
      <details key={key} className={styles.thinkingDetails}>
        <summary className={styles.thinkingSummary}>thinking</summary>
        <div className={styles.thinkingText}>{block.thinking}</div>
      </details>
    );
  }
  if (block.type === "tool_use") {
    return (
      <ToolCallCard
        key={key}
        name={block.name}
        input={block.input}
        status="done"
        output={toolResults.get(block.id) ?? ""}
      />
    );
  }
  // tool_result blocks render inside their ToolCallCard, not standalone.
  return null;
}

export function MessageList({ messages }: Props) {
  const toolResults = useMemo(() => buildToolResultMap(messages), [messages]);

  const visible = messages.filter((message) =>
    message.content.some(
      (block) => block.type !== "tool_result" && (block.type !== "text" || block.text.trim()),
    ),
  );

  return (
    <>
      {visible.map((message) => (
        <article
          key={message.id}
          className={styles.message}
          data-role={message.role}
          aria-label={`${message.role} message`}
        >
          <span className={styles.messageRole}>
            {message.role === "user" ? "you" : "agent"}
          </span>
          <div className={styles.messageBody}>
            {message.content.map((block, index) =>
              renderBlock(block, `${message.id}-${index}`, toolResults),
            )}
          </div>
        </article>
      ))}
    </>
  );
}
