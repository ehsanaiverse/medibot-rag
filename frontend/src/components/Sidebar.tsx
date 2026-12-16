import { useState } from "react";
import type { useChats } from "../hooks/useChats";
import type { useDocuments } from "../hooks/useDocuments";
import ConfirmDialog from "./ConfirmDialog";
import {
  ChatIcon, FileIcon, Logo, MoonIcon, Wordmark, PlusIcon, RefreshIcon, SidebarIcon, SunIcon, TrashIcon,
} from "./icons";

type Chats = ReturnType<typeof useChats>;
type Docs = ReturnType<typeof useDocuments>;

interface Props {
  open: boolean;
  onClose: () => void;
  chats: Chats;
  docs: Docs;
  dark: boolean;
  onToggleTheme: () => void;
  onNavigate: () => void;
}

const STATUS_LABEL: Record<string, string> = {
  pending: "Queued",
  processing: "Indexing",
  failed: "Failed",
};

export default function Sidebar({ open, onClose, chats, docs, dark, onToggleTheme, onNavigate }: Props) {
  const [pendingDelete, setPendingDelete] = useState<{ id: string; title: string } | null>(null);

  return (
    <>
      {open && (
        <button type="button" aria-label="Close sidebar" onClick={onClose}
          className="fixed inset-0 z-30 bg-black/40 lg:hidden" />
      )}
      <aside
        aria-label="Sidebar"
        className={`fixed inset-y-0 left-0 z-40 flex w-72 shrink-0 flex-col overflow-hidden border-r border-line bg-sidebar transition-all duration-200 lg:static lg:z-auto ${
          open ? "translate-x-0" : "-translate-x-full lg:w-0 lg:translate-x-0 lg:border-r-0"
        }`}
      >
        <div className="flex h-full w-72 flex-col">
          <div className="flex items-center justify-between px-3 py-3">
            <div className="flex items-center gap-2 px-1">
              <Logo />
              <Wordmark className="text-lg" />
            </div>
            <button type="button" onClick={onClose} aria-label="Collapse sidebar"
              className="rounded-lg p-2 text-muted hover:bg-hover hover:text-ink">
              <SidebarIcon />
            </button>
          </div>

          <div className="px-3">
            <button type="button" onClick={() => { chats.newChat(); onNavigate(); }}
              className="flex w-full items-center gap-2 rounded-xl px-3 py-2 text-sm font-medium text-accent-ink hover:bg-hover">
              <PlusIcon className="h-4 w-4" /> New chat
            </button>
          </div>

          <nav aria-label="Chats" className="mt-3 min-h-0 flex-1 overflow-y-auto px-3">
            <h2 className="px-2 pb-1 text-[11px] font-semibold uppercase tracking-wider text-muted">Chats</h2>
            {chats.chats.length === 0 && <p className="px-2 py-1 text-sm text-muted">No chats yet.</p>}
            <ul className="space-y-0.5">
              {chats.chats.map((c) => (
                <li key={c.id} className="group relative">
                  <button type="button" onClick={() => { chats.selectChat(c.id); onNavigate(); }}
                    aria-current={c.id === chats.activeId ? "page" : undefined}
                    className={`flex w-full items-center gap-2 rounded-lg px-2 py-1.5 pr-8 text-left text-sm ${
                      c.id === chats.activeId ? "bg-hover" : "hover:bg-hover/60"
                    }`}>
                    <ChatIcon className="h-4 w-4 shrink-0 text-muted" />
                    <span className="truncate">{c.title}</span>
                  </button>
                  <button type="button" onClick={() => chats.deleteChat(c.id)} aria-label={`Delete chat ${c.title}`}
                    disabled={chats.busy}
                    className="absolute right-1 top-1/2 -translate-y-1/2 rounded p-1 text-muted opacity-0 hover:text-danger focus:opacity-100 group-hover:opacity-100 disabled:hidden">
                    <TrashIcon className="h-4 w-4" />
                  </button>
                </li>
              ))}
            </ul>
          </nav>

          <section aria-label="Documents" className="max-h-[45%] min-h-0 overflow-y-auto border-t border-line px-3 py-3">
            <div className="flex items-center justify-between px-2 pb-1">
              <h2 className="text-[11px] font-semibold uppercase tracking-wider text-muted">
                Your documents{docs.documents ? ` (${docs.documents.length})` : ""}
              </h2>
              <button type="button" onClick={docs.refresh} disabled={docs.loading} aria-label="Refresh documents"
                className="rounded p-1 text-muted hover:text-ink disabled:opacity-50">
                <RefreshIcon className={docs.loading ? "h-3.5 w-3.5 animate-spin" : "h-3.5 w-3.5"} />
              </button>
            </div>
            {docs.loadError && <p className="rounded-lg bg-warn-soft px-2.5 py-2 text-xs" role="alert">{docs.loadError}</p>}
            {!docs.loadError && docs.documents?.length === 0 && (
              <p className="px-2 py-1 text-sm leading-relaxed text-muted">
                No documents yet. Use the paperclip in the message box to upload a PDF.
              </p>
            )}
            <ul className="space-y-0.5">
              {docs.documents?.map((d) => (
                <li key={d.id} className="group relative flex items-start gap-2 rounded-lg px-2 py-1.5 pr-8 hover:bg-hover/60">
                  <FileIcon className="mt-0.5 h-4 w-4 shrink-0 text-muted" />
                  <div className="min-w-0">
                    <p className="truncate text-sm" title={d.filename}>{d.title || d.filename}</p>
                    <p className="text-xs text-muted">
                      {d.status === "ready"
                        ? <><span className="mr-1.5 rounded-full bg-success-soft px-1.5 py-0.5 text-[10px] font-semibold text-success">Ready</span>{d.page_count} pages</>
                        : <span className={d.status === "failed" ? "text-danger" : ""}>{STATUS_LABEL[d.status] ?? d.status}</span>}
                    </p>
                  </div>
                  <button type="button" onClick={() => setPendingDelete({ id: d.id, title: d.title || d.filename })}
                    aria-label={`Delete ${d.title || d.filename}`}
                    className="absolute right-1 top-2 rounded p-1 text-muted opacity-0 hover:text-danger focus:opacity-100 group-hover:opacity-100 max-lg:opacity-100">
                    <TrashIcon className="h-4 w-4" />
                  </button>
                </li>
              ))}
            </ul>
          </section>

          <div className="flex items-center justify-between border-t border-line px-3 py-2.5">
            <span className="px-1 text-xs text-muted">Private to this browser</span>
            <button type="button" onClick={onToggleTheme} aria-label={dark ? "Switch to light theme" : "Switch to dark theme"}
              className="rounded-lg p-2 text-muted hover:bg-hover hover:text-ink">
              {dark ? <SunIcon className="h-4 w-4" /> : <MoonIcon className="h-4 w-4" />}
            </button>
          </div>
        </div>
      </aside>

      {pendingDelete && (
        <ConfirmDialog
          title="Delete document?"
          body={`"${pendingDelete.title}" and its indexed passages will be permanently removed. This cannot be undone.`}
          confirmLabel="Delete"
          onCancel={() => setPendingDelete(null)}
          onConfirm={() => { void docs.remove(pendingDelete.id); setPendingDelete(null); }}
        />
      )}
    </>
  );
}
