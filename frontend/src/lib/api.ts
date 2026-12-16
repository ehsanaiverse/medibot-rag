import { getUserId } from "./userId";
import type {
  ChatStreamEvent,
  DocumentOut,
  DocumentStatusOut,
  HistoryMessage,
  UploadResponse,
} from "./types";

export const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000"
).replace(/\/$/, "");

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

function headers(extra?: Record<string, string>): Record<string, string> {
  return { "X-User-Id": getUserId(), ...extra };
}

async function errorFromResponse(res: Response): Promise<ApiError> {
  let detail = `Request failed (${res.status})`;
  try {
    const body = (await res.json()) as { detail?: unknown };
    if (typeof body.detail === "string") detail = body.detail;
  } catch {
    // non-JSON error body; keep the generic message
  }
  return new ApiError(res.status, detail);
}

export async function listDocuments(signal?: AbortSignal): Promise<DocumentOut[]> {
  const res = await fetch(`${API_BASE_URL}/api/documents`, { headers: headers(), signal });
  if (!res.ok) throw await errorFromResponse(res);
  return (await res.json()) as DocumentOut[];
}

export async function uploadDocument(file: File): Promise<UploadResponse> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch(`${API_BASE_URL}/api/documents`, {
    method: "POST",
    headers: headers(),
    body: form,
  });
  if (!res.ok) throw await errorFromResponse(res);
  return (await res.json()) as UploadResponse;
}

export async function getDocumentStatus(id: string): Promise<DocumentStatusOut> {
  const res = await fetch(`${API_BASE_URL}/api/documents/${id}`, { headers: headers() });
  if (!res.ok) throw await errorFromResponse(res);
  return (await res.json()) as DocumentStatusOut;
}

export async function deleteDocument(id: string): Promise<void> {
  const res = await fetch(`${API_BASE_URL}/api/documents/${id}`, {
    method: "DELETE",
    headers: headers(),
  });
  if (!res.ok) throw await errorFromResponse(res);
}

/**
 * Stream a chat answer, calling onEvent per SSE event.
 * Throws ApiError for HTTP errors, AbortError when the signal aborts.
 */
export async function streamChat(
  message: string,
  history: HistoryMessage[],
  onEvent: (event: ChatStreamEvent) => void,
  signal: AbortSignal,
): Promise<void> {
  const res = await fetch(`${API_BASE_URL}/api/chat/stream`, {
    method: "POST",
    headers: headers({ "Content-Type": "application/json" }),
    body: JSON.stringify({ message, history }),
    signal,
  });
  if (!res.ok) throw await errorFromResponse(res);
  if (!res.body) throw new ApiError(0, "Streaming is not supported by this browser.");

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let boundary = buffer.indexOf("\n\n");
    while (boundary !== -1) {
      const rawEvent = buffer.slice(0, boundary);
      buffer = buffer.slice(boundary + 2);
      for (const line of rawEvent.split("\n")) {
        if (line.startsWith("data:")) {
          const data = line.slice(5).trim();
          if (data) onEvent(JSON.parse(data) as ChatStreamEvent);
        }
      }
      boundary = buffer.indexOf("\n\n");
    }
  }
}
