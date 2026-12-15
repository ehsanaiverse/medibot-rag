"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import {
  ApiError,
  deleteDocument,
  getDocumentStatus,
  listDocuments,
  uploadDocument,
  type DocumentOut,
} from "@/lib/api";
import { FileTextIcon, ShieldIcon, TrashIcon, UploadIcon } from "@/components/icons";

const TOKEN_KEY = "medibot-admin-token";

interface TrackedUpload {
  documentId: string;
  filename: string;
  status: string;
  error?: string | null;
  duplicate?: boolean;
}

export default function AdminPage() {
  const [token, setToken] = useState("");
  const [tokenInput, setTokenInput] = useState("");
  const [documents, setDocuments] = useState<DocumentOut[]>([]);
  const [uploads, setUploads] = useState<TrackedUpload[]>([]);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement | null>(null);
  const pollTimers = useRef<ReturnType<typeof setTimeout>[]>([]);

  useEffect(() => {
    const saved = sessionStorage.getItem(TOKEN_KEY);
    // Syncing from sessionStorage (external system) after mount.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    if (saved) setToken(saved);
    const timers = pollTimers.current;
    return () => timers.forEach(clearTimeout);
  }, []);

  const refreshDocuments = useCallback(async () => {
    try {
      const docs = await listDocuments();
      setDocuments(docs);
    } catch {
      setError("Could not reach the backend to list documents.");
    }
  }, []);

  useEffect(() => {
    // Initial fetch from the backend API on mount.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void refreshDocuments();
  }, [refreshDocuments]);

  const saveToken = () => {
    const value = tokenInput.trim();
    if (!value) return;
    sessionStorage.setItem(TOKEN_KEY, value);
    setToken(value);
    setTokenInput("");
    setMessage("Admin token saved for this browser session only.");
    setError(null);
  };

  const clearToken = () => {
    sessionStorage.removeItem(TOKEN_KEY);
    setToken("");
    setMessage("Admin token cleared.");
  };

  const pollStatus = useCallback(
    (documentId: string) => {
      const tick = async () => {
        try {
          const status = await getDocumentStatus(token, documentId);
          setUploads((prev) =>
            prev.map((u) =>
              u.documentId === documentId
                ? {
                    ...u,
                    status: status.document.status,
                    error: status.latest_job?.error ?? null,
                  }
                : u,
            ),
          );
          if (status.document.status === "ready") {
            void refreshDocuments();
            return;
          }
          if (status.document.status === "failed") return;
          pollTimers.current.push(setTimeout(() => void tick(), 2500));
        } catch {
          pollTimers.current.push(setTimeout(() => void tick(), 5000));
        }
      };
      void tick();
    },
    [token, refreshDocuments],
  );

  const onUpload = async (file: File) => {
    if (!token) {
      setError("Save the admin token first.");
      return;
    }
    if (!file.name.toLowerCase().endsWith(".pdf")) {
      setError("Only PDF files can be uploaded.");
      return;
    }
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const result = await uploadDocument(token, file);
      setMessage(result.message);
      setUploads((prev) => [
        {
          documentId: result.document_id,
          filename: file.name,
          status: result.status,
          duplicate: result.duplicate,
        },
        ...prev.filter((u) => u.documentId !== result.document_id),
      ]);
      if (!result.duplicate && result.status !== "ready") {
        pollStatus(result.document_id);
      } else {
        void refreshDocuments();
      }
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.status === 401
            ? "Admin token rejected by the backend. Check the token and try again."
            : err.message
          : "Upload failed — backend unreachable.",
      );
    } finally {
      setBusy(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  };

  const onDelete = async (doc: DocumentOut) => {
    if (!token) {
      setError("Save the admin token first.");
      return;
    }
    if (!window.confirm(`Delete "${doc.title || doc.filename}"? Its passages will no longer be searchable.`)) {
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await deleteDocument(token, doc.id);
      setMessage(`Deleted ${doc.filename}.`);
      setUploads((prev) => prev.filter((u) => u.documentId !== doc.id));
      await refreshDocuments();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Delete failed — backend unreachable.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <main className="mx-auto min-h-dvh w-full max-w-3xl px-4 py-8 sm:px-6">
      <Link
        href="/"
        className="text-sm font-medium text-teal-300 hover:text-teal-200 focus:outline-none focus:ring-2 focus:ring-teal-400 rounded"
      >
        ← Back to chat
      </Link>

      <div className="mt-4 flex items-center gap-3">
        <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-teal-500/15 text-teal-300">
          <ShieldIcon className="h-6 w-6" />
        </div>
        <div>
          <h1 className="text-2xl font-semibold text-slate-50">MediBot admin</h1>
          <p className="text-sm text-slate-400">
            Only the admin can add or remove documents. Visitors can only ask questions.
          </p>
        </div>
      </div>

      {message && (
        <p className="mt-5 rounded-lg bg-teal-500/10 px-4 py-2.5 text-sm text-teal-200" role="status">
          {message}
        </p>
      )}
      {error && (
        <p className="mt-5 rounded-lg bg-red-500/10 px-4 py-2.5 text-sm text-red-300" role="alert">
          {error}
        </p>
      )}

      <section className="mt-6 rounded-2xl border border-slate-800 bg-[#0e1626] p-5">
        <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-400">
          Admin token
        </h2>
        {token ? (
          <div className="mt-3 flex flex-wrap items-center gap-3">
            <span className="inline-flex items-center gap-2 rounded-full bg-teal-500/15 px-3 py-1 text-xs font-semibold text-teal-300">
              <span className="h-2 w-2 rounded-full bg-teal-400" />
              Token saved for this session
            </span>
            <button
              type="button"
              onClick={clearToken}
              className="rounded-lg border border-slate-700 px-3 py-1.5 text-xs font-medium text-slate-300 hover:border-slate-500 hover:text-white focus:outline-none focus:ring-2 focus:ring-teal-400"
            >
              Clear token
            </button>
          </div>
        ) : (
          <form
            className="mt-3 flex flex-col gap-2 sm:flex-row"
            onSubmit={(e) => {
              e.preventDefault();
              saveToken();
            }}
          >
            <label htmlFor="admin-token" className="sr-only">
              Admin token
            </label>
            <input
              id="admin-token"
              type="password"
              autoComplete="off"
              value={tokenInput}
              onChange={(e) => setTokenInput(e.target.value)}
              placeholder="Paste ADMIN_TOKEN"
              className="min-h-11 flex-1 rounded-xl border border-slate-700 bg-slate-800/60 px-4 text-sm text-slate-100 placeholder:text-slate-500 focus:border-teal-500/70 focus:outline-none focus:ring-2 focus:ring-teal-500/30"
            />
            <button
              type="submit"
              disabled={!tokenInput.trim()}
              className="min-h-11 rounded-xl bg-teal-600 px-5 text-sm font-semibold text-white hover:bg-teal-500 focus:outline-none focus:ring-2 focus:ring-teal-300 disabled:opacity-40"
            >
              Save token
            </button>
          </form>
        )}
        <p className="mt-3 text-xs leading-relaxed text-slate-500">
          The token is kept in this tab&apos;s session storage only and sent solely as the{" "}
          <code className="text-slate-400">X-Admin-Token</code> header to the MediBot API.
          It is never stored permanently in the browser.
        </p>
      </section>

      <section className="mt-6 rounded-2xl border border-slate-800 bg-[#0e1626] p-5">
        <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-400">
          Upload medical PDF
        </h2>
        <p className="mt-2 text-sm leading-relaxed text-slate-400">
          PDF only, up to 20 MB. Ingestion runs in the background; status updates here
          until the document is ready to answer questions.
        </p>
        <input
          ref={fileRef}
          type="file"
          accept="application/pdf,.pdf"
          className="sr-only"
          aria-label="Choose a PDF to upload"
          onChange={(e) => {
            const file = e.target.files?.[0];
            if (file) void onUpload(file);
          }}
        />
        <button
          type="button"
          disabled={busy || !token}
          onClick={() => fileRef.current?.click()}
          className="mt-4 inline-flex min-h-11 items-center gap-2 rounded-xl bg-teal-600 px-5 text-sm font-semibold text-white hover:bg-teal-500 focus:outline-none focus:ring-2 focus:ring-teal-300 disabled:cursor-not-allowed disabled:opacity-40"
        >
          <UploadIcon className="h-4 w-4" />
          {busy ? "Working…" : "Choose PDF and upload"}
        </button>
        {!token && (
          <p className="mt-2 text-xs text-amber-300/90">Save the admin token above to enable upload.</p>
        )}

        {uploads.length > 0 && (
          <ul className="mt-5 space-y-2">
            {uploads.map((u) => (
              <li
                key={u.documentId}
                className="flex flex-wrap items-center gap-2 rounded-lg border border-slate-800 bg-slate-800/40 px-3 py-2.5 text-sm"
              >
                <FileTextIcon className="h-4 w-4 text-teal-400" />
                <span className="font-medium text-slate-200">{u.filename}</span>
                <span
                  className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${
                    u.status === "ready"
                      ? "bg-teal-500/15 text-teal-300"
                      : u.status === "failed"
                        ? "bg-red-500/15 text-red-300"
                        : "bg-amber-500/15 text-amber-300"
                  }`}
                >
                  {u.duplicate ? "already loaded" : u.status}
                </span>
                {u.status !== "ready" && u.status !== "failed" && !u.duplicate && (
                  <span className="text-xs text-slate-500">indexing…</span>
                )}
                {u.error && <span className="w-full text-xs text-red-300">{u.error}</span>}
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="mt-6 rounded-2xl border border-slate-800 bg-[#0e1626] p-5">
        <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-400">
          Loaded documents ({documents.length})
        </h2>
        {documents.length === 0 ? (
          <p className="mt-3 text-sm text-slate-400">No ready documents yet.</p>
        ) : (
          <ul className="mt-3 space-y-2">
            {documents.map((doc) => (
              <li
                key={doc.id}
                className="flex items-center gap-3 rounded-lg border border-slate-800 bg-slate-800/40 px-3 py-2.5"
              >
                <FileTextIcon className="h-4 w-4 shrink-0 text-teal-400" />
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-medium text-slate-200">
                    {doc.title || doc.filename}
                  </p>
                  <p className="text-xs text-slate-500">
                    {doc.page_count} pages · {doc.chunk_count} passages · {doc.status}
                  </p>
                </div>
                <button
                  type="button"
                  disabled={busy || !token}
                  onClick={() => void onDelete(doc)}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-red-500/40 px-3 py-1.5 text-xs font-medium text-red-300 transition hover:bg-red-500/10 focus:outline-none focus:ring-2 focus:ring-red-400 disabled:cursor-not-allowed disabled:opacity-40"
                  aria-label={`Delete ${doc.filename}`}
                >
                  <TrashIcon className="h-3.5 w-3.5" />
                  Delete
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>
    </main>
  );
}
