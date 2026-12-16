import { useState } from "react";
import { displayPercent, formatBytes, STEPS, statusText, stepStates, type StepState } from "../lib/ingest";
import type { UploadItem } from "../lib/types";
import { CheckIcon, FileIcon, SpinnerIcon, XIcon } from "./icons";

interface Props {
  item: UploadItem;
  onDismiss: (id: string) => void;
  onRetry: (id: string) => void;
}

function Marker({ state }: { state: StepState }) {
  if (state === "done") {
    return <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-accent text-on-accent"><CheckIcon className="h-3 w-3" /></span>;
  }
  if (state === "failed") {
    return <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-danger text-on-accent"><XIcon className="h-3 w-3" /></span>;
  }
  if (state === "active") {
    return <span className="flex h-5 w-5 shrink-0 items-center justify-center text-accent-ink"><SpinnerIcon className="h-5 w-5" /></span>;
  }
  return <span className="h-5 w-5 shrink-0 rounded-full border-2 border-line" />;
}

export default function IngestCard({ item, onDismiss, onRetry }: Props) {
  const [expanded, setExpanded] = useState(false);

  if (item.phase === "ready" && item.collapsed) {
    return (
      <div role="status" className="flex items-center gap-2 rounded-xl bg-success-soft px-3 py-2 text-sm text-success">
        <CheckIcon className="h-4 w-4 shrink-0" />
        <span className="truncate">{item.name} is ready</span>
      </div>
    );
  }

  const states = stepStates(item);
  const pct = displayPercent(item);
  const failed = item.phase === "failed";
  // On phones only the step that matters is shown until the user expands the list.
  const focus = (() => {
    const f = states.indexOf("failed");
    if (f >= 0) return f;
    const a = states.indexOf("active");
    if (a >= 0) return a;
    return item.phase === "ready" ? STEPS.length - 1 : 0;
  })();
  const closable = item.phase !== "processing";
  const subline = [item.size !== null ? formatBytes(item.size) : null, statusText(item)]
    .filter(Boolean)
    .join(" · ");

  return (
    <div className="rounded-2xl border border-line bg-surface p-3 shadow-sm sm:p-4">
      <div className="flex items-center gap-3">
        <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-accent-soft text-accent-ink">
          <FileIcon className="h-5 w-5" />
        </span>
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-medium" title={item.name}>{item.name}</p>
          <p className="truncate text-xs text-muted" aria-live="polite">{subline}</p>
        </div>
        <span className={`text-sm font-semibold tabular-nums ${failed ? "text-danger" : "text-accent-ink"}`}>{pct}%</span>
        {closable && (
          <button type="button" onClick={() => onDismiss(item.id)}
            aria-label={item.phase === "uploading" ? "Cancel upload" : failed ? "Dismiss and delete" : "Dismiss"}
            title={item.phase === "uploading" ? "Cancel upload" : failed ? "Dismiss and delete" : "Dismiss"}
            className="rounded-lg p-1.5 text-muted hover:bg-hover hover:text-ink">
            <XIcon className="h-4 w-4" />
          </button>
        )}
      </div>

      <div role="progressbar" aria-label={`${item.name} progress`} aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct}
        className="mt-3 h-1.5 w-full overflow-hidden rounded-full bg-hover">
        <div className={`h-full rounded-full transition-[width] duration-500 ${failed ? "bg-danger" : "bg-accent"}`}
          style={{ width: `${pct}%` }} />
      </div>

      <ol className="mt-3 space-y-2.5">
        {STEPS.map((step, i) => (
          <li key={step.title}
            className={`items-start gap-3 ${expanded || i === focus ? "flex" : "hidden sm:flex"}`}>
            <Marker state={states[i]} />
            <div className="min-w-0">
              <p className={`text-sm font-medium ${states[i] === "pending" ? "text-muted" : ""}`}>{step.title}</p>
              <p className="text-xs leading-snug text-muted">{step.desc}</p>
              {states[i] === "failed" && item.error && (
                <p role="alert" className="mt-1 text-xs text-danger">{item.error}</p>
              )}
            </div>
          </li>
        ))}
      </ol>
      {failed && states.indexOf("failed") < 0 && item.error && (
        <p role="alert" className="mt-2 text-xs text-danger">{item.error}</p>
      )}

      <div className="mt-2 flex items-center justify-between gap-2">
        <button type="button" onClick={() => setExpanded((v) => !v)}
          className="text-xs text-accent-ink underline underline-offset-2 sm:hidden">
          {expanded ? "Hide steps" : "Show all steps"}
        </button>
        {failed && (
          <div className="ml-auto flex gap-2">
            {item.file && (
              <button type="button" onClick={() => onRetry(item.id)}
                className="rounded-lg bg-accent px-3 py-1.5 text-xs font-medium text-on-accent hover:bg-accent-hover">
                Retry
              </button>
            )}
            <button type="button" onClick={() => onDismiss(item.id)}
              className="rounded-lg border border-line px-3 py-1.5 text-xs hover:bg-hover">
              Dismiss
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
