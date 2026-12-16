import { useEffect, useMemo, useRef, useState } from "react";
import Composer from "./components/Composer";
import IngestStack from "./components/IngestStack";
import Message from "./components/Message";
import Sidebar from "./components/Sidebar";
import { Logo, SidebarIcon, TrashIcon, Wordmark } from "./components/icons";
import { useChats } from "./hooks/useChats";
import { useDocuments } from "./hooks/useDocuments";
import { useTheme } from "./hooks/useTheme";

const SUGGESTIONS = [
  "Summarize the key points of my documents.",
  "What are the common symptoms mentioned?",
  "What treatments does the document describe?",
  "What warnings or precautions are listed?",
];

export default function App() {
  const chats = useChats();
  const docs = useDocuments();
  const { dark, toggle } = useTheme();
  const [sidebarOpen, setSidebarOpen] = useState(() => window.matchMedia("(min-width: 1024px)").matches);
  const scrollRef = useRef<HTMLDivElement>(null);
  const messages = useMemo(() => chats.active?.messages ?? [], [chats.active]);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" });
  }, [messages, chats.waking]);

  const closeIfMobile = () => {
    if (!window.matchMedia("(min-width: 1024px)").matches) setSidebarOpen(false);
  };

  return (
    <div className="flex h-dvh overflow-hidden">
      <Sidebar
        open={sidebarOpen} onClose={() => setSidebarOpen(false)} chats={chats} docs={docs}
        dark={dark} onToggleTheme={toggle} onNavigate={closeIfMobile}
      />
      <main className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-12 shrink-0 items-center gap-2 px-3">
          {!sidebarOpen && (
            <>
              <button type="button" onClick={() => setSidebarOpen(true)} aria-label="Open sidebar"
                className="rounded-lg p-2 text-muted hover:bg-hover hover:text-ink">
                <SidebarIcon />
              </button>
              <Logo className="h-6 w-6" />
            </>
          )}
          <h1 className="min-w-0 flex-1 truncate px-1 text-sm text-muted">{chats.active?.title ?? ""}</h1>
          {chats.active && (
            <button type="button" onClick={chats.clearActive} disabled={chats.busy}
              className="inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs text-muted hover:bg-hover hover:text-ink disabled:opacity-50">
              <TrashIcon className="h-3.5 w-3.5" /> Clear chat
            </button>
          )}
        </header>

        <div ref={scrollRef} className="min-h-0 flex-1 overflow-y-auto px-4">
          <div className="mx-auto flex w-full max-w-3xl flex-col gap-6 py-4">
            {messages.length === 0 && (
              <div className="pt-[10vh] text-center">
                <Logo className="mx-auto h-14 w-14" />
                <Wordmark className="mt-3 block text-xl" />
                <h2 className="mt-5 font-serif text-3xl sm:text-4xl">How can I help today?</h2>
                <p className="mx-auto mt-3 max-w-md text-sm leading-relaxed text-muted">
                  {docs.readyCount === 0
                    ? "Attach a medical PDF with the paperclip below, then ask questions. Answers cite the exact page."
                    : "Ask a question about your documents. Every answer cites the source page."}
                </p>
                {docs.readyCount > 0 && (
                  <div className="mx-auto mt-8 grid max-w-xl gap-2 text-left sm:grid-cols-2">
                    {SUGGESTIONS.map((q) => (
                      <button key={q} type="button" onClick={() => chats.send(q)}
                        className="rounded-2xl border border-line bg-surface px-4 py-3 text-sm hover:bg-hover">
                        {q}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            )}
            {messages.map((m) => (
              <Message key={m.id} message={m} onRetry={m.error ? () => chats.retry(m.id) : undefined} />
            ))}
            {chats.waking && (
              <p className="rounded-xl bg-accent-soft px-4 py-2.5 text-sm" role="status">
                MediBot is waking up. The free backend sleeps when idle, so the first answer can take
                up to a minute. Hang tight.
              </p>
            )}
          </div>
        </div>

        <Composer
          busy={chats.busy} notice={docs.notice}
          cards={<IngestStack uploads={docs.uploads} onDismiss={docs.dismissUpload} onRetry={docs.retryUpload} />}
          onSend={chats.send} onStop={chats.stop} onAttach={(f) => void docs.upload(f)}
          onDismissNotice={docs.dismissNotice} focusKey={chats.activeId}
        />
      </main>
    </div>
  );
}
