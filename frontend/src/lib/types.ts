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
  error: string | null;
  created_at: string;
  updated_at: string;
}

export interface DocumentStatusOut {
  document: DocumentOut;
  latest_job: JobOut | null;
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
