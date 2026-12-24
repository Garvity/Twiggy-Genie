import { getBackendUrl, getStoredToken } from "./api";
import { parseErrorEnvelope, ApiError } from "./errors";

export interface SseEvent {
  event: string;
  data: string;
}

export interface StreamOptions {
  method?: "GET" | "POST";
  body?: unknown;
  token?: string | null;
  signal?: AbortSignal;
  onEvent: (event: SseEvent) => void;
}

/**
 * Fetch-based SSE client supporting custom Authorization headers (unlike EventSource).
 * Used for both POST /api/chat and GET /api/orders/{id}/events.
 */
export async function streamSse(path: string, options: StreamOptions): Promise<void> {
  const { method = "GET", body, token, signal, onEvent } = options;
  const headers = new Headers({
    Accept: "text/event-stream",
  });

  if (body !== undefined) {
    headers.set("Content-Type", "application/json");
  }

  const jwt = token ?? getStoredToken();
  if (jwt) {
    headers.set("Authorization", `Bearer ${jwt}`);
  }

  let response: Response;
  try {
    response = await fetch(`${getBackendUrl()}${path}`, {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
      signal,
      cache: "no-store",
    });
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") return;
    throw new ApiError(
      0,
      "NETWORK_ERROR",
      `Unable to open live stream to ${getBackendUrl()}. Is the backend running?`,
    );
  }

  if (!response.ok) {
    const json = await response.json().catch(() => null);
    throw parseErrorEnvelope(
      response.status,
      json,
      `Stream request failed (${response.status}).`,
    );
  }

  if (!response.body) {
    throw new ApiError(500, "STREAM_EMPTY", "Response did not include an event stream.");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  const flushBlock = (block: string) => {
    const lines = block.split("\n");
    let eventName = "message";
    const dataLines: string[] = [];

    for (const line of lines) {
      if (!line || line.startsWith(":")) continue;
      if (line.startsWith("event:")) {
        eventName = line.slice(6).trim();
      } else if (line.startsWith("data:")) {
        dataLines.push(line.slice(5).trimStart());
      }
    }

    if (dataLines.length > 0) {
      onEvent({
        event: eventName,
        data: dataLines.join("\n"),
      });
    }
  };

  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true }).replaceAll("\r\n", "\n");

      let separatorIndex = buffer.indexOf("\n\n");
      while (separatorIndex !== -1) {
        const block = buffer.slice(0, separatorIndex);
        buffer = buffer.slice(separatorIndex + 2);
        flushBlock(block);
        separatorIndex = buffer.indexOf("\n\n");
      }
    }

    const tail = buffer + decoder.decode();
    if (tail.trim()) {
      flushBlock(tail.replaceAll("\r\n", "\n"));
    }
  } finally {
    reader.releaseLock();
  }
}
