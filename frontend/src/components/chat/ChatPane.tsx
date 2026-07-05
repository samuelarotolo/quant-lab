"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { MessageInput } from "@/components/chat/MessageInput";
import { MessageList } from "@/components/chat/MessageList";
import { StreamingMessage } from "@/components/chat/StreamingMessage";
import { TokenFooter } from "@/components/chat/TokenFooter";
import {
  agentEventsUrl,
  cancelSession,
  createAgentSession,
  fetchAgentSessions,
  fetchSessionMessages,
  sendSessionMessage,
} from "@/lib/api";
import { subscribe, type SSESubscription } from "@/lib/sse";
import { useFileStore } from "@/lib/stores/fileStore";
import { useRunStore } from "@/lib/stores/runStore";
import { useSessionStore } from "@/lib/stores/sessionStore";
import type {
  FilesChangedEvent,
  MessageDeltaEvent,
  ThinkingDeltaEvent,
  ToolCallCompletedEvent,
  ToolCallOutputDeltaEvent,
  ToolCallStartedEvent,
  TurnCompletedEvent,
  TurnErrorEvent,
  TurnProgressEvent,
} from "@/lib/types";
import styles from "./chat.module.css";

type Props = {
  projectId: string;
};

function pickMostRecent<T extends { created_at: string }>(items: T[]): T {
  return items.reduce((latest, item) =>
    new Date(item.created_at).getTime() > new Date(latest.created_at).getTime() ? item : latest,
  );
}

