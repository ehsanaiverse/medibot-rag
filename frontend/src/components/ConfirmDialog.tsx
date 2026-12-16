import { useEffect, useRef } from "react";

interface Props {
  title: string;
  body: string;
  confirmLabel: string;
  onConfirm: () => void;
  onCancel: () => void;
}

export default function ConfirmDialog({ title, body, confirmLabel, onConfirm, onCancel }: Props) {
  const cancelRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    cancelRef.current?.focus();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onCancel();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onCancel]);

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
      <button type="button" aria-label="Cancel" className="absolute inset-0 bg-black/40" onClick={onCancel} />
      <div role="alertdialog" aria-modal="true" aria-labelledby="confirm-title"
        className="relative w-full max-w-sm rounded-2xl border border-line bg-surface p-5 shadow-xl">
        <h2 id="confirm-title" className="font-serif text-lg font-semibold">{title}</h2>
        <p className="mt-2 text-sm leading-relaxed text-muted">{body}</p>
        <div className="mt-5 flex justify-end gap-2">
          <button ref={cancelRef} type="button" onClick={onCancel}
            className="rounded-lg border border-line px-3.5 py-2 text-sm hover:bg-hover">
            Cancel
          </button>
          <button type="button" onClick={onConfirm}
            className="rounded-lg bg-danger px-3.5 py-2 text-sm font-medium text-white hover:opacity-90 dark:text-black">
            {confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}
