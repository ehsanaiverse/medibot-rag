import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ApiError, streamChat } from "../lib/api";
import {
  loadActiveId, loadChats, newId, saveActiveId, saveChats, successfulHistory, titleFrom,
} from "../lib/storage";
import type { Chat, ChatMessage } from "../lib/types";

const WAKING_AFTER_MS = 6000;

export function useChats() {
  const [chats, setChats] = useState<Chat[]>(loadChats);
  const [activeId, setActiveId] = useState<string | null>(() => {
    const id = loadActiveId();
    return id && loadChats().some((c) => c.id === id) ? id : null;
  });
  const [busy, setBusy] = useState(false);
  const [waking, setWaking] = useState(false);
  const abortRef = useRef<AbortController | null>(null);

  // Persist everything; errored/interrupted replies stay so they can be retried.
  useEffect(() => saveChats(chats), [chats]);
  useEffect(() => saveActiveId(activeId), [activeId]);

  const active = useMemo(() => chats.find((c) => c.id === activeId) ?? null, [chats, activeId]);
  const sortedChats = useMemo(
    () => [...chats].sort((a, b) => b.updatedAt - a.updatedAt),
    [chats],
  );

  const patchMessage = useCallback(
    (chatId: string, messageId: string, fn: (m: ChatMessage) => ChatMessage) =>
      setChats((prev) =>
        prev.map((c) =>
          c.id === chatId
            ? { ...c, messages: c.messages.map((m) => (m.id === messageId ? fn(m) : m)) }
            : c,
        ),
      ),
    [],
  );

  const runStream = useCallback(
    async (chatId: string, question: string, historyBase: ChatMessage[], retryId?: string) => {
      const assistantId = retryId ?? newId();
      const fresh: ChatMessage = { id: assistantId, role: "assistant", content: "", streaming: true };
      setChats((prev) =>
        prev.map((c) => {
          if (c.id !== chatId) return c;
          // Retry resets the failed reply in place so it keeps its position.
          const messages = retryId
            ? c.messages.map((m) => (m.id === retryId ? fresh : m))
            : [...c.messages, fresh];
          return { ...c, updatedAt: Date.now(), messages };
        }),
      );
      setBusy(true);
      setWaking(false);

      const controller = new AbortController();
      abortRef.current = controller;
      // Free-tier backend sleeps when idle; warn if the first event is slow.
      const wakeTimer = setTimeout(() => setWaking(true), WAKING_AFTER_MS);

      // Failed/interrupted turns are never sent to the backend.
      const history = successfulHistory(historyBase);
      const patch = (fn: (m: ChatMessage) => ChatMessage) => patchMessage(chatId, assistantId, fn);

      try {
        await streamChat(
          question,
          history,
          (event) => {
            clearTimeout(wakeTimer);
            setWaking(false);
            if (event.type === "citations") {
              patch((m) => ({
                ...m, citations: event.citations, grounded: event.grounded, kind: event.kind,
              }));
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
          // Keep a partial answer; with nothing received, offer a retry.
          patch((m) => ({
            ...m, streaming: false,
            error: m.content ? undefined : "Stopped before a reply arrived.",
          }));
        } else {
          const message =
            err instanceof ApiError
              ? err.status === 429
                ? "Too many requests right now. Please wait a moment and retry."
                : err.message
              : "Could not reach the MediBot backend. It may be waking up from sleep. Please retry in a few seconds.";
          patch((m) => ({ ...m, streaming: false, error: message }));
        }
      } finally {
        clearTimeout(wakeTimer);
        setWaking(false);
        setBusy(false);
        abortRef.current = null;
      }
    },
    [patchMessage],
  );

  const send = useCallback(
    (raw: string) => {
      const question = raw.trim();
      if (!question || busy) return;
      const userMessage: ChatMessage = { id: newId(), role: "user", content: question };
      let chatId = activeId;
      const historyBase = active?.messages ?? [];
      if (chatId && chats.some((c) => c.id === chatId)) {
        setChats((prev) =>
          prev.map((c) =>
            c.id === chatId
              ? { ...c, updatedAt: Date.now(), messages: [...c.messages, userMessage] }
              : c,
          ),
        );
      } else {
        chatId = newId();
        const created: Chat = {
          id: chatId,
          title: titleFrom(question),
          updatedAt: Date.now(),
          messages: [userMessage],
        };
        setChats((prev) => [created, ...prev]);
        setActiveId(chatId);
      }
      void runStream(chatId, question, historyBase);
    },
    [active, activeId, busy, chats, runStream],
  );

  const retry = useCallback(
    (failedId: string) => {
      if (!active || busy) return;
      const idx = active.messages.findIndex((m) => m.id === failedId);
      const userIdx = active.messages.slice(0, idx).map((m) => m.role).lastIndexOf("user");
      if (userIdx < 0) return;
      const question = active.messages[userIdx].content;
      const historyBase = active.messages.slice(0, userIdx);
      const chatId = active.id;
      void runStream(chatId, question, historyBase, failedId);
    },
    [active, busy, runStream],
  );

  const stop = useCallback(() => abortRef.current?.abort(), []);
  const newChat = useCallback(() => {
    if (!busy) setActiveId(null);
  }, [busy]);
  const selectChat = useCallback(
    (id: string) => {
      if (!busy) setActiveId(id);
    },
    [busy],
  );
  const deleteChat = useCallback(
    (id: string) => {
      if (busy) return;
      setChats((prev) => prev.filter((c) => c.id !== id));
      setActiveId((cur) => (cur === id ? null : cur));
    },
    [busy],
  );
  /** Clear = remove the current conversation and return to an empty chat. */
  const clearActive = useCallback(() => {
    if (activeId) deleteChat(activeId);
  }, [activeId, deleteChat]);

  return {
    chats: sortedChats, active, activeId, busy, waking,
    send, retry, stop, newChat, selectChat, deleteChat, clearActive,
  };
}
