"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import DocumentsPanel from "@/components/DocumentsPanel";
import MessageBubble, { type ChatMessage } from "@/components/MessageBubble";
import { MenuIcon, SendIcon, StethoscopeIcon, StopIcon, TrashIcon } from "@/components/icons";
import { ApiError, streamChat, type HistoryMessage } from "@/lib/api";

const STORAGE_KEY = "medibot-messages-v1";
const SUGGESTED_QUESTIONS = [
  "What are the common symptoms of diabetes?",
  "How is hypertension diagnosed and managed?",
  "What does the document say about fever treatment?",
  "Summarize the key points of the loaded documents.",
];

function newId(): string {
  return Math.random().toString(36).slice(2) + Date.now().toString(36);
}

export default function Home() {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [waking, setWaking] = useState(false);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [restored, setRestored] = useState(false);
  const abortRef = useRef<AbortController | null>(null);
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);

  // Restore conversation (client-side only; backend is stateless).
  useEffect(() => {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (raw) {
        const parsed = JSON.parse(raw) as ChatMessage[];
        // Syncing from localStorage (external system) after mount.
        // eslint-disable-next-line react-hooks/set-state-in-effect
        setMessages(parsed.filter((m) => m.content && !m.error));
      }
    } catch {
      // corrupted storage: start fresh
    }
    setRestored(true);
  }, []);

  useEffect(() => {
    // Do not persist until restore ran, or the initial [] overwrites saved history.
    if (!restored) return;
    try {
      const settled = messages.filter((m) => !m.streaming && m.content);
      localStorage.setItem(STORAGE_KEY, JSON.stringify(settled.slice(-50)));
    } catch {
      // storage full/unavailable: chat still works in memory
    }
  }, [messages, restored]);

  useEffect(() => {
    const el = scrollRef.current;
    if (el) el.scrollTo({ top: el.scrollHeight, behavior: "smooth" });
  }, [messages, waking]);

  const runStream = useCallback(
    async (question: string, historyBase: ChatMessage[]) => {
      const assistantId = newId();
      setMessages((prev) => [
        ...prev,
        { id: assistantId, role: "assistant", content: "", streaming: true },
      ]);
      setBusy(true);
      setWaking(false);

      const controller = new AbortController();
      abortRef.current = controller;
      // Free-tier backend sleeps when idle; warn if the first event is slow.
      const wakeTimer = setTimeout(() => setWaking(true), 6000);

      const history: HistoryMessage[] = historyBase
        .filter((m) => m.content && !m.error)
        .slice(-10)
        .map((m) => ({ role: m.role, content: m.content.slice(0, 4000) }));

      const patch = (fn: (m: ChatMessage) => ChatMessage) =>
        setMessages((prev) => prev.map((m) => (m.id === assistantId ? fn(m) : m)));

      try {
        await streamChat(
          question,
          history,
          (event) => {
            clearTimeout(wakeTimer);
            setWaking(false);
            if (event.type === "citations") {
              patch((m) => ({ ...m, citations: event.citations, grounded: event.grounded }));
            } else if (event.type === "token") {
              patch((m) => ({ ...m, content: m.content + event.content }));
            } else if (event.type === "done") {
              patch((m) => ({ ...m, disclaimer: event.disclaimer, streaming: false }));
            } else if (event.type === "error") {
              patch((m) => ({ ...m, error: event.message, streaming: false }));
            }
          },
          controller.signal,
        );
        patch((m) => ({ ...m, streaming: false }));
      } catch (err) {
        if (err instanceof DOMException && err.name === "AbortError") {
          patch((m) => ({
            ...m,
            streaming: false,
            content: m.content || "Stopped.",
          }));
        } else {
          const message =
            err instanceof ApiError
              ? err.status === 429
                ? "Too many requests right now. Please wait a moment and retry."
                : err.message
              : "Could not reach the MediBot backend. It may be waking up from sleep — please retry in a few seconds.";
          patch((m) => ({ ...m, streaming: false, error: message }));
        }
      } finally {
        clearTimeout(wakeTimer);
        setWaking(false);
        setBusy(false);
        abortRef.current = null;
        textareaRef.current?.focus();
      }
    },
    [],
  );

  const send = useCallback(
    (raw: string) => {
      const question = raw.trim();
      if (!question || busy) return;
      const userMessage: ChatMessage = { id: newId(), role: "user", content: question };
      const historyBase = messages;
      setMessages((prev) => [...prev, userMessage]);
      setInput("");
      void runStream(question, historyBase);
    },
    [busy, messages, runStream],
  );

  const retry = useCallback(
    (failedAssistantId: string) => {
      const idx = messages.findIndex((m) => m.id === failedAssistantId);
      const userMsg = [...messages.slice(0, idx)].reverse().find((m) => m.role === "user");
      if (!userMsg || busy) return;
      const historyBase = messages.slice(0, messages.indexOf(userMsg));
      setMessages((prev) => prev.filter((m) => m.id !== failedAssistantId));
      void runStream(userMsg.content, historyBase);
    },
    [busy, messages, runStream],
  );

  const clearChat = () => {
    if (busy) return;
    setMessages([]);
    localStorage.removeItem(STORAGE_KEY);
  };

  return (
    <div className="flex h-dvh overflow-hidden">
      {/* Sidebar: documents (desktop) */}
      <aside className="hidden w-80 shrink-0 border-r border-slate-800 bg-[#0e1626] lg:block">
        <DocumentsPanel />
      </aside>

      {/* Sidebar drawer (mobile) */}
      {sidebarOpen && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <button
            type="button"
            aria-label="Close documents panel"
            className="absolute inset-0 bg-black/60"
            onClick={() => setSidebarOpen(false)}
          />
          <aside className="absolute inset-y-0 left-0 w-80 max-w-[85vw] border-r border-slate-800 bg-[#0e1626] shadow-2xl">
            <DocumentsPanel />
          </aside>
        </div>
      )}

      <main className="flex min-w-0 flex-1 flex-col">
        <header className="flex items-center gap-3 border-b border-slate-800 bg-[#0e1626]/80 px-4 py-3 backdrop-blur sm:px-6">
          <button
            type="button"
            onClick={() => setSidebarOpen(true)}
            className="rounded-md p-2 text-slate-300 hover:bg-slate-800 focus:outline-none focus:ring-2 focus:ring-teal-400 lg:hidden"
            aria-label="Open documents panel"
          >
            <MenuIcon />
          </button>
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-teal-500/15 text-teal-300">
            <StethoscopeIcon />
          </div>
          <div className="min-w-0 flex-1">
            <h1 className="text-lg font-semibold leading-tight text-slate-50">MediBot</h1>
            <p className="truncate text-xs text-slate-400">
              AI medical assistant · answers grounded in loaded documents, with citations
            </p>
          </div>
          {messages.length > 0 && (
            <button
              type="button"
              onClick={clearChat}
              disabled={busy}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 px-3 py-1.5 text-xs font-medium text-slate-300 transition hover:border-slate-500 hover:text-white focus:outline-none focus:ring-2 focus:ring-teal-400 disabled:opacity-50"
            >
              <TrashIcon className="h-3.5 w-3.5" />
              Clear chat
            </button>
          )}
        </header>

        <div ref={scrollRef} className="min-h-0 flex-1 overflow-y-auto px-4 py-6 sm:px-6">
          <div className="mx-auto flex w-full max-w-3xl flex-col gap-4">
            {messages.length === 0 && (
              <div className="pt-10 text-center sm:pt-16">
                <div className="mx-auto mb-4 flex h-16 w-16 items-center justify-center rounded-2xl bg-teal-500/15 text-teal-300">
                  <StethoscopeIcon className="h-9 w-9" />
                </div>
                <h2 className="text-2xl font-semibold text-slate-50">
                  Ask MediBot a medical question
                </h2>
                <p className="mx-auto mt-2 max-w-md text-sm leading-relaxed text-slate-400">
                  Answers come only from the medical documents loaded by the admin,
                  with the exact source page cited for every claim.
                </p>
                <div className="mx-auto mt-8 grid max-w-xl gap-2 text-left sm:grid-cols-2">
                  {SUGGESTED_QUESTIONS.map((q) => (
                    <button
                      key={q}
                      type="button"
                      onClick={() => send(q)}
                      className="rounded-xl border border-slate-700/70 bg-slate-800/40 px-4 py-3 text-sm text-slate-200 transition hover:border-teal-500/60 hover:bg-slate-800 focus:outline-none focus:ring-2 focus:ring-teal-400"
                    >
                      {q}
                    </button>
                  ))}
                </div>
              </div>
            )}

            {messages.map((m) => (
              <MessageBubble
                key={m.id}
                message={m}
                onRetry={m.error ? () => retry(m.id) : undefined}
              />
            ))}

            {waking && (
              <p className="rounded-lg bg-teal-500/10 px-4 py-2.5 text-sm text-teal-200" role="status">
                MediBot is waking up — the free backend sleeps when idle, so the first
                answer can take up to a minute. Hang tight.
              </p>
            )}
          </div>
        </div>

        <div className="border-t border-slate-800 bg-[#0e1626]/80 px-4 py-3 backdrop-blur sm:px-6">
          <form
            className="mx-auto w-full max-w-3xl"
            onSubmit={(e) => {
              e.preventDefault();
              send(input);
            }}
          >
            <div className="flex items-end gap-2 rounded-2xl border border-slate-700 bg-slate-800/60 p-2 focus-within:border-teal-500/70 focus-within:ring-2 focus-within:ring-teal-500/30">
              <label htmlFor="chat-input" className="sr-only">
                Ask a medical question
              </label>
              <textarea
                id="chat-input"
                ref={textareaRef}
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    send(input);
                  }
                }}
                rows={1}
                maxLength={2000}
                placeholder="Ask a question about the loaded medical documents…"
                className="max-h-36 min-h-10 flex-1 resize-none bg-transparent px-2 py-2 text-[15px] text-slate-100 placeholder:text-slate-500 focus:outline-none"
              />
              {busy ? (
                <button
                  type="button"
                  onClick={() => abortRef.current?.abort()}
                  className="inline-flex h-10 items-center gap-1.5 rounded-xl bg-red-500/90 px-4 text-sm font-semibold text-white transition hover:bg-red-500 focus:outline-none focus:ring-2 focus:ring-red-300"
                  aria-label="Stop generating"
                >
                  <StopIcon className="h-4 w-4" />
                  Stop
                </button>
              ) : (
                <button
                  type="submit"
                  disabled={!input.trim()}
                  className="inline-flex h-10 items-center gap-1.5 rounded-xl bg-teal-600 px-4 text-sm font-semibold text-white transition hover:bg-teal-500 focus:outline-none focus:ring-2 focus:ring-teal-300 disabled:cursor-not-allowed disabled:opacity-40"
                  aria-label="Send question"
                >
                  <SendIcon className="h-4 w-4" />
                  Send
                </button>
              )}
            </div>
            <p className="mt-2 text-center text-[11px] leading-relaxed text-slate-500">
              MediBot answers from loaded documents only and is{" "}
              <strong className="font-semibold text-slate-400">
                not a substitute for professional medical advice
              </strong>
              . In an emergency, contact your local emergency services immediately.
            </p>
          </form>
        </div>
      </main>
    </div>
  );
}
