import { newId } from "./storage";
import type { UploadItem } from "./types";

export const STEPS = [
  { title: "Extract text", desc: "Read every page and keep page numbers for citations." },
  { title: "Chunk passages", desc: "Split into overlapping passages that preserve context." },
  { title: "Create embeddings", desc: "MiniLM vectors stored in Postgres with pgvector." },
  { title: "Ready to search", desc: "Document appears in the library and answers can cite it." },
] as const;

export type StepState = "pending" | "active" | "done" | "failed";

export const newUploadId = newId;

/** Index of the step being worked on: -1 none yet, 4 = everything done. */
function currentStep(item: UploadItem): number {
  if (item.phase === "uploading") return -1;
  if (item.phase === "ready") return 4;
  switch (item.stage) {
    case "extracting": return 0;
    case "chunking": return 1;
    case "embedding": return 2;
    case "finalizing": return 3;
    case "ready": return 4;
    default: return -1; // queued
  }
}

/** Step to blame when a job fails in `stage` (a failed job keeps its stage). */
export function failedStepFor(stage: string): number {
  switch (stage) {
    case "chunking": return 1;
    case "embedding": return 2;
    case "finalizing":
    case "ready": return 3;
    default: return 0;
  }
}

export function stepStates(item: UploadItem): StepState[] {
  if (item.phase === "failed") {
    const f = item.failedStep;
    return STEPS.map((_, i) =>
      f === null ? "pending" : i < f ? "done" : i === f ? "failed" : "pending",
    );
  }
  const cur = currentStep(item);
  return STEPS.map((_, i) => (i < cur ? "done" : i === cur ? "active" : "pending"));
}

export function displayPercent(item: UploadItem): number {
  if (item.phase === "uploading") return item.uploadPct;
  if (item.phase === "ready") return 100;
  if (item.phase === "failed" && item.docId === null) return item.uploadPct;
  return item.progress;
}

export function statusText(item: UploadItem): string {
  switch (item.phase) {
    case "uploading":
      return item.uploadPct >= 100 ? "Finishing upload..." : "Uploading...";
    case "ready":
      return "Ready to search";
    case "failed":
      return item.failedStep === null ? "Upload failed" : `Failed at "${STEPS[item.failedStep].title}"`;
    default:
      switch (item.stage) {
        case "extracting": return "Extracting text...";
        case "chunking": return "Chunking passages...";
        case "embedding": return "Creating embeddings...";
        case "finalizing": return "Finalizing...";
        default: return "Waiting in the queue...";
      }
  }
}

export function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(0)} KB`;
  return `${(n / (1024 * 1024)).toFixed(1)} MB`;
}
