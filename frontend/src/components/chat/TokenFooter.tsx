"use client";

import type { AgentMessage, TokenUsage } from "@/lib/types";
import styles from "./chat.module.css";

type Props = {
  messages: AgentMessage[];
  lastTurnUsage: TokenUsage | null;
};

function addUsage(total: TokenUsage, usage: TokenUsage | null | undefined): TokenUsage {
  if (!usage) return total;
  return {
    input_tokens: (total.input_tokens ?? 0) + (usage.input_tokens ?? 0),
    output_tokens: (total.output_tokens ?? 0) + (usage.output_tokens ?? 0),
    cache_read_input_tokens:
      (total.cache_read_input_tokens ?? 0) + (usage.cache_read_input_tokens ?? 0),
    cache_creation_input_tokens:
      (total.cache_creation_input_tokens ?? 0) + (usage.cache_creation_input_tokens ?? 0),
  };
}

function formatCount(count: number): string {
  if (count >= 1_000_000) return `${(count / 1_000_000).toFixed(1)}m`;
  if (count >= 1_000) return `${(count / 1_000).toFixed(1)}k`;
  return String(count);
}

function cacheHitRate(usage: TokenUsage): number | null {
  const read = usage.cache_read_input_tokens ?? 0;
  const uncachedIn = (usage.input_tokens ?? 0) + (usage.cache_creation_input_tokens ?? 0);
  const denominator = read + uncachedIn;
  if (denominator === 0) return null;
  return Math.round((read / denominator) * 100);
}

function usageLine(usage: TokenUsage): string {
  const totalIn =
    (usage.input_tokens ?? 0) +
    (usage.cache_read_input_tokens ?? 0) +
    (usage.cache_creation_input_tokens ?? 0);
  return `${formatCount(totalIn)} in / ${formatCount(usage.output_tokens ?? 0)} out`;
}

/** Per-turn and per-session token accounting, incl. prompt-cache hit rate. */
export function TokenFooter({ messages, lastTurnUsage }: Props) {
  const sessionUsage = messages
    .filter((message) => message.role === "assistant")
    .reduce<TokenUsage>((total, message) => addUsage(total, message.token_usage), {});

  const hasSession = (sessionUsage.output_tokens ?? 0) > 0 || (sessionUsage.input_tokens ?? 0) > 0;
  if (!hasSession && !lastTurnUsage) return null;

  const hitRate = hasSession ? cacheHitRate(sessionUsage) : null;

  return (
    <div className={styles.tokenFooter} aria-label="token usage">
      <span>{lastTurnUsage ? `turn ${usageLine(lastTurnUsage)}` : " "}</span>
      {hasSession && (
        <span>
          session {usageLine(sessionUsage)}
          {hitRate !== null && (
            <>
              {" · "}
              <span className={styles.tokenCacheHit}>cache {hitRate}%</span>
            </>
          )}
        </span>
      )}
    </div>
  );
}
