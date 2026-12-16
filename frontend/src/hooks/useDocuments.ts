import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, deleteDocument, listDocuments, uploadDocument } from "../lib/api";
import type { DocumentOut } from "../lib/types";

const POLL_MS = 3000;
const MAX_BYTES = 20 * 1024 * 1024;

export interface Notice {
  kind: "info" | "error";
  text: string;
}

const isInFlight = (d: DocumentOut) => d.status === "pending" || d.status === "processing";

export function useDocuments() {
  const [documents, setDocuments] = useState<DocumentOut[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [notice, setNotice] = useState<Notice | null>(null);
  const previous = useRef<Map<string, string>>(new Map());

  const load = useCallback(async () => {
    try {
      const docs = await listDocuments();
      // Announce documents that finished (or failed) since the last poll.
      for (const d of docs) {
        const before = previous.current.get(d.id);
        if (before && before !== d.status) {
          if (d.status === "ready") setNotice({ kind: "info", text: `"${d.title}" is ready. You can ask about it now.` });
          if (d.status === "failed") {
            setNotice({
              kind: "error",
              text: `"${d.title}" could not be processed. Scanned PDFs without text are not supported.`,
            });
          }
        }
      }
      previous.current = new Map(docs.map((d) => [d.id, d.status]));
      setDocuments(docs);
      setLoadError(null);
    } catch {
      setLoadError("Could not reach the MediBot backend. It may be waking up. Try again in a moment.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    // Initial fetch from the backend API on mount.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load();
  }, [load]);

  // Poll only while something is being indexed.
  const polling = documents?.some(isInFlight) ?? false;
  useEffect(() => {
    if (!polling) return;
    const id = setInterval(() => void load(), POLL_MS);
    return () => clearInterval(id);
  }, [polling, load]);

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
      setUploading(true);
      setNotice(null);
      try {
        const res = await uploadDocument(file);
        setNotice({ kind: "info", text: res.duplicate ? res.message : "Uploaded. Indexing in the background..." });
        await load();
      } catch (err) {
        setNotice({
          kind: "error",
          text:
            err instanceof ApiError
              ? err.status === 429
                ? "Upload limit reached for now. Please try again later."
                : err.message
              : "Upload failed. The backend may be waking up; please retry.",
        });
      } finally {
        setUploading(false);
      }
    },
    [load],
  );

  const remove = useCallback(
    async (id: string) => {
      try {
        await deleteDocument(id);
        setDocuments((prev) => prev?.filter((d) => d.id !== id) ?? prev);
        previous.current.delete(id);
      } catch (err) {
        setNotice({
          kind: "error",
          text: err instanceof ApiError ? err.message : "Could not delete the document.",
        });
      }
    },
    [],
  );

  const refresh = useCallback(() => {
    setLoading(true);
    void load();
  }, [load]);

  const readyCount = documents?.filter((d) => d.status === "ready").length ?? 0;

  return {
    documents, loading, loadError, uploading, notice, readyCount,
    upload, remove, refresh, dismissNotice: () => setNotice(null),
  };
}
