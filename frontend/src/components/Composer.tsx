import { useEffect, useRef, useState } from "react";
import type { Notice } from "../hooks/useDocuments";
import { ArrowUpIcon, PaperclipIcon, StopIcon, XIcon } from "./icons";

interface Props {
  busy: boolean;
  uploading: boolean;
  notice: Notice | null;
  onSend: (text: string) => void;
  onStop: () => void;
  onAttach: (file: File) => void;
  onDismissNotice: () => void;
  focusKey: string | null;
}

export default function Composer({
  busy, uploading, notice, onSend, onStop, onAttach, onDismissNotice, focusKey,
}: Props) {
  const [text, setText] = useState("");
  const ref = useRef<HTMLTextAreaElement>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  // Auto-grow up to ~8 lines.
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 200)}px`;
  }, [text]);

  useEffect(() => {
    ref.current?.focus();
  }, [focusKey, busy]);

  const submit = () => {
    if (!text.trim() || busy) return;
    onSend(text);
    setText("");
  };

  return (
    <div className="px-4 pb-3 pt-2">
      <div className="mx-auto w-full max-w-3xl">
        {notice && (
          <div role="status"
            className={`mb-2 flex items-start justify-between gap-3 rounded-xl px-3.5 py-2 text-sm ${
              notice.kind === "error" ? "bg-danger-soft text-danger" : "bg-accent-soft"
            }`}>
            <span>{notice.text}</span>
            <button type="button" onClick={onDismissNotice} aria-label="Dismiss" className="mt-0.5 shrink-0 opacity-70 hover:opacity-100">
              <XIcon className="h-4 w-4" />
            </button>
          </div>
        )}
        <form
          onSubmit={(e) => { e.preventDefault(); submit(); }}
          className="rounded-3xl border border-line bg-surface p-2.5 shadow-sm transition focus-within:border-accent/60 focus-within:shadow-md"
        >
          <label htmlFor="chat-input" className="sr-only">Ask a question about your documents</label>
          <textarea
            id="chat-input" ref={ref} rows={1} maxLength={2000} value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault();
                submit();
              }
            }}
            placeholder="Ask MediBot about your documents"
            className="block max-h-[200px] w-full resize-none bg-transparent px-2.5 pb-1 pt-1.5 text-[15.5px] placeholder:text-muted focus:outline-none"
          />
          <div className="mt-1 flex items-center justify-between">
            <input ref={fileRef} type="file" accept="application/pdf,.pdf" className="hidden"
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) onAttach(f);
                e.target.value = "";
              }} />
            <button type="button" onClick={() => fileRef.current?.click()} disabled={uploading}
              aria-label="Attach a PDF" title="Attach a PDF"
              className="flex h-9 w-9 items-center justify-center rounded-full text-muted hover:bg-hover hover:text-ink disabled:opacity-50">
              <PaperclipIcon className={uploading ? "h-5 w-5 animate-pulse" : "h-5 w-5"} />
            </button>
            {busy ? (
              <button type="button" onClick={onStop} aria-label="Stop generating"
                className="flex h-9 w-9 items-center justify-center rounded-full bg-accent text-white hover:bg-accent-hover dark:text-black">
                <StopIcon />
              </button>
            ) : (
              <button type="submit" disabled={!text.trim()} aria-label="Send message"
                className="flex h-9 w-9 items-center justify-center rounded-full bg-accent text-white hover:bg-accent-hover disabled:cursor-not-allowed disabled:opacity-40 dark:text-black">
                <ArrowUpIcon className="h-5 w-5" />
              </button>
            )}
          </div>
        </form>
        <p className="mt-2 text-center text-[11px] leading-relaxed text-muted">
          MediBot answers from your uploaded documents only and is not a substitute for professional
          medical advice. In an emergency, contact your local emergency services.
        </p>
      </div>
    </div>
  );
}
