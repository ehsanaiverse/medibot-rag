/** Shapes mirror backend/app/schemas.py exactly. */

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
  /** pending | processing | ready | failed */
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
  /** queued | extracting | chunking | embedding | finalizing | ready (kept on failure) */
  stage: string;
  /** overall percent 0-100 */
  progress: number;
  error: string | null;
  created_at: string;
  updated_at: string;
}

export interface DocumentStatusOut {
  document: DocumentOut;
  latest_job: JobOut | null;
}

export interface UploadItem {
  id: string;
  name: string;
  /** bytes; null for an in-flight document discovered after a reload */
  size: number | null;
  /** kept for Retry; null when discovered after a reload */
  file: File | null;
  phase: "uploading" | "processing" | "ready" | "failed";
  uploadPct: number;
  docId: string | null;
  stage: string;
  progress: number;
  error: string | null;
  /** index (0-3) of the step that failed; null when the upload itself failed */
  failedStep: number | null;
  /** ready cards shrink to one line before disappearing */
  collapsed: boolean;
}

export type ReplyKind = "grounded" | "no_match" | "smalltalk";

/** SSE events from POST /api/chat/stream. */
export type ChatStreamEvent =
  | { type: "citations"; citations: Citation[]; grounded: boolean; kind?: ReplyKind }
  | { type: "token"; content: string }
  | { type: "done"; disclaimer: string }
  | { type: "error"; message: string; status_code?: number };

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  citations?: Citation[];
  grounded?: boolean;
  kind?: ReplyKind;
  disclaimer?: string;
  error?: string;
  streaming?: boolean;
}

export interface Chat {
  id: string;
  title: string;
  updatedAt: number;
  messages: ChatMessage[];
}
