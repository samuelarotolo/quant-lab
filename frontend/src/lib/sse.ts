/**
 * EventSource wrapper: subscribe(url, handlers) → unsubscribe.
 * Native EventSource handles Last-Event-ID reconnection; the server
 * replays missed events.
 */

export type SSEHandler = (data: unknown) => void;

export interface SSESubscription {
  /** Close the EventSource and detach all handlers. */
  unsubscribe: () => void;
}

export interface SSEOptions {
  /** Called when the connection drops (EventSource will auto-retry). */
  onConnectionError?: () => void;
  /** Called when the connection (re)opens. */
  onOpen?: () => void;
}

export function subscribe(
  url: string,
  handlers: Record<string, SSEHandler>,
  options: SSEOptions = {},
): SSESubscription {
  const source = new EventSource(url);

  for (const [eventType, handler] of Object.entries(handlers)) {
    source.addEventListener(eventType, (event: MessageEvent<string>) => {
      let data: unknown = null;
      if (event.data) {
        try {
          data = JSON.parse(event.data);
        } catch {
          // Malformed payload — surface the raw string rather than dropping it.
          data = event.data;
        }
      }
      handler(data);
    });
  }

  if (options.onOpen) {
    source.onopen = options.onOpen;
  }
  if (options.onConnectionError) {
    source.onerror = options.onConnectionError;
  }

  return {
    unsubscribe: () => {
      source.close();
    },
  };
}
