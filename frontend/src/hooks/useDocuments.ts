import { useCallback, useEffect, useRef, useState } from "react";
import {
  ApiError, deleteDocument, getDocumentStatus, listDocuments, uploadDocumentWithProgress,
} from "../lib/api";
import { failedStepFor, newUploadId } from "../lib/ingest";
import type { DocumentOut, UploadItem } from "../lib/types";

const MAX_BYTES = 20 * 1024 * 1024;
const POLL_FAST_MS = 1500; // while embedding (percent moves per batch)
const POLL_SLOW_MS = 3000;
const READY_EXPAND_MS = 2000; // keep the finished card visible
const READY_REMOVE_MS = 4000; // then a one-line "ready" before it disappears

export interface Notice {
  kind: "info" | "error";
  text: string;
}

const isInFlight = (d: DocumentOut) => d.status === "pending" || d.status === "processing";

function uploadErrorText(err: unknown): string {
  if (err instanceof ApiError) {
    return err.status === 429 ? "Upload limit reached for now. Please try again later." : err.message;
  }
  return "Upload failed. The backend may be waking up; please retry.";
}

export function useDocuments() {
  const [documents, setDocuments] = useState<DocumentOut[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [notice, setNotice] = useState<Notice | null>(null);
  const [uploads, setUploads] = useState<UploadItem[]>([]);
  const controllers = useRef<Map<string, AbortController>>(new Map());

  const load = useCallback(async () => {
    try {
      const docs = await listDocuments();
      setDocuments(docs);
      setLoadError(null);
      // Documents still indexing (e.g. after a page reload) get a card too.
      setUploads((prev) => {
        const known = new Set(prev.map((u) => u.docId).filter(Boolean));
        const fresh: UploadItem[] = docs
          .filter((d) => isInFlight(d) && !known.has(d.id))
          .map((d) => ({
            id: newUploadId(), name: d.filename, size: null, file: null, phase: "processing",
            uploadPct: 100, docId: d.id, stage: "queued", progress: 0, error: null,
            failedStep: null, collapsed: false,
          }));
        return fresh.length ? [...prev, ...fresh] : prev;
      });
    } catch {
      setLoadError("Could not reach the MediBot backend. It may be waking up. Try again in a moment.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    // Initial fetch from the backend API on mount.
    void load();
  }, [load]);

  // Poll GET /api/documents/{id} for each in-flight document; stops when none are left.
  const processingIds = uploads
    .filter((u) => u.phase === "processing" && u.docId)
    .map((u) => u.docId)
    .join(",");
  useEffect(() => {
    if (!processingIds) return;
    const ids = processingIds.split(",");
    let cancelled = false;
    let timer: number | undefined;

    const tick = async () => {
      if (document.hidden) {
        timer = window.setTimeout(tick, POLL_SLOW_MS);
        return;
      }
      const results = await Promise.allSettled(ids.map((id) => getDocumentStatus(id)));
      if (cancelled) return;
      const updates = new Map<string, Partial<UploadItem>>();
      let fast = false;
      let finished = false;
      results.forEach((r, i) => {
        const docId = ids[i];
        if (r.status === "rejected") {
          // A network blip just waits for the next tick; a 404 means it is gone.
          if (r.reason instanceof ApiError && r.reason.status === 404) {
            updates.set(docId, { phase: "failed", error: "This document no longer exists.", failedStep: null });
            finished = true;
          }
          return;
        }
        const { document: doc, latest_job: job } = r.value;
        const stage = job?.stage ?? "queued";
        if (doc.status === "ready") {
          updates.set(docId, { phase: "ready", stage: "ready", progress: 100 });
          finished = true;
        } else if (doc.status === "failed" || job?.status === "failed") {
          updates.set(docId, {
            phase: "failed", stage, progress: job?.progress ?? 0,
            error: job?.error ?? "Processing failed.", failedStep: failedStepFor(stage),
          });
          finished = true;
        } else {
          updates.set(docId, { stage, progress: job?.progress ?? 0 });
          if (stage === "embedding") fast = true;
        }
      });
      setUploads((prev) =>
        prev.map((u) => (u.docId && updates.has(u.docId) ? { ...u, ...updates.get(u.docId) } : u)),
      );
      if (finished) void load(); // sidebar picks up Ready / Failed
      timer = window.setTimeout(tick, fast ? POLL_FAST_MS : POLL_SLOW_MS);
    };

    timer = window.setTimeout(tick, 400);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [processingIds, load]);

  // Ready cards: stay a moment, collapse to one line, then disappear.
  const readySig = uploads
    .filter((u) => u.phase === "ready")
    .map((u) => `${u.id}:${u.collapsed ? "c" : "o"}`)
    .join(",");
  useEffect(() => {
    if (!readySig) return;
    const timers = readySig.split(",").map((entry) => {
      const [id, state] = entry.split(":");
      return window.setTimeout(
        () =>
          setUploads((prev) =>
            state === "c"
              ? prev.filter((u) => u.id !== id)
              : prev.map((u) => (u.id === id ? { ...u, collapsed: true } : u)),
          ),
        state === "c" ? READY_REMOVE_MS : READY_EXPAND_MS,
      );
    });
    return () => timers.forEach((t) => window.clearTimeout(t));
  }, [readySig]);

  const upload = useCallback(
    async (file: File) => {
      if (file.type !== "application/pdf" && !file.name.toLowerCase().endsWith(".pdf")) {
        setNotice({ kind: "error", text: "Only PDF files are supported." });
        return;
      }
      if (file.size > MAX_BYTES) {
        setNotice({ kind: "error", text: "That file is larger than the 20 MB limit." });
        return;
      }
      setNotice(null);
      const id = newUploadId();
      const controller = new AbortController();
      controllers.current.set(id, controller);
      setUploads((prev) => [
        ...prev,
        {
          id, name: file.name, size: file.size, file, phase: "uploading", uploadPct: 0,
          docId: null, stage: "queued", progress: 0, error: null, failedStep: null, collapsed: false,
        },
      ]);
      try {
        const res = await uploadDocumentWithProgress(
          file,
          (pct) => setUploads((prev) => prev.map((u) => (u.id === id ? { ...u, uploadPct: pct } : u))),
          controller.signal,
        );
        setUploads((prev) => {
          // Already tracked elsewhere, or a finished duplicate: no second card.
          if (prev.some((u) => u.id !== id && u.docId === res.document_id)) {
            return prev.filter((u) => u.id !== id);
          }
          if (res.duplicate && res.status === "ready") return prev.filter((u) => u.id !== id);
          return prev.map((u) =>
            u.id === id
              ? { ...u, phase: "processing", uploadPct: 100, docId: res.document_id, stage: "queued", progress: 0 }
              : u,
          );
        });
        if (res.duplicate) setNotice({ kind: "info", text: res.message });
        await load();
      } catch (err) {
        if (err instanceof DOMException && err.name === "AbortError") return; // cancelled
        setUploads((prev) =>
          prev.map((u) =>
            u.id === id ? { ...u, phase: "failed", error: uploadErrorText(err), failedStep: null } : u,
          ),
        );
      } finally {
        controllers.current.delete(id);
      }
    },
    [load],
  );

  /** Dismiss a card. A failed document is deleted on the server (frees the slot and bytes). */
  const dismissUpload = useCallback(
    (id: string) => {
      const item = uploads.find((u) => u.id === id);
      if (!item) return;
      if (item.phase === "uploading") controllers.current.get(id)?.abort();
      setUploads((prev) => prev.filter((u) => u.id !== id));
      if (item.phase === "failed" && item.docId) {
        deleteDocument(item.docId)
          .catch((err: unknown) => {
            if (!(err instanceof ApiError && err.status === 404)) {
              setNotice({ kind: "error", text: "Could not delete the failed document. Remove it from the sidebar." });
            }
          })
          .finally(() => void load());
      }
    },
    [uploads, load],
  );

  /** Re-upload the same file; the backend requeues a failed document with the same content. */
  const retryUpload = useCallback(
    (id: string) => {
      const item = uploads.find((u) => u.id === id);
      if (!item?.file) return;
      setUploads((prev) => prev.filter((u) => u.id !== id));
      void upload(item.file);
    },
    [uploads, upload],
  );

  const remove = useCallback(async (id: string) => {
    try {
      await deleteDocument(id);
      setDocuments((prev) => prev?.filter((d) => d.id !== id) ?? prev);
      setUploads((prev) => prev.filter((u) => u.docId !== id));
    } catch (err) {
      setNotice({
        kind: "error",
        text: err instanceof ApiError ? err.message : "Could not delete the document.",
      });
    }
  }, []);

  const refresh = useCallback(() => {
    setLoading(true);
    void load();
  }, [load]);

  const readyCount = documents?.filter((d) => d.status === "ready").length ?? 0;

  return {
    documents, loading, loadError, notice, readyCount, uploads,
    upload, remove, refresh, dismissUpload, retryUpload,
    dismissNotice: () => setNotice(null),
  };
}
