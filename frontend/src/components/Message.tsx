import type { ChatMessage } from "../lib/types";

/**
 * Safe rendering: paragraphs, "- " bullets, **bold** and [n] citation markers.
 * Everything is a React text node; model output never reaches the DOM as HTML.
 */
function renderInline(text: string, messageId: string, keyPrefix: string) {
  const parts = text.split(/(\*\*[^*]+\*\*|\[\d+\])/g).filter(Boolean);
  return parts.map((part, i) => {
    const key = `${keyPrefix}-${i}`;
    if (part.startsWith("**") && part.endsWith("**")) {
      return <strong key={key} className="font-semibold">{part.slice(2, -2)}</strong>;
    }
    const m = part.match(/^\[(\d+)\]$/);
    if (m) {
      return (
        <a key={key} href={`#citation-${messageId}-${m[1]}`} aria-label={`Source ${m[1]}`}
          className="mx-0.5 inline-flex h-4 min-w-4 items-center justify-center rounded bg-accent-soft px-1 align-super text-[10px] font-semibold text-accent-ink no-underline hover:opacity-80">
          {m[1]}
        </a>
      );
    }
    return <span key={key}>{part}</span>;
  });
}

function renderContent(content: string, messageId: string) {
  return content.split(/\n{2,}/).map((block, bi) => {
    const lines = block.split("\n").filter((l) => l.trim().length > 0);
    const isList = lines.length > 0 && lines.every((l) => /^\s*[-*•]\s+/.test(l));
    if (isList) {
      return (
        <ul key={bi} className="my-2 list-disc space-y-1 pl-5">
          {lines.map((line, li) => (
            <li key={li}>{renderInline(line.replace(/^\s*[-*•]\s+/, ""), messageId, `${bi}-${li}`)}</li>
          ))}
        </ul>
      );
    }
    return (
      <p key={bi} className="my-2 first:mt-0 last:mb-0">
        {lines.map((line, li) => (
          <span key={li}>
            {li > 0 && <br />}
            {renderInline(line, messageId, `${bi}-${li}`)}
          </span>
        ))}
      </p>
    );
  });
}

function Sources({ message }: { message: ChatMessage }) {
  if (!message.citations?.length) return null;
  return (
    <div className="mt-4 border-t border-line pt-3">
      <p className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-muted">Sources</p>
      <ol className="space-y-2">
        {message.citations.map((c) => (
          <li key={`${c.document_id}-${c.index}`} id={`citation-${message.id}-${c.index}`}
            className="scroll-mt-24 rounded-xl border border-line bg-surface px-3 py-2 text-xs">
            <span className="mr-2 inline-flex h-4 min-w-4 items-center justify-center rounded bg-accent-soft px-1 text-[10px] font-semibold text-accent-ink">
              {c.index}
            </span>
            <span className="font-medium">{c.title || c.filename}</span>
            <span className="text-muted"> · page {c.page}</span>
            <details className="mt-1">
              <summary className="cursor-pointer text-accent-ink">Show excerpt</summary>
              <p className="mt-1 leading-relaxed text-muted">{c.excerpt}</p>
            </details>
          </li>
        ))}
      </ol>
    </div>
  );
}

export default function Message({ message, onRetry }: { message: ChatMessage; onRetry?: () => void }) {
  if (message.role === "user") {
    return (
      <div className="flex justify-end">
        <div className="max-w-[85%] whitespace-pre-wrap break-words rounded-2xl bg-hover px-4 py-2.5 text-[15px] leading-relaxed">
          {message.content}
        </div>
      </div>
    );
  }
  return (
    <div className="text-[15.5px] leading-7">
      {message.content ? (
        renderContent(message.content, message.id)
      ) : message.streaming ? (
        <span className="inline-flex items-center gap-1.5 py-1" role="status" aria-label="MediBot is thinking">
          {[0, 150, 300].map((d) => (
            <span key={d} className="h-2 w-2 animate-bounce rounded-full bg-accent" style={{ animationDelay: `${d}ms` }} />
          ))}
        </span>
      ) : null}
      {message.streaming && message.content && (
        <span className="ml-1 inline-block h-4 w-1.5 animate-pulse bg-accent align-text-bottom" aria-hidden="true" />
      )}
      <Sources message={message} />
      {message.grounded === false && message.content && !message.streaming && (
        <p className="mt-2 rounded-lg bg-warn-soft px-3 py-2 text-xs">
          No matching passage was found in your documents for this question.
        </p>
      )}
      {message.error && (
        <div className="mt-2 rounded-lg bg-danger-soft px-3 py-2 text-sm text-danger" role="alert">
          {message.error}
          {onRetry && (
            <button type="button" onClick={onRetry} className="ml-3 font-semibold underline underline-offset-2">
              Retry
            </button>
          )}
        </div>
      )}
    </div>
  );
}
