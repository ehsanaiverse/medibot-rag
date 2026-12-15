"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { listDocuments, type DocumentOut } from "@/lib/api";
import { FileTextIcon, RefreshIcon, ShieldIcon } from "./icons";

export default function DocumentsPanel() {
  const [documents, setDocuments] = useState<DocumentOut[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    try {
      setDocuments(await listDocuments());
      setError(null);
    } catch {
      setError("Could not reach the MediBot backend. It may still be waking up — try refresh in a moment.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    // Initial fetch from the backend API on mount.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load();
  }, [load]);

  const refresh = useCallback(() => {
    setLoading(true);
    void load();
  }, [load]);

  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center justify-between px-4 pb-2 pt-4">
        <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
          Medical documents
          {documents && (
            <span className="ml-2 rounded-full bg-teal-500/15 px-2 py-0.5 text-[11px] font-semibold normal-case tracking-normal text-teal-300">
              {documents.length}
            </span>
          )}
        </h2>
        <button
          type="button"
          onClick={refresh}
          disabled={loading}
          className="rounded-md p-1.5 text-slate-400 transition hover:bg-slate-800 hover:text-teal-300 focus:outline-none focus:ring-2 focus:ring-teal-400 disabled:opacity-50"
          aria-label="Refresh document list"
        >
          <RefreshIcon className={loading ? "h-4 w-4 animate-spin" : "h-4 w-4"} />
        </button>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto px-3 pb-3">
        {loading && documents === null && (
          <div className="space-y-2" role="status" aria-label="Loading documents">
            {[0, 1, 2].map((i) => (
              <div key={i} className="h-14 animate-pulse rounded-lg bg-slate-800/70" />
            ))}
          </div>
        )}
        {error && (
          <p className="rounded-lg bg-amber-500/10 px-3 py-2 text-xs leading-relaxed text-amber-200" role="alert">
            {error}
          </p>
        )}
        {!loading && !error && documents?.length === 0 && (
          <p className="px-1 py-2 text-sm leading-relaxed text-slate-400">
            No documents are loaded yet. The admin can add medical PDFs from the admin page;
            visitors can only ask questions.
          </p>
        )}
        <ul className="space-y-1.5">
          {documents?.map((doc) => (
            <li
              key={doc.id}
              className="flex items-start gap-2.5 rounded-lg border border-slate-800 bg-slate-800/40 px-3 py-2.5"
            >
              <FileTextIcon className="mt-0.5 h-4 w-4 shrink-0 text-teal-400" />
              <div className="min-w-0">
                <p className="truncate text-sm font-medium text-slate-200" title={doc.filename}>
                  {doc.title || doc.filename}
                </p>
                <p className="text-xs text-slate-500">
                  {doc.page_count} pages · {doc.chunk_count} passages
                </p>
              </div>
            </li>
          ))}
        </ul>
      </div>

      <div className="border-t border-slate-800 px-4 py-3">
        <Link
          href="/admin"
          className="inline-flex items-center gap-2 text-xs font-medium text-slate-500 transition hover:text-teal-300 focus:outline-none focus:ring-2 focus:ring-teal-400 rounded"
        >
          <ShieldIcon className="h-4 w-4" />
          Admin: manage documents
        </Link>
      </div>
    </div>
  );
}
