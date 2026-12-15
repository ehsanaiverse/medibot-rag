/**
 * Typed client for the MediBot FastAPI backend.
 * Shapes mirror backend/app/schemas.py exactly — do not invent fields.
 */

export const API_BASE_URL = (
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000"
).replace(/\/$/, "");

export interface HistoryMessage {
  role: "user" | "assistant";
  content: string;
}

export interface Citation {
  index: number;
  document_id: string;
  title: string;
  filename: string;
  page: number;
  excerpt: string;
  score: number;
}

export interface DocumentOut {
  id: string;
  filename: string;
  title: string;
  page_count: number;
  chunk_count: number;
  status: string;
  created_at: string;
}

export interface UploadResponse {
  document_id: string;
  job_id: string | null;
  status: string;
  duplicate: boolean;
  message: string;
}

export interface JobOut {
  id: string;
  document_id: string;
  status: string;
  attempts: number;
  error: string | null;
  created_at: string;
  updated_at: string;
}

export interface DocumentStatusOut {
  document: DocumentOut;
  latest_job: JobOut | null;
}

/** SSE events from POST /api/chat/stream (backend/app/services/rag.py). */
export type ChatStreamEvent =
  | { type: "citations"; citations: Citation[]; grounded: boolean }
  | { type: "token"; content: string }
  | { type: "done"; disclaimer: string }
  | { type: "error"; message: string; status_code?: number };

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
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
  const res = await fetch(`${API_BASE_URL}/api/documents`, { signal });
  if (!res.ok) throw await errorFromResponse(res);
  return (await res.json()) as DocumentOut[];
}

/**
 * Stream a chat answer. Calls onEvent for each SSE event.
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
    headers: { "Content-Type": "application/json" },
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

/* ---------------- Admin (token stays in sessionStorage, header only) ---------------- */

function adminHeaders(token: string): HeadersInit {
  return { "X-Admin-Token": token };
}

export async function uploadDocument(
  token: string,
  file: File,
): Promise<UploadResponse> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch(`${API_BASE_URL}/api/admin/documents`, {
    method: "POST",
    headers: adminHeaders(token),
    body: form,
  });
  if (!res.ok) throw await errorFromResponse(res);
  return (await res.json()) as UploadResponse;
}

export async function getDocumentStatus(
  token: string,
  documentId: string,
): Promise<DocumentStatusOut> {
  const res = await fetch(`${API_BASE_URL}/api/admin/documents/${documentId}`, {
    headers: adminHeaders(token),
  });
  if (!res.ok) throw await errorFromResponse(res);
  return (await res.json()) as DocumentStatusOut;
}

export async function deleteDocument(
  token: string,
  documentId: string,
): Promise<void> {
  const res = await fetch(`${API_BASE_URL}/api/admin/documents/${documentId}`, {
    method: "DELETE",
    headers: adminHeaders(token),
  });
  if (!res.ok) throw await errorFromResponse(res);
}
