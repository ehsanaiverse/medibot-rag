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

/**
 * Upload with REAL byte progress. fetch() cannot report upload progress, so
 * this uses XMLHttpRequest. Rejects with ApiError, or AbortError on cancel.
 */
export function uploadDocumentWithProgress(
  file: File,
  onProgress: (percent: number) => void,
  signal: AbortSignal,
): Promise<UploadResponse> {
  return new Promise((resolve, reject) => {
    if (signal.aborted) {
      reject(new DOMException("Aborted", "AbortError"));
      return;
    }
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `${API_BASE_URL}/api/documents`);
    xhr.setRequestHeader("X-User-Id", getUserId());
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable && e.total > 0) {
        onProgress(Math.min(100, Math.round((e.loaded * 100) / e.total)));
      }
    };
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        try {
          resolve(JSON.parse(xhr.responseText) as UploadResponse);
        } catch {
          reject(new ApiError(xhr.status, "Unexpected response from the server."));
        }
        return;
      }
      let detail = `Request failed (${xhr.status})`;
      try {
        const body = JSON.parse(xhr.responseText) as { detail?: unknown };
        if (typeof body.detail === "string") detail = body.detail;
      } catch {
        // non-JSON error body
      }
      reject(new ApiError(xhr.status, detail));
    };
    xhr.onerror = () =>
      reject(new ApiError(0, "Upload failed. The backend may be waking up; please retry."));
    xhr.onabort = () => reject(new DOMException("Aborted", "AbortError"));
    signal.addEventListener("abort", () => xhr.abort(), { once: true });

    const form = new FormData();
    form.append("file", file);
    xhr.send(form);
  });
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