export function ChatPane({ projectId }: Props) {
  const sessions = useSessionStore((state) => state.sessions);
  const activeSessionId = useSessionStore((state) => state.activeSessionId);
  const messages = useSessionStore((state) => state.messages);
  const streamingText = useSessionStore((state) => state.streamingText);
  const streamingThinking = useSessionStore((state) => state.streamingThinking);
  const toolCalls = useSessionStore((state) => state.toolCalls);
  const toolCallOrder = useSessionStore((state) => state.toolCallOrder);
  const isTurnRunning = useSessionStore((state) => state.turnRunning);
  const turnError = useSessionStore((state) => state.turnError);
  const progress = useSessionStore((state) => state.progress);
  const lastTurnUsage = useSessionStore((state) => state.lastTurnUsage);

  const [bootError, setBootError] = useState<string | null>(null);
  const [isReady, setIsReady] = useState(false);
  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let isDisposed = false;
    let sub: SSESubscription | null = null;

    useSessionStore.getState().reset();
    setIsReady(false);
    setBootError(null);

    const openEventStream = (sessionId: string) => {
      const store = () => useSessionStore.getState();
      sub = subscribe(agentEventsUrl(sessionId), {
        "turn.started": () => store().turnStarted(),
        "message.delta": (data) => store().appendStreamText((data as MessageDeltaEvent).text),
        "thinking.delta": (data) =>
          store().appendThinkingText((data as ThinkingDeltaEvent).text),
        "turn.progress": (data) => store().setProgress(data as TurnProgressEvent),
        "tool_call.started": (data) => store().toolCallStarted(data as ToolCallStartedEvent),
        "tool_call.output.delta": (data) => {
          const event = data as ToolCallOutputDeltaEvent;
          store().toolCallOutput(event);
          useRunStore.getState().write(event.chunk);
        },
        "tool_call.completed": (data) => store().toolCallCompleted(data as ToolCallCompletedEvent),
        "iteration.completed": () => {
          store().iterationCompleted();
          fetchSessionMessages(sessionId)
            .then((fresh) => {
              if (!isDisposed) store().setMessages(fresh);
            })
            .catch(() => {
              // next iteration.completed / turn.completed will retry
            });
        },
        "files.changed": (data) => {
          const event = data as FilesChangedEvent;
          const files = useFileStore.getState();
          void files.loadTree();
          void files.reloadIfClean(event.paths);
        },
        "turn.completed": (data) => {
          const usage = (data as TurnCompletedEvent).usage ?? null;
          fetchSessionMessages(sessionId)
            .then((fresh) => {
              if (isDisposed) return;
              store().setMessages(fresh);
              store().turnCompleted(usage);
            })
            .catch(() => {
              if (!isDisposed) store().turnCompleted(usage);
            });
        },
        "turn.error": (data) => {
          store().turnErrored((data as TurnErrorEvent).message);
          // Render whatever the turn persisted before failing — otherwise the
          // streamed work visually vanishes when the streaming buffers clear.
          fetchSessionMessages(sessionId)
            .then((fresh) => {
              if (!isDisposed) store().setMessages(fresh);
            })
            .catch(() => {});
        },
      });
    };

    (async () => {
      try {
        const existing = await fetchAgentSessions(projectId);
        if (isDisposed) return;
        const session = existing.length > 0 ? pickMostRecent(existing) : await createAgentSession(projectId);
        if (isDisposed) return;

        const store = useSessionStore.getState();
        store.setSessions(existing.length > 0 ? existing : [session]);
        store.setActiveSession(session.id);

        const history = await fetchSessionMessages(session.id);
        if (isDisposed) return;
        useSessionStore.getState().setMessages(history);

        openEventStream(session.id);
        setIsReady(true);
      } catch {
        if (!isDisposed) setBootError("Failed to start an agent session.");
      }
    })();

    return () => {
      isDisposed = true;
      sub?.unsubscribe();
    };
  }, [projectId]);

  // Keep the transcript pinned to the bottom as content streams in.
  useEffect(() => {
    const node = scrollRef.current;
    if (node) node.scrollTop = node.scrollHeight;
  }, [messages, streamingText, toolCallOrder, toolCalls]);

  const handleSend = useCallback(
    (text: string) => {
      if (!activeSessionId) return;
      const store = useSessionStore.getState();
      store.appendLocalUserMessage(text);
      store.turnStarted();
      sendSessionMessage(activeSessionId, text).catch(() => {
        useSessionStore.getState().turnErrored("Failed to send message.");
      });
    },
    [activeSessionId],
  );

  const handleCancel = useCallback(() => {
    if (!activeSessionId) return;
    cancelSession(activeSessionId).catch(() => {
      useSessionStore.getState().turnErrored("Failed to cancel the running turn.");
    });
  }, [activeSessionId]);

  const activeSession = sessions.find((session) => session.id === activeSessionId);
  const isStreaming =
    isTurnRunning &&
    (streamingText.length > 0 || streamingThinking.length > 0 || toolCallOrder.length > 0);
  const isEmpty = isReady && messages.length === 0 && !isTurnRunning;

  return (
    <section className={styles.pane} aria-label="Agent chat">
      <header className={styles.paneHeader}>
        <div className={styles.paneHeaderLeft}>
          <span className={styles.statusDot} data-state={isTurnRunning ? "running" : "idle"} aria-hidden="true" />
          <span className={styles.paneTitle}>{activeSession?.title || "agent session"}</span>
          {isTurnRunning && progress && progress.iteration > 1 && (
            <span className={styles.progressChip} title="model iterations this turn">
              step {progress.iteration}/{progress.max}
            </span>
          )}
        </div>
        {activeSession?.model && <span className={styles.modelTag}>{activeSession.model}</span>}
      </header>

      <div className={styles.transcript} ref={scrollRef}>
        {bootError && (
          <p className={styles.errorBanner} role="alert">
            {bootError}
          </p>
        )}

        {!isReady && !bootError && <p className={styles.transcriptLoading}>connecting to agent…</p>}

        {isEmpty && (
          <div className={styles.emptyChat}>
            <p className={styles.emptyChatGlyph} aria-hidden="true">
              ⌁
            </p>
            <p className={styles.emptyChatTitle}>Agent is idle</p>
            <p className={styles.emptyChatBody}>
              Describe a strategy to research, ask for a backtest, or have it read and edit project
              files. It runs code in the sandbox and streams results here.
            </p>
          </div>
        )}

        <MessageList messages={messages} />

        {isStreaming && (
          <StreamingMessage
            streamingText={streamingText}
            streamingThinking={streamingThinking}
            toolCalls={toolCalls}
            toolCallOrder={toolCallOrder}
          />
        )}

        {isTurnRunning && !isStreaming && (
          <p className={styles.thinking}>
            <span className={styles.statusDot} data-state="running" aria-hidden="true" /> agent is
            thinking…
          </p>
        )}

        {turnError && (
          <p className={styles.errorBanner} role="alert">
            turn error: {turnError}
          </p>
        )}
      </div>

      <TokenFooter messages={messages} lastTurnUsage={lastTurnUsage} />

      <MessageInput
        isTurnRunning={isTurnRunning}
        isReady={isReady}
        onSend={handleSend}
        onCancel={handleCancel}
      />
    </section>
  );
}
