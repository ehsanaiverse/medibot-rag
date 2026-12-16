import type { Chat, ChatMessage, HistoryMessage } from "./types";

const CHATS_KEY = "medibot-chats-v2";
const ACTIVE_KEY = "medibot-active-chat";
const LEGACY_KEY = "medibot-messages-v1";
const MAX_CHATS = 30;
const MAX_MESSAGES = 50;

/** The backend is stateless; only the last 10 settled messages are sent. */
export const HISTORY_LIMIT = 10;

export function newId(): string {
  return Math.random().toString(36).slice(2) + Date.now().toString(36);
}

export function titleFrom(text: string): string {
  const t = text.trim().replace(/\s+/g, " ");
  return t.length > 40 ? `${t.slice(0, 40)}…` : t || "New chat";
}

/**
 * Repair a stored conversation: an assistant message that was still streaming
 * when the page closed becomes an error, and a user message with no reply
 * after it gets an error reply, so every turn can be retried.
 */
function normalizeMessages(messages: ChatMessage[]): ChatMessage[] {
  const out: ChatMessage[] = [];
  for (const m of messages) {
    if (m.role === "assistant") {
      if (m.streaming) {
        out.push({ ...m, streaming: false, error: m.error ?? "Interrupted. Retry." });
      } else if (m.content || m.error) {
        out.push(m);
      }
      continue;
    }
    if (out.length && out[out.length - 1].role === "user") {
      out.push({ id: newId(), role: "assistant", content: "", error: "No reply received. Retry." });
    }
    out.push(m);
  }
  if (out.length && out[out.length - 1].role === "user") {
    out.push({ id: newId(), role: "assistant", content: "", error: "No reply received. Retry." });
  }
  return out;
}

/** Only complete user+assistant turns that succeeded count as history (last 10 messages). */
export function successfulHistory(messages: ChatMessage[]): HistoryMessage[] {
  const out: HistoryMessage[] = [];
  for (let i = 0; i < messages.length - 1; i++) {
    const user = messages[i];
    const reply = messages[i + 1];
    if (
      user.role === "user" && user.content &&
      reply.role === "assistant" && reply.content && !reply.error && !reply.streaming
    ) {
      out.push({ role: "user", content: user.content.slice(0, 4000) });
      out.push({ role: "assistant", content: reply.content.slice(0, 4000) });
    }
  }
  return out.slice(-HISTORY_LIMIT);
}

export function loadChats(): Chat[] {
  try {
    const raw = localStorage.getItem(CHATS_KEY);
    if (raw) {
      const parsed = JSON.parse(raw) as Chat[];
      return parsed.map((c) => ({ ...c, messages: normalizeMessages(c.messages) }));
    }
    // One-time migration of the previous single-conversation storage.
    const legacy = localStorage.getItem(LEGACY_KEY);
    if (legacy) {
      const messages = (JSON.parse(legacy) as ChatMessage[]).filter((m) => m.content && !m.error);
      localStorage.removeItem(LEGACY_KEY);
      const first = messages.find((m) => m.role === "user");
      if (messages.length && first) {
        return [{
          id: newId(), title: titleFrom(first.content), updatedAt: Date.now(),
          messages: normalizeMessages(messages),
        }];
      }
    }
  } catch {
    // corrupted storage: start fresh
  }
  return [];
}

export function saveChats(chats: Chat[]): void {
  try {
    // Errored and in-flight messages are persisted too; loadChats repairs them.
    const kept = chats
      .map((c) => ({
        ...c,
        messages: c.messages.filter((m) => m.content || m.error || m.streaming).slice(-MAX_MESSAGES),
      }))
      .filter((c) => c.messages.length > 0)
      .sort((a, b) => b.updatedAt - a.updatedAt)
      .slice(0, MAX_CHATS);
    localStorage.setItem(CHATS_KEY, JSON.stringify(kept));
  } catch {
    // storage full/unavailable: chat still works in memory
  }
}

export function loadActiveId(): string | null {
  try {
    return localStorage.getItem(ACTIVE_KEY);
  } catch {
    return null;
  }
}

export function saveActiveId(id: string | null): void {
  try {
    if (id) localStorage.setItem(ACTIVE_KEY, id);
    else localStorage.removeItem(ACTIVE_KEY);
  } catch {
    // ignore
  }
}
