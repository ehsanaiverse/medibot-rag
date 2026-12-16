import type { Chat, ChatMessage } from "./types";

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

export function loadChats(): Chat[] {
  try {
    const raw = localStorage.getItem(CHATS_KEY);
    if (raw) {
      const parsed = JSON.parse(raw) as Chat[];
      return parsed.map((c) => ({
        ...c,
        messages: c.messages.filter((m) => m.content && !m.error),
      }));
    }
    // One-time migration of the previous single-conversation storage.
    const legacy = localStorage.getItem(LEGACY_KEY);
    if (legacy) {
      const messages = (JSON.parse(legacy) as ChatMessage[]).filter((m) => m.content && !m.error);
      localStorage.removeItem(LEGACY_KEY);
      const first = messages.find((m) => m.role === "user");
      if (messages.length && first) {
        return [{ id: newId(), title: titleFrom(first.content), updatedAt: Date.now(), messages }];
      }
    }
  } catch {
    // corrupted storage: start fresh
  }
  return [];
}

export function saveChats(chats: Chat[]): void {
  try {
    const settled = chats
      .map((c) => ({
        ...c,
        messages: c.messages.filter((m) => !m.streaming && m.content).slice(-MAX_MESSAGES),
      }))
      .filter((c) => c.messages.length > 0)
      .sort((a, b) => b.updatedAt - a.updatedAt)
      .slice(0, MAX_CHATS);
    localStorage.setItem(CHATS_KEY, JSON.stringify(settled));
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
