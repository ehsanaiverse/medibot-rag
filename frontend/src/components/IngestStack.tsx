import type { UploadItem } from "../lib/types";
import IngestCard from "./IngestCard";

interface Props {
  uploads: UploadItem[];
  onDismiss: (id: string) => void;
  onRetry: (id: string) => void;
}

/** One card per upload, stacked above the composer. */
export default function IngestStack({ uploads, onDismiss, onRetry }: Props) {
  if (uploads.length === 0) return null;
  return (
    <div className="mb-2 max-h-[45vh] space-y-2 overflow-y-auto">
      {uploads.map((u) => (
        <IngestCard key={u.id} item={u} onDismiss={onDismiss} onRetry={onRetry} />
      ))}
    </div>
  );
}
