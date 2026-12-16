const KEY = "medibot-user-id";
const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

function generateUuid(): string {
  if (typeof crypto.randomUUID === "function") return crypto.randomUUID();
  // Insecure contexts (plain http on a LAN) lack randomUUID.
  const b = crypto.getRandomValues(new Uint8Array(16));
  b[6] = (b[6] & 0x0f) | 0x40;
  b[8] = (b[8] & 0x3f) | 0x80;
  const h = Array.from(b, (x) => x.toString(16).padStart(2, "0")).join("");
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`;
}

let cached: string | null = null;

/** Anonymous per-browser identity, sent as X-User-Id. Not authentication. */
export function getUserId(): string {
  if (cached) return cached;
  try {
    const stored = localStorage.getItem(KEY);
    if (stored && UUID_RE.test(stored)) {
      cached = stored;
      return stored;
    }
  } catch {
    // storage blocked: fall through to an in-memory id
  }
  cached = generateUuid();
  try {
    localStorage.setItem(KEY, cached);
  } catch {
    // identity lasts for this tab only
  }
  return cached;
}
