"use client";

import type { Citation } from "@/lib/api";

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  citations?: Citation[];
  grounded?: boolean;
  disclaimer?: string;
  error?: string;
  streaming?: boolean;
}

/**
 * Safe answer rendering: paragraphs, "- " bullet lines, **bold** and [n]
 * citation markers. Everything is rendered as React text nodes — no raw HTML
 * from the model ever reaches the DOM.
 */
function renderInline(text: string, messageId: string, keyPrefix: string) {
  const parts = text.split(/(\*\*[^*]+\*\*|\[\d+\])/g).filter(Boolean);
  return parts.map((part, i) => {
    const key = `${keyPrefix}-${i}`;
    if (part.startsWith("**") && part.endsWith("**")) {
      return (
        <strong key={key} className="font-semibold text-slate-50">
          {part.slice(2, -2)}
        </strong>
      );
    }
    const citationMatch = part.match(/^\[(\d+)\]$/);
    if (citationMatch) {
      const n = citationMatch[1];
      return (
        <a
          key={key}
          href={`#citation-${messageId}-${n}`}
          className="mx-0.5 inline-flex h-4 min-w-4 items-center justify-center rounded bg-teal-500/20 px-1 align-super text-[10px] font-semibold text-teal-300 no-underline hover:bg-teal-500/35 focus:outline-none focus:ring-2 focus:ring-teal-400"
          aria-label={`Source ${n}`}
        >
          {n}
        </a>
      );
    }
    return <span key={key}>{part}</span>;
  });
}

function renderContent(content: string, messageId: string) {
  const blocks = content.split(/\n{2,}/);
  return blocks.map((block, bi) => {
    const lines = block.split("\n").filter((l) => l.trim().length > 0);
    const isList = lines.length > 0 && lines.every((l) => /^\s*[-*•]\s+/.test(l));
    if (isList) {
      return (
        <ul key={bi} className="my-2 list-disc space-y-1 pl-5">
          {lines.map((line, li) => (
            <li key={li}>
              {renderInline(line.replace(/^\s*[-*•]\s+/, ""), messageId, `${bi}-${li}`)}
            </li>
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

function Citations({ message }: { message: ChatMessage }) {
  if (!message.citations || message.citations.length === 0) return null;
  return (
    <div className="mt-3 border-t border-slate-700/60 pt-3">
      <p className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-teal-300/90">
        Sources
      </p>
      <ol className="space-y-2">
        {message.citations.map((c) => (
          <li
            key={`${c.document_id}-${c.index}`}
            id={`citation-${message.id}-${c.index}`}
            className="scroll-mt-24 rounded-lg bg-slate-800/70 px-3 py-2 text-xs text-slate-300"
          >
            <span className="mr-2 inline-flex h-4 min-w-4 items-center justify-center rounded bg-teal-500/20 px-1 text-[10px] font-semibold text-teal-300">
              {c.index}
            </span>
            <span className="font-medium text-slate-100">{c.title || c.filename}</span>
            <span className="text-slate-400"> · page {c.page}</span>
            <details className="mt-1">
              <summary className="cursor-pointer text-teal-300/90 hover:text-teal-200 focus:outline-none focus:ring-2 focus:ring-teal-400 rounded">
                Show excerpt
              </summary>
              <p className="mt-1 leading-relaxed text-slate-400">{c.excerpt}</p>
            </details>
          </li>
        ))}
      </ol>
    </div>
  );
}

export default function MessageBubble({
  message,
  onRetry,
}: {
  message: ChatMessage;
  onRetry?: () => void;
}) {
  const isUser = message.role === "user";
  return (
    <div className={`flex ${isUser ? "justify-end" : "justify-start"}`}>
      <div
        className={
          isUser
            ? "max-w-[85%] rounded-2xl rounded-br-sm bg-teal-600 px-4 py-3 text-[15px] leading-relaxed text-white shadow-sm sm:max-w-[75%]"
            : "w-full max-w-[92%] rounded-2xl rounded-bl-sm border border-slate-700/60 bg-slate-800/60 px-4 py-3 text-[15px] leading-relaxed text-slate-200 shadow-sm sm:max-w-[85%]"
        }
      >
        {message.content ? (
          renderContent(message.content, message.id)
        ) : message.streaming ? (
          <span className="inline-flex items-center gap-1.5 py-1" role="status" aria-label="MediBot is thinking">
            <span className="h-2 w-2 animate-bounce rounded-full bg-teal-400 [animation-delay:0ms]" />
            <span className="h-2 w-2 animate-bounce rounded-full bg-teal-400 [animation-delay:150ms]" />
            <span className="h-2 w-2 animate-bounce rounded-full bg-teal-400 [animation-delay:300ms]" />
          </span>
        ) : null}
        {message.streaming && message.content && (
          <span className="ml-1 inline-block h-4 w-1.5 animate-pulse bg-teal-400 align-text-bottom" aria-hidden="true" />
        )}
        {!isUser && <Citations message={message} />}
        {!isUser && message.grounded === false && message.content && !message.streaming && (
          <p className="mt-2 text-xs text-amber-300/90">
            No matching passage was found in the loaded documents for this question.
          </p>
        )}
        {message.error && (
          <div className="mt-2 rounded-lg bg-red-500/10 px-3 py-2 text-sm text-red-300" role="alert">
            {message.error}
            {onRetry && (
              <button
                type="button"
                onClick={onRetry}
                className="ml-3 font-semibold text-red-200 underline underline-offset-2 hover:text-white focus:outline-none focus:ring-2 focus:ring-red-400 rounded"
              >
                Retry
              </button>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
